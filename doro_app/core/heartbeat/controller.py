"""Doro's heartbeat: keep the reminders the user asked for, and now and then
decide whether something is worth saying unprompted (OpenClaw pillar ③).

Two jobs on one slow timer:

1. **Reminders** — no model call. When one is due and Doro is not in the
   middle of something with the user, she says it (a longer-lived bubble and a
   heart). Reminders fire even in quiet mode: the user asked for them.
2. **Check-in** — every ``interval_minutes`` (0 = off), when not quiet and the
   user has left Doro alone for a while, ask the model whether anything from
   memory, the time, or upcoming reminders is worth a line. It may stay silent.

This is the *goal-driven* layer; ``IdleBehaviorManager`` keeps doing the
random local liveliness and is not replaced (ADR 0002 / 0007).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import datetime

from PySide6 import QtCore

from ...utils.logger import get_logger
from .reminders import ReminderBook

logger = get_logger(__name__)

CHECK_MS = 15_000
REMINDER_BUBBLE_MS = 60_000
CHECKIN_MIN_IDLE_SECONDS = 120


def _now() -> datetime:
    return datetime.now().astimezone()


class HeartbeatController(QtCore.QObject):
    checkin_ready = QtCore.Signal(int, object)  # epoch, reply or None

    def __init__(
        self,
        *,
        reminders: ReminderBook,
        orchestrator,
        busy: Callable[[], bool],
        quiet: Callable[[], bool],
        interval_minutes: Callable[[], int],
        idle_seconds: Callable[[], float],
        memory=None,
        expression: Callable[[str], None] | None = None,
        clock: Callable[[], datetime] = _now,
        monotonic: Callable[[], float] | None = None,
        start: bool = True,
    ) -> None:
        super().__init__()
        self._reminders = reminders
        self._orchestrator = orchestrator
        self._busy = busy
        self._quiet = quiet
        self._interval = interval_minutes
        self._idle_seconds = idle_seconds
        self._memory = memory
        self._expression = expression or (lambda _kind: None)
        self._clock = clock
        self._monotonic = monotonic or time.monotonic
        self._last_checkin = self._monotonic()
        self._last_checkin_line = ""
        self._checkin_running = False
        self._epoch = 0
        self._closed = False
        self.checkin_ready.connect(self._on_checkin, QtCore.Qt.ConnectionType.QueuedConnection)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(CHECK_MS)
        self._timer.timeout.connect(self.tick)
        if start:
            self._timer.start()
            # Reminders missed while Doro was closed: say them soon after start.
            QtCore.QTimer.singleShot(3000, self.tick)

    # ------------------------------------------------------------------ public
    def tick(self) -> None:
        if self._closed:
            return
        if self._safe(self._busy):
            return
        if self._deliver_reminders():
            self._last_checkin = self._monotonic()  # just spoke; no check-in now
            return
        self._maybe_checkin()

    def interrupt(self) -> None:
        """The user started interacting: drop any check-in answer still on its way."""
        self._epoch += 1

    def shutdown(self) -> None:
        self._closed = True
        self._timer.stop()

    # ------------------------------------------------------------------ reminders
    def _deliver_reminders(self) -> bool:
        due = self._reminders.take_due(self._clock())
        if not due:
            return False
        lines = []
        for reminder, late in due:
            if late:
                lines.append(
                    f"剛剛 {reminder.hour:02d}:{reminder.minute:02d} 的提醒：{reminder.text}"
                )
            else:
                lines.append(reminder.text)
        text = "\n".join(lines)
        logger.info(f"Heartbeat: delivering {len(due)} reminder(s)")
        self._orchestrator.speak_line(
            text, {"override_visibility": True, "hide_delay_ms": REMINDER_BUBBLE_MS}
        )
        self._expression("heart")
        if self._memory is not None:
            self._memory.log_exchange("", f"（提醒）{text}")
        return True

    # ------------------------------------------------------------------ check-in
    def _maybe_checkin(self) -> None:
        minutes = self._safe(self._interval) or 0
        if (
            minutes <= 0
            or self._checkin_running
            or self._safe(self._quiet)
            or self._monotonic() - self._last_checkin < minutes * 60
            or (self._safe(self._idle_seconds) or 0) < CHECKIN_MIN_IDLE_SECONDS
            or getattr(self._orchestrator, "is_inflight", False)
        ):
            return
        context = self._checkin_context()
        self._last_checkin = self._monotonic()
        if not context:
            return  # nothing to go on yet; try again next interval
        try:
            ask = self._orchestrator.make_checkin_request(context)
        except Exception as exc:
            logger.warning(f"Heartbeat check-in unavailable ({type(exc).__name__})")
            return
        self._checkin_running = True
        epoch = self._epoch

        def run():
            reply = None
            try:
                reply = ask()
            except Exception as exc:  # network errors etc.
                logger.info(f"Heartbeat check-in failed ({type(exc).__name__})")
            if not self._closed:
                self.checkin_ready.emit(epoch, reply)

        threading.Thread(target=run, daemon=True, name="doro-heartbeat-llm").start()

    def _checkin_context(self) -> str:
        now = self._clock()
        weekday = "一二三四五六日"[now.weekday()]
        parts = []
        memory_block = self._memory.prompt_block() if self._memory is not None else ""
        if memory_block:
            parts.append(memory_block)
        upcoming = self._reminders.upcoming(now)
        if upcoming:
            parts.append("[接下來的提醒]\n" + "\n".join(f"- {r.describe()}" for r in upcoming))
        if not parts:
            return ""
        parts.insert(0, f"[現在時間] {now:%Y-%m-%d}（週{weekday}）{now:%H:%M}")
        if self._last_checkin_line:
            parts.append(f"[上次主動說的] {self._last_checkin_line}")
        return "\n\n".join(parts)

    @QtCore.Slot(int, object)
    def _on_checkin(self, epoch: int, reply) -> None:
        self._checkin_running = False
        if self._closed or reply is None or epoch != self._epoch:
            return
        if not getattr(reply, "worth_saying", False) or not (reply.line or "").strip():
            logger.info("Heartbeat check-in: nothing worth saying")
            return

        def still_fine() -> bool:
            return (
                not self._closed
                and epoch == self._epoch
                and not self._safe(self._quiet)
                and not self._safe(self._busy)
            )

        def spoken(line: str) -> None:
            self._last_checkin_line = line
            if self._memory is not None:
                self._memory.log_exchange("", line)

        self._orchestrator.present_structured_reply(
            reply, should_present=still_fine, on_present=spoken
        )

    @staticmethod
    def _safe(fn):
        try:
            return fn()
        except Exception:
            return None

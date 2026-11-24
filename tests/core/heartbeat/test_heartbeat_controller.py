"""HeartbeatController: reminders always arrive; check-ins are optional and polite."""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from doro_app.core.heartbeat.controller import HeartbeatController
from doro_app.core.heartbeat.reminders import Reminder, ReminderBook
from doro_app.core.memory import MemoryStore

TZ = timezone(timedelta(hours=8))


class FakeOrchestrator:
    def __init__(self, reply=None):
        self.spoken = []
        self.presented = []
        self.asked = []
        self.reply = reply
        self.is_inflight = False

    def speak_line(self, text, options=None):
        self.spoken.append((text, options))

    def make_checkin_request(self, context):
        self.asked.append(context)
        return lambda: self.reply

    def present_structured_reply(self, reply, *, should_present=None, on_present=None):
        if should_present is None or should_present():
            self.presented.append(reply.line)
            if on_present:
                on_present(reply.line)


@pytest.fixture
def env(tmp_path, qtbot):
    state = SimpleNamespace(
        now=datetime(2026, 11, 24, 21, 0, tzinfo=TZ),
        mono=0.0,
        busy=False,
        quiet=False,
        idle=600.0,
        interval=45,
        expressions=[],
    )
    book = ReminderBook(tmp_path / "memory")
    memory = MemoryStore(tmp_path / "memory", now=lambda: state.now)
    orch = FakeOrchestrator()

    def build():
        return HeartbeatController(
            reminders=book,
            orchestrator=orch,
            busy=lambda: state.busy,
            quiet=lambda: state.quiet,
            interval_minutes=lambda: state.interval,
            idle_seconds=lambda: state.idle,
            memory=memory,
            expression=state.expressions.append,
            clock=lambda: state.now,
            monotonic=lambda: state.mono,
            start=False,
        )

    return SimpleNamespace(state=state, book=book, memory=memory, orch=orch, build=build)


def test_due_reminder_is_spoken_even_in_quiet_mode(env):
    env.book.add(Reminder("該吃藥囉", 21, 0, date(2026, 11, 24)))
    env.state.quiet = True
    hb = env.build()
    hb.tick()
    assert env.orch.spoken[0][0] == "該吃藥囉"
    assert env.orch.spoken[0][1]["hide_delay_ms"] >= 30000
    assert env.state.expressions == ["heart"]
    hb.tick()
    assert len(env.orch.spoken) == 1  # spoken once


def test_reminder_waits_while_user_is_busy(env):
    env.book.add(Reminder("該吃藥囉", 21, 0, date(2026, 11, 24)))
    hb = env.build()
    env.state.busy = True
    hb.tick()
    assert env.orch.spoken == []
    env.state.busy = False
    env.state.now += timedelta(minutes=5)
    hb.tick()
    assert env.orch.spoken[0][0] == "剛剛 21:00 的提醒：該吃藥囉"


def test_checkin_waits_for_interval_idle_and_context(env, qtbot):
    env.orch.reply = SimpleNamespace(worth_saying=True, line="期末考準備得怎樣？", state=None)
    hb = env.build()
    env.state.mono = 44 * 60
    hb.tick()
    assert env.orch.asked == []  # interval not reached
    env.state.mono = 46 * 60
    hb.tick()
    assert env.orch.asked == []  # nothing remembered yet → no call
    env.memory.remember(["使用者在準備期末考"])
    env.state.mono = 92 * 60
    env.state.idle = 30
    hb.tick()
    assert env.orch.asked == []  # user active recently
    env.state.idle = 600
    hb.tick()
    assert len(env.orch.asked) == 1
    assert "使用者在準備期末考" in env.orch.asked[0]
    assert "[現在時間] 2026-11-24（週二）21:00" in env.orch.asked[0]
    qtbot.waitUntil(lambda: env.orch.presented == ["期末考準備得怎樣？"])
    env.state.mono = 140 * 60
    hb.tick()
    qtbot.waitUntil(lambda: len(env.orch.asked) == 2)
    assert "[上次主動說的] 期末考準備得怎樣？" in env.orch.asked[1]
    qtbot.waitUntil(lambda: not hb._checkin_running)  # let the worker report back


def test_checkin_respects_off_quiet_silence_and_interrupt(env, qtbot):
    env.memory.remember(["使用者叫小安"])
    hb = env.build()
    env.state.mono = 1000 * 60
    env.state.interval = 0
    hb.tick()
    env.state.interval = 45
    env.state.quiet = True
    hb.tick()
    assert env.orch.asked == []
    env.state.quiet = False
    env.orch.reply = SimpleNamespace(worth_saying=False, line="", state=None)
    hb.tick()
    qtbot.waitUntil(lambda: not hb._checkin_running)
    assert env.orch.presented == []
    env.orch.reply = SimpleNamespace(worth_saying=True, line="嗨", state=None)
    env.state.mono += 46 * 60
    hb.tick()
    hb.interrupt()  # user started chatting before the answer arrived
    qtbot.waitUntil(lambda: not hb._checkin_running)
    assert env.orch.presented == []

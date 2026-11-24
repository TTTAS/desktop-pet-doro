"""Reminders the user asked Doro to keep: a small human-editable Markdown list.

File (``~/.doro/memory/reminders.md`` by default)::

    # Doro 的提醒

    - 2026-11-24 21:00 該吃藥囉
    - 每天 23:30 該睡覺了 <!-- last: 2026-11-23 -->

One-off lines are removed once spoken; ``每天`` lines stay and remember the last
day they fired. Firing needs no model call (see ``HeartbeatController``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path

from ...utils.logger import get_logger

logger = get_logger(__name__)

REMINDERS_FILE = "reminders.md"
MAX_REMINDERS = 30
MAX_TEXT_CHARS = 60
# A reminder missed while Doro was closed still fires on start-up if it is
# this recent; older ones are dropped quietly.
MISSED_GRACE = timedelta(hours=12)

_HEADER = "# Doro 的提醒\n\n<!-- 一行一個；「每天 HH:MM 內容」或「YYYY-MM-DD HH:MM 内容」。 -->\n\n"
_ONCE_RE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) (\d{1,2}):(\d{2}) (.+?)\s*$")
_DAILY_RE = re.compile(
    r"^- 每天 (\d{1,2}):(\d{2}) (.+?)\s*(?:<!-- last: (\d{4}-\d{2}-\d{2}) -->)?\s*$"
)


def _clean(text: str) -> str:
    return " ".join(str(text or "").replace("<!--", "").replace("-->", "").split())[:MAX_TEXT_CHARS]


@dataclass(frozen=True)
class Reminder:
    text: str
    hour: int
    minute: int
    day: date | None = None  # one-off date; None for daily
    last_fired: date | None = None  # daily only

    @property
    def daily(self) -> bool:
        return self.day is None

    def next_time(self, now: datetime) -> datetime:
        """When this reminder is (or was) next due relative to *now*."""
        if not self.daily:
            return datetime.combine(self.day, datetime.min.time()).replace(
                hour=self.hour, minute=self.minute, tzinfo=now.tzinfo
            )
        today = now.date()
        if self.last_fired is not None and self.last_fired >= today:
            today += timedelta(days=1)
        return datetime.combine(today, datetime.min.time()).replace(
            hour=self.hour, minute=self.minute, tzinfo=now.tzinfo
        )

    def describe(self) -> str:
        when = "每天" if self.daily else self.day.isoformat()
        return f"{when} {self.hour:02d}:{self.minute:02d} {self.text}"

    def to_line(self) -> str:
        if self.daily:
            last = f" <!-- last: {self.last_fired.isoformat()} -->" if self.last_fired else ""
            return f"- 每天 {self.hour:02d}:{self.minute:02d} {self.text}{last}"
        return f"- {self.describe()}"


def parse_line(line: str) -> Reminder | None:
    line = line.strip()
    match = _DAILY_RE.match(line)
    if match:
        hour, minute, text, last = match.groups()
        try:
            last_day = date.fromisoformat(last) if last else None
        except ValueError:
            last_day = None
        return _valid(Reminder(_clean(text), int(hour), int(minute), None, last_day))
    match = _ONCE_RE.match(line)
    if match:
        day, hour, minute, text = match.groups()
        try:
            when = date.fromisoformat(day)
        except ValueError:
            return None
        return _valid(Reminder(_clean(text), int(hour), int(minute), when))
    return None


def _valid(reminder: Reminder) -> Reminder | None:
    if not reminder.text or not (0 <= reminder.hour < 24 and 0 <= reminder.minute < 60):
        return None
    return reminder


def reminder_from_request(
    text: str,
    now: datetime,
    *,
    at: str | None = None,
    in_minutes: int | None = None,
    daily: bool = False,
) -> Reminder | None:
    """Turn the model's ``remind`` item into a Reminder, or None if unusable.

    ``at`` is ``HH:MM`` or ``YYYY-MM-DD HH:MM`` (local time); ``in_minutes`` is
    relative to *now*. A bare ``HH:MM`` that already passed today means tomorrow.
    """
    text = _clean(text)
    if not text:
        return None
    if in_minutes is not None and not daily:
        if not 0 < in_minutes <= 7 * 24 * 60:
            return None
        when = now + timedelta(minutes=in_minutes)
        return Reminder(text, when.hour, when.minute, when.date())
    if not at:
        return None
    at = at.strip().replace("T", " ").replace("/", "-")
    match = re.fullmatch(r"(?:(\d{4}-\d{1,2}-\d{1,2}) )?(\d{1,2}):(\d{2})", at)
    if not match:
        return None
    day_text, hour_text, minute_text = match.groups()
    hour, minute = int(hour_text), int(minute_text)
    if not (0 <= hour < 24 and 0 <= minute < 60):
        return None
    if daily:
        # Created today after its time: first firing is tomorrow.
        passed = (hour, minute) <= (now.hour, now.minute)
        return Reminder(text, hour, minute, None, now.date() if passed else None)
    if day_text:
        try:
            y, m, d = (int(x) for x in day_text.split("-"))
            day = date(y, m, d)
        except ValueError:
            return None
    else:
        day = now.date()
        if (hour, minute) <= (now.hour, now.minute):
            day += timedelta(days=1)
    reminder = Reminder(text, hour, minute, day)
    if reminder.next_time(now) <= now:
        return None  # in the past
    return reminder


class ReminderBook:
    """Load/save reminders and decide which are due."""

    def __init__(self, root: Path) -> None:
        self._path = Path(root) / REMINDERS_FILE

    @property
    def path(self) -> Path:
        return self._path

    def all(self) -> list[Reminder]:
        try:
            text = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except OSError as exc:
            logger.warning(f"Cannot read reminders: {exc}")
            return []
        return [r for r in (parse_line(line) for line in text.splitlines()) if r is not None]

    def _save(self, reminders: list[Reminder]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        body = "".join(r.to_line() + "\n" for r in reminders[-MAX_REMINDERS:])
        self._path.write_text(_HEADER + body, encoding="utf-8")

    def add(self, reminder: Reminder) -> bool:
        current = self.all()
        if any(
            r.text == reminder.text
            and r.hour == reminder.hour
            and r.minute == reminder.minute
            and r.day == reminder.day
            for r in current
        ):
            return False
        try:
            self._save(current + [reminder])
        except OSError as exc:
            logger.warning(f"Cannot save reminder: {exc}")
            return False
        logger.info(f"Reminder added: {reminder.describe()}")
        return True

    def cancel(self, texts: list[str]) -> int:
        keys = [t.strip() for t in texts if t and t.strip()]
        if not keys:
            return 0
        current = self.all()
        kept = [
            r
            for r in current
            if not any(k == r.text or k in r.text or k == r.describe() for k in keys)
        ]
        removed = len(current) - len(kept)
        if removed:
            try:
                self._save(kept)
            except OSError as exc:
                logger.warning(f"Cannot save reminders: {exc}")
                return 0
        return removed

    def upcoming(self, now: datetime, within: timedelta = timedelta(days=2)) -> list[Reminder]:
        return sorted(
            (r for r in self.all() if now <= r.next_time(now) <= now + within),
            key=lambda r: r.next_time(now),
        )

    def take_due(self, now: datetime) -> list[tuple[Reminder, bool]]:
        """Remove/advance due reminders. Returns ``(reminder, late)`` to speak.

        ``late`` means it was missed while Doro was closed or busy for a while
        (more than 2 minutes); reminders missed by more than MISSED_GRACE are
        dropped without speaking.
        """
        current = self.all()
        if not current:
            return []
        due: list[tuple[Reminder, bool]] = []
        kept: list[Reminder] = []
        changed = False
        for r in current:
            when = r.next_time(now)
            if when > now:
                kept.append(r)
                continue
            changed = True
            late = now - when
            if late <= MISSED_GRACE:
                due.append((r, late > timedelta(minutes=2)))
            if r.daily:
                kept.append(replace(r, last_fired=now.date()))
        if changed:
            try:
                self._save(kept)
            except OSError as exc:
                logger.warning(f"Cannot save reminders: {exc}")
        return due

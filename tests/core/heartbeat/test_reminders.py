"""Reminder parsing, scheduling and the editable reminders.md file."""

from datetime import date, datetime, timedelta, timezone

from doro_app.core.heartbeat.reminders import (
    Reminder,
    ReminderBook,
    parse_line,
    reminder_from_request,
)

TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 11, 24, 21, 5, tzinfo=TZ)


def test_relative_and_clock_times():
    r = reminder_from_request("泡麵好了", NOW, in_minutes=3)
    assert (r.day, r.hour, r.minute) == (date(2026, 11, 24), 21, 8)
    later = reminder_from_request("吃藥", NOW, at="22:00")
    assert later.day == date(2026, 11, 24)
    passed = reminder_from_request("起床", NOW, at="07:30")  # already passed → tomorrow
    assert passed.day == date(2026, 11, 25)
    dated = reminder_from_request("開會", NOW, at="2026-11-26 15:00")
    assert (dated.day, dated.hour) == (date(2026, 11, 26), 15)


def test_unusable_requests_are_rejected():
    assert reminder_from_request("", NOW, in_minutes=5) is None
    assert reminder_from_request("x", NOW) is None
    assert reminder_from_request("x", NOW, at="25:00") is None
    assert reminder_from_request("x", NOW, at="明天") is None
    assert reminder_from_request("x", NOW, at="2026-11-20 10:00") is None  # past
    assert reminder_from_request("x", NOW, in_minutes=0) is None


def test_daily_created_after_its_time_starts_tomorrow():
    r = reminder_from_request("該睡了", NOW, at="20:00", daily=True)
    assert r.daily and r.next_time(NOW).date() == date(2026, 11, 25)
    r2 = reminder_from_request("該睡了", NOW, at="23:30", daily=True)
    assert r2.next_time(NOW) == NOW.replace(hour=23, minute=30)


def test_file_round_trip_is_human_editable(tmp_path):
    book = ReminderBook(tmp_path)
    book.add(reminder_from_request("吃藥", NOW, at="22:00"))
    book.add(reminder_from_request("該睡了", NOW, at="23:30", daily=True))
    assert not book.add(reminder_from_request("吃藥", NOW, at="22:00"))  # duplicate
    text = book.path.read_text(encoding="utf-8")
    assert "- 2026-11-24 22:00 吃藥\n" in text
    assert "- 每天 23:30 該睡了\n" in text
    # A line the user typed by hand is understood too.
    book.path.write_text(text + "- 每天 8:05 早安\n亂寫的一行\n", encoding="utf-8")
    assert [r.describe() for r in book.all()][-1] == "每天 08:05 早安"
    assert parse_line("- 每天 23:30 該睡了 <!-- last: 2026-11-23 -->").last_fired == date(
        2026, 11, 23
    )


def test_take_due_speaks_once_and_daily_comes_back_tomorrow(tmp_path):
    book = ReminderBook(tmp_path)
    book.add(Reminder("吃藥", 21, 0, date(2026, 11, 24)))
    book.add(Reminder("該睡了", 21, 4, None))
    due = book.take_due(NOW)
    assert [(r.text, late) for r, late in due] == [("吃藥", True), ("該睡了", False)]
    assert book.take_due(NOW + timedelta(minutes=1)) == []  # not again
    remaining = book.all()
    assert [r.text for r in remaining] == ["該睡了"]
    tomorrow = NOW + timedelta(days=1)
    assert [r.text for r, _ in book.take_due(tomorrow)] == ["該睡了"]


def test_long_missed_one_off_is_dropped_silently(tmp_path):
    book = ReminderBook(tmp_path)
    book.add(Reminder("昨天的事", 8, 0, date(2026, 11, 23)))
    assert book.take_due(NOW) == []
    assert book.all() == []


def test_cancel_and_upcoming(tmp_path):
    book = ReminderBook(tmp_path)
    book.add(Reminder("吃藥", 22, 0, date(2026, 11, 24)))
    book.add(Reminder("交報告", 9, 0, date(2026, 11, 30)))
    assert [r.text for r in book.upcoming(NOW)] == ["吃藥"]  # within two days
    assert book.cancel(["吃藥"]) == 1
    assert [r.text for r in book.all()] == ["交報告"]

"""Cursor events on a deterministic timeline without moving the system pointer."""

import sys
from unittest.mock import Mock

import pytest
from PySide6 import QtCore, QtGui

from doro_app.core.cursor import CursorWatcher, QtCursorPort


class FakeCursor:
    point = (0, 0)
    reads = 0

    def position(self):
        self.reads += 1
        return self.point


class Pet(QtCore.QObject):
    visible = True
    foot = QtCore.QPoint(0, 0)

    def isVisible(self):
        return self.visible

    def sprite_contact_rect(self):
        return QtCore.QRect(20, 10, 100, 91)

    def foot_position(self):
        return self.foot


@pytest.fixture
def observation(qapp):
    pet = Pet()
    cursor = FakeCursor()
    now = 0.0
    watcher = CursorWatcher(pet, cursor, clock=lambda: now)
    watcher.set_enabled(True)

    def sample(time, x, y=0):
        nonlocal now
        now = time
        cursor.point = (x, y)
        watcher._timer.timeout.emit()

    yield watcher, sample, pet, cursor
    watcher.stop()


def test_visit_boundary_side_and_linger_once_per_visit(observation):
    watcher, sample, _, _ = observation
    events = []
    watcher.cursor_near.connect(lambda d: events.append(("near", d)))
    watcher.cursor_left.connect(lambda: events.append("left"))
    watcher.cursor_lingering.connect(lambda s: events.append(("linger", s)))
    sample(0, -151)
    assert watcher.cursor_side == "left"
    sample(1, -90, 120)
    sample(4.99, 100)
    assert watcher.cursor_side == "right"
    assert events == [("near", 150.0)]
    sample(5, 100)
    sample(6, 100)
    sample(7, 151)
    sample(8, 200)
    sample(9, 10)
    sample(13, 10)
    assert events == [("near", 150), ("linger", 4), "left", ("near", 10), ("linger", 4)]


def test_global_idle_ignores_walking_and_ends_only_on_movement(observation):
    watcher, sample, pet, _ = observation
    events = []
    watcher.cursor_idle.connect(events.append)
    watcher.cursor_returned.connect(lambda: events.append("back"))
    sample(0, 500)
    sample(10, 501)
    pet.foot = QtCore.QPoint(100, 20)
    sample(309.9, 501)
    assert events == []
    sample(310, 501)
    sample(315, 501)
    sample(316, 501, 1)
    sample(317, 501, 2)
    assert events == [300, "back"]


def test_shake_speed_threshold_and_burst_reset(observation):
    watcher, sample, _, _ = observation
    shakes = []
    watcher.cursor_shaking.connect(lambda: shakes.append(True))
    sample(0, 0)
    sample(0.1, 150)
    assert not shakes
    sample(0.2, -1)
    sample(0.3, 160)
    assert len(shakes) == 1
    sample(1, 160)
    sample(1.1, 0)
    assert len(shakes) == 2


@pytest.mark.parametrize("step, expected", [(0.1, 1), (0.2, 0)])
def test_four_reversals_must_fit_in_six_tenths(observation, step, expected):
    watcher, sample, _, _ = observation
    shakes = []
    watcher.cursor_shaking.connect(lambda: shakes.append(True))
    for index in range(5):
        sample(index * step, 0, 10 * (index % 2))
    assert not shakes
    sample(5 * step, 0, 10)
    assert len(shakes) == expected


def test_sampling_rate_and_disable(observation, qtbot):
    watcher, sample, pet, cursor = observation
    sample(0, 300)
    assert watcher._timer.interval() == 100
    sample(1, 301)
    assert watcher._timer.interval() == 500
    pet.visible = False
    sample(2, 5)
    assert watcher._timer.interval() == 500
    pet.visible = True
    sample(3, 5)
    assert watcher._timer.interval() == 100
    watcher.set_enabled(False)
    assert not watcher._timer.isActive()
    assert watcher.cursor_side is None
    qtbot.wait(150)
    assert cursor.reads == 4
    watcher.set_enabled(True)
    with qtbot.waitSignal(watcher.cursor_near, timeout=1000):
        pass


@pytest.mark.parametrize(
    "foot, cursor, distance, side",
    [((10, 100), (-970, 50), 30, "left"), ((-970, 50), (10, 100), 15, "right")],
)
def test_mixed_dpi_across_negative_monitor_origin(
    observation, monkeypatch, foot, cursor, distance, side
):
    # Windows places the left monitor at -1920, with 960 logical pixels at 200%.
    # Its rightmost pixels physically touch the 100% primary at x=0.
    monkeypatch.setattr(sys, "platform", "win32")
    left, right = Mock(), Mock()
    left.geometry.return_value = QtCore.QRect(-1920, 0, 960, 540)
    left.devicePixelRatio.return_value = 2.0
    right.geometry.return_value = QtCore.QRect(0, 0, 1920, 1080)
    right.devicePixelRatio.return_value = 1.0
    monkeypatch.setattr(
        QtGui.QGuiApplication, "screenAt", lambda point: left if point.x() < 0 else right
    )
    watcher, sample, pet, _ = observation
    pet.foot = QtCore.QPoint(*foot)
    distances = []
    watcher.cursor_near.connect(distances.append)
    sample(0, *cursor)
    assert distances == [distance]
    assert watcher.cursor_side == side


def test_qt_port_reads_global_position(monkeypatch):
    monkeypatch.setattr(QtGui.QCursor, "pos", lambda: QtCore.QPoint(-100, 42))
    assert QtCursorPort().position() == (-100, 42)

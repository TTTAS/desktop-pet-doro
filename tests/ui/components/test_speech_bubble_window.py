"""Speech bubble window: pure placement and sizing rules."""

from unittest.mock import Mock

import pytest
from PySide6 import QtCore

from doro_app.ui.components.speech_bubble_window import (
    BUBBLE_MAX_WIDTH,
    BUBBLE_MIN_WIDTH,
    BUBBLE_SCREEN_MARGIN,
    BUBBLE_SPRITE_GAP,
    bubble_geometry,
    measure_bubble,
)


@pytest.fixture(autouse=True)
def _qt_app(qapp):
    """Font metrics need a QApplication."""
    return qapp


AREA = QtCore.QRect(0, 0, 1920, 1040)  # taskbar below y=1040
PANEL = QtCore.QSize(200, 70)


def sprite(x, y, w=200, h=200):
    return QtCore.QRect(x, y, w, h)


def test_default_is_above_and_centred():
    body = sprite(800, 700)
    rect, above = bubble_geometry(body, PANEL, AREA)
    assert above
    assert rect.size() == PANEL
    assert rect.bottom() == body.top() - BUBBLE_SPRITE_GAP - 1
    assert rect.center().x() == body.center().x()


def test_flips_below_when_no_room_above():
    body = sprite(800, 20)
    rect, above = bubble_geometry(body, PANEL, AREA)
    assert not above
    assert rect.top() == body.bottom() + BUBBLE_SPRITE_GAP + 1


def test_stays_above_when_neither_side_fits_but_above_has_more_room():
    tall = QtCore.QSize(200, 600)
    rect, above = bubble_geometry(sprite(800, 520, h=200), tall, AREA)
    assert above
    assert AREA.contains(rect)


def test_clamped_inside_work_area_at_left_and_right_edges():
    for body in (sprite(-80, 700), sprite(1850, 700)):
        rect, _ = bubble_geometry(body, QtCore.QSize(280, 70), AREA)
        inner = AREA.adjusted(
            BUBBLE_SCREEN_MARGIN,
            BUBBLE_SCREEN_MARGIN,
            -BUBBLE_SCREEN_MARGIN,
            -BUBBLE_SCREEN_MARGIN,
        )
        assert inner.contains(rect)


def test_second_monitor_with_negative_origin():
    left_monitor = QtCore.QRect(-1920, -120, 1920, 1040)
    body = sprite(-1000, 600)
    rect, above = bubble_geometry(body, PANEL, left_monitor)
    assert above
    assert left_monitor.contains(rect)
    assert rect.center().x() == body.center().x()


def test_width_tracks_text_between_limits():
    assert measure_bubble("嗨").width() == BUBBLE_MIN_WIDTH
    long = measure_bubble("今天也要好好休息，記得喝水，眼睛累了就看看遠方喔。" * 2)
    assert long.width() == BUBBLE_MAX_WIDTH
    middle = measure_bubble("我在旁邊陪你")
    assert BUBBLE_MIN_WIDTH <= middle.width() <= BUBBLE_MAX_WIDTH


def test_long_text_wraps_taller_not_wider():
    one = measure_bubble("今天也要好好休息，記得喝水。")
    three = measure_bubble("今天也要好好休息，記得喝水。" * 3)
    assert three.width() == BUBBLE_MAX_WIDTH
    assert three.height() > one.height()


def test_unbroken_text_still_wraps():
    url = measure_bubble("https://example.com/" + "a" * 120)
    assert url.width() == BUBBLE_MAX_WIDTH
    assert url.height() > measure_bubble("a").height()


def test_chat_history_toggle_is_forwarded(qtbot):
    from PySide6 import QtWidgets

    from doro_app.ui.helpers.chat_ui_helper import ChatUIHelper

    parent = QtWidgets.QWidget()
    qtbot.addWidget(parent)
    seen = []
    parent.mark_user_activity = lambda: None
    helper = ChatUIHelper(
        window=parent,
        core_manager=Mock(),
        bubble_controller=Mock(),
        on_history_expanded=seen.append,
    )
    dialog = helper._ensure_chat()
    dialog.show()
    dialog.expand()
    dialog.collapse()
    assert seen == [True, False]
    dialog.hide()

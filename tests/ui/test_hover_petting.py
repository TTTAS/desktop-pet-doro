"""Exercise unpressed head strokes through Qt and the real action dispatcher."""

from unittest.mock import Mock

import pytest
from PySide6 import QtCore, QtGui, QtWidgets

from doro_app.app import DoroApp
from doro_app.bootstrap import BootstrappedDependencies
from doro_app.core.action import ActionRepository, ActionService
from doro_app.core.automation.foreground_tracker import ForegroundTracker
from doro_app.core.chat.orchestrator import ChatOrchestrator
from doro_app.core.movement.repository import MovementRepository
from doro_app.core.reaction import PRIORITY_CLICK, Timeline, WaitStep
from doro_app.core.state import GifRepository
from doro_app.ui.events.mouse_event_handler import MouseEventHandler
from doro_app.utils.config_manager import ConfigManager
from doro_app.utils.paths import STATE_DIR

NONE = QtCore.Qt.MouseButton.NoButton
LEFT = QtCore.Qt.MouseButton.LeftButton
STROKES = (20, 60, 20, 60, 20)


def move(x, y=20, buttons=NONE, *, origin=None):
    local = QtCore.QPointF(x, y)
    return QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseMove,
        local,
        local + QtCore.QPointF(origin) if origin is not None else local,
        NONE,
        buttons,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )


@pytest.mark.parametrize(
    "xs, y, buttons, interval",
    [
        ((10, 20, 30, 40, 50, 60), 20, NONE, 0.1),  # passing through
        (STROKES[:-1], 20, NONE, 0.1),  # two reversals
        (STROKES, 40, NONE, 0.1),  # below head
        (STROKES, 20, LEFT, 0.1),
        (STROKES, 20, NONE, 0.61),  # three turns span more than 1.2s
    ],
)
def test_unrelated_moves_do_not_pet(qapp, xs, y, buttons, interval):
    handler = MouseEventHandler(clock=lambda: now)
    started = Mock()
    handler.petting_started.connect(started)
    for index, x in enumerate(xs):
        now = index * interval
        handler.handle_move(move(x, y, buttons), QtCore.QRect(0, 0, 100, 100))
    started.assert_not_called()


def test_leaving_breaks_the_sequence_and_press_takes_over(qapp):
    handler = MouseEventHandler()
    started, finished, dragged = Mock(), Mock(), Mock()
    handler.petting_started.connect(started)
    handler.petting_finished.connect(finished)
    handler.drag_started.connect(dragged)
    rect = QtCore.QRect(0, 0, 100, 100)
    for x in STROKES[:-1]:
        handler.handle_move(move(x), rect)
    handler.handle_leave()
    handler.handle_move(move(20), rect)
    started.assert_not_called()
    for x in STROKES:
        handler.handle_move(move(x, 39), rect)
    started.assert_called_once()
    press = QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseButtonPress,
        QtCore.QPointF(20, 20),
        QtCore.QPointF(20, 20),
        LEFT,
        LEFT,
        QtCore.Qt.KeyboardModifier.NoModifier,
    )
    handler.handle_press(press, rect)
    for x in STROKES:
        handler.handle_move(move(x, buttons=LEFT), rect)
    started.assert_called_once()
    finished.assert_called_once()
    dragged.assert_called_once()


@pytest.fixture
def pet(qtbot, tmp_path, real_state_service, monkeypatch):
    monkeypatch.setattr(ForegroundTracker, "start", lambda _: None)
    monkeypatch.setattr(DoroApp, "_maybe_build_a11y", lambda _: None)
    monkeypatch.setattr(DoroApp, "_maybe_build_automation", lambda _: None)
    monkeypatch.setattr(
        ChatOrchestrator, "_default_web_profile_dir", staticmethod(lambda: tmp_path / "web")
    )
    idle = STATE_DIR / "idle.gif"
    deps = BootstrappedDependencies(
        config_manager=ConfigManager(tmp_path / "settings.ini"),
        state_service=real_state_service,
        movement_repo=MovementRepository(tmp_path / "movements.json"),
        action_service=ActionService(
            ActionRepository(tmp_path / "actions.json"),
            real_state_service,
            GifRepository(tmp_path / "sprites"),
            default_idle_gif=idle,
        ),
        default_idle_gif=idle,
        prompt_file_path=tmp_path / "prompt.txt",
        click_actions_path=tmp_path / "click.txt",
    )
    app = DoroApp(deps=deps)
    qtbot.addWidget(app.window)
    app.window.show()
    assert app.window.hasMouseTracking()
    clock = Mock(return_value=0.0)
    app._mouse_handler._clock = clock
    app._petting._clock = clock

    def stroke(now, offsets=STROKES):
        clock.return_value = now
        for x in offsets:
            rect = app.window.sprite_contact_rect()
            event = move(rect.center().x() + x - 40, rect.top() + 10, origin=app.window.pos())
            QtWidgets.QApplication.sendEvent(app.window, event)

    yield app, stroke
    app._mouse_handler.reset()
    app._idle_behavior._timer.stop()
    app._on_about_to_quit()
    app.window.close()


def test_two_stages_restore_previous_pose_and_cool_down(pet, qtbot):
    app, stroke = pet
    service = app._state_service
    assert service.add_state("rest", "休息")
    assert service.set_state("rest")
    lines = []
    app._chat_orchestrator.bubble_text_requested.connect(lambda text, _: lines.append(text))
    stroke(0)
    assert service.get_current_state_key() == "petted"
    assert app._config_manager.app.current_state == "rest"
    assert app._bubble_controller.text == "嘿嘿～"
    for t in (0.8, 1.6, 2.4, 3.2, 3.99):
        stroke(t)
    assert service.get_current_state_key() == "petted"
    stroke(4.01)
    stroke(4.5)
    assert service.get_current_state_key() == "petted_happy"
    assert lines == ["嘿嘿～", "好舒服，再摸一下嘛！"]
    assert not app._action_dispatcher.is_idle
    app._mouse_handler.handle_leave()
    assert service.get_current_state_key() == "petted_happy"
    with qtbot.waitSignal(app._mouse_handler.petting_finished, timeout=1600):
        app._petting._clock.return_value = 5.5
    assert service.get_current_state_key() == "rest"
    assert app._action_dispatcher.is_idle
    assert not app._bubble_controller.text
    stroke(6)
    assert service.get_current_state_key() == "petted"
    assert not app._bubble_controller.text
    app._mouse_handler.finish_petting()
    stroke(16)
    assert lines == ["嘿嘿～", "好舒服，再摸一下嘛！", "嘿嘿～"]


def test_quiet_petting_is_silent_and_interruptible(pet):
    app, stroke = pet
    app._companion.set_quiet(True)
    for t in (0, 0.8, 1.6, 2.4, 3.2, 4.1):
        stroke(t)
    assert app._state_service.get_current_state_key() == "petted_happy"
    assert not app._bubble_controller.text
    app._action_dispatcher.cancel_current()
    assert app._state_service.get_current_state_key() == "idle"
    app._mouse_handler.reset()
    assert app._action_dispatcher.is_idle


def test_pause_before_delayed_timer_does_not_promote_or_erase_new_speech(pet):
    app, stroke = pet
    stroke(0)
    app._chat_orchestrator.speak_line("另一句話")
    stroke(5, (60,))
    assert app._state_service.get_current_state_key() == "idle"
    assert app._bubble_controller.text == "另一句話"


@pytest.mark.parametrize(
    "priority,expected", [(PRIORITY_CLICK, "petted"), (PRIORITY_CLICK + 1, "idle")]
)
def test_petting_competes_at_click_priority(pet, priority, expected):
    app, stroke = pet
    director = app.core_manager.reaction_runner.director
    director.play(Timeline("other", (WaitStep(1),), priority))
    stroke(0)
    assert app._state_service.get_current_state_key() == expected

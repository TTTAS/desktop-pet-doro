"""Clear must invalidate replies at the moment they would become visible."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from doro_app.core.action.dispatcher import ActionDispatcher
from doro_app.core.chat.orchestrator import ChatOrchestrator
from doro_app.core.llm import character_reply_model
from doro_app.core.presence.controller import PresenceController
from doro_app.core.presence.models import PageEvent


def reply(line, *, walk=False):
    return character_reply_model(["happy"], decide_worth_saying=True).model_validate(
        {
            "worth_saying": True,
            "line": line,
            "move": {"dir": "right", "distance": 80} if walk else None,
        }
    )


@pytest.fixture
def chat(qapp):
    state = Mock()
    state.get_current_state.return_value.key = "idle"
    movement = Mock(has_active_movement=True)
    completions = []
    movement.add_completion_listener.side_effect = lambda cb: (
        completions.append(cb),
        lambda: None,
    )[1]
    schedule = lambda _ms, _cb: None
    dispatcher = ActionDispatcher(state, schedule)
    controller = Mock(is_inflight=False)
    orch = ChatOrchestrator(
        controller, movement, state, action_dispatcher=dispatcher, schedule=schedule
    )
    spoken = []
    orch.bubble_text_requested.connect(lambda text, _opts: spoken.append(text))
    return orch, controller, dispatcher, completions, spoken


@pytest.mark.parametrize("stage", ["queued_page", "pending", "running", "completed", "walking"])
def test_clear_discards_presence_work_and_allows_new_page(chat, qapp, tmp_path, monkeypatch, stage):
    orch, _controller, dispatcher, completions, spoken = chat
    busy = [False]
    workers = []
    monkeypatch.setattr(
        "doro_app.core.presence.controller.threading.Thread",
        lambda *, target, **_kwargs: SimpleNamespace(start=lambda: workers.append(target)),
    )
    presence = PresenceController(
        orch, tmp_path / "presence.json", lambda: busy[0] or not dispatcher.is_idle
    )
    presence._timer.stop()
    orch.set_presence(presence)
    old_page = PageEvent(1, "https://example.test/old", "old", "old page")
    bridge = SimpleNamespace(current_page=old_page, shutdown=Mock())
    presence._bridge = bridge
    presence.settings.update(enabled=True, react=True)
    original_settings = dict(presence.settings)
    presence._last_reaction = "previously spoken"
    orch.make_presence_request = Mock(
        return_value=lambda: reply("old reply", walk=stage == "walking")
    )
    try:
        if stage == "queued_page":
            presence.page_received.emit(old_page)
        else:
            busy[0] = stage == "pending"
            presence._on_page(old_page)
            if stage in {"completed", "walking"}:
                busy[0] = stage == "completed"
                workers.pop(0)()
                qapp.processEvents()
        assert spoken == []

        orch.clear_history()
        busy[0] = False
        if workers:
            workers.pop(0)()  # The old network call finishes after clear.
        qapp.processEvents()
        if completions:
            completions.pop(0)()
        presence._pump()
        assert spoken == []
        assert workers == []
        assert presence._last_reaction == ""
        assert presence.current_page == old_page
        assert presence.settings == original_settings
        bridge.shutdown.assert_not_called()

        # Even a queued duplicate of the old page must not restart a reaction.
        presence.page_received.emit(old_page)
        qapp.processEvents()
        assert workers == []

        new_page = PageEvent(2, "https://example.test/new", "new", "new page")
        bridge.current_page = new_page
        orch.make_presence_request.return_value = lambda: reply("new reply")
        presence.page_received.emit(new_page)
        qapp.processEvents()
        orch.make_presence_request.assert_called_with(new_page, "")
        assert len(workers) == 1
        workers.pop(0)()
        qapp.processEvents()
        assert spoken == ["new reply"]
        assert presence._last_reaction == "new reply"
    finally:
        presence.shutdown()


@pytest.mark.parametrize("clear", [False, True])
@pytest.mark.parametrize("old_count", [1, 2])
def test_clear_invalidates_running_and_queued_speech_only(chat, clear, old_count):
    orch, controller, dispatcher, completions, spoken = chat
    remembered = []
    for i in range(old_count):
        orch.present_structured_reply(
            reply(f"old {i}", walk=True),
            should_present=lambda: True,
            on_present=remembered.append,
        )
    assert not dispatcher.is_idle
    assert spoken == []

    def new_reply():
        orch.present_structured_reply(reply("new reply", walk=True), on_present=remembered.append)

    if clear:
        # Cancellation observers may start a new reply synchronously.
        controller.clear_history.side_effect = new_reply
        orch.clear_history()
    else:
        new_reply()

    for _ in range(old_count + 1):
        assert completions
        completions.pop(0)()
    expected = ([] if clear else [f"old {i}" for i in range(old_count)]) + ["new reply"]
    assert spoken == expected
    assert remembered == expected
    assert dispatcher.is_idle

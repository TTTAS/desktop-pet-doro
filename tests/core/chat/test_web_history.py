"""Cleared browser replies must not leak through Qt's queued delivery."""

from unittest.mock import Mock

import pytest

from doro_app.core.chat.orchestrator import ChatOrchestrator
from doro_app.core.web.reader import WebReadResult
from doro_app.core.web.runtime import WebRuntime


@pytest.fixture
def web_chat(qapp, tmp_path, monkeypatch):
    runtime = WebRuntime(tmp_path)
    runtime.start = Mock()  # Real signals/queue, without a browser worker.
    monkeypatch.setattr("doro_app.core.chat.orchestrator.WebRuntime", lambda _path: runtime)
    controller = Mock(is_inflight=False)
    controller.start_request.return_value = (True, None)
    orch = ChatOrchestrator(controller, Mock(), Mock())
    monkeypatch.setattr(orch, "_make_verify_ask", lambda: Mock())
    monkeypatch.setattr(orch, "_build_search_provider", lambda: Mock())
    orch._ensure_web_runtime()
    return orch, controller, runtime


@pytest.mark.parametrize(
    "event", ["read_ok", "read_error", "login_ok", "login_error", "progress", "answer"]
)
@pytest.mark.parametrize("next_work", [None, "chat", "verify"])
def test_clear_ignores_queued_web_events(web_chat, qapp, event, next_work):
    orch, controller, runtime = web_chat
    if event.startswith("read"):
        orch._begin_web_read("https://old.example", "old question")
    elif event.startswith("login"):
        orch._begin_login("https://old.example")
    else:
        orch._begin_verify("old question")
    old_id = orch._current_web_request_id

    # Deliver after clear, just as a worker finishing during the dialog can do.
    if event.startswith("read"):
        runtime.read_finished.emit(
            old_id,
            WebReadResult(
                "https://old.example",
                "old page",
                "old content",
                error="old error" if event == "read_error" else None,
            ),
        )
    elif event.startswith("login"):
        runtime.login_done.emit(old_id, event == "login_ok", "old status")
    elif event == "progress":
        runtime.verify_progress.emit(old_id, "old progress")
    else:
        runtime.verify_finished.emit(old_id, "old answer")

    busy, spoken, cleared = [], [], []
    orch.busy_cursor_requested.connect(busy.append)
    orch.bubble_text_requested.connect(lambda text, _opts: spoken.append(text))
    orch.bubble_clear_requested.connect(lambda: cleared.append(True))
    orch.clear_history()
    assert not orch.is_web_busy
    assert orch._current_web_request_id is None
    assert orch._pending_web_question == ""
    assert busy == [False]
    assert cleared == [True]

    if next_work == "verify":
        assert orch._begin_verify("new question")
    elif next_work == "chat":
        assert orch.send_message("new question")
        controller.is_inflight = True
    new_id = orch._current_web_request_id
    busy.clear()
    spoken.clear()
    controller.start_request.reset_mock()
    qapp.processEvents()

    assert spoken == []
    assert busy == []
    controller.start_request.assert_not_called()
    assert orch._current_web_request_id == new_id
    assert orch.is_web_busy == (next_work == "verify")
    assert controller.is_inflight == (next_work == "chat")


def test_new_verify_progress_and_answer_survive_clear(web_chat, qapp):
    orch, _controller, runtime = web_chat
    orch._begin_verify("old question")
    old_id = orch._current_web_request_id
    orch.clear_history()
    orch._begin_verify("new question")
    new_id = orch._current_web_request_id
    spoken = []
    orch.bubble_text_requested.connect(lambda text, _opts: spoken.append(text))

    runtime.verify_progress.emit(old_id, "old progress")
    runtime.verify_progress.emit(new_id, "new progress")
    qapp.processEvents()
    assert spoken == ["new progress"]
    assert orch.is_web_busy

    runtime.verify_finished.emit(old_id, "old answer")
    runtime.verify_finished.emit(new_id, "new answer")
    runtime.verify_progress.emit(new_id, "progress after finish")
    qapp.processEvents()
    assert spoken == ["new progress", "new answer"]
    assert not orch.is_web_busy


def test_clear_preserves_web_request_started_by_cancellation_observer(web_chat):
    orch, controller, _runtime = web_chat
    orch._begin_web_read("https://old.example", "old question")
    old_id = orch._current_web_request_id
    controller.clear_history.side_effect = lambda: orch._begin_web_read_current("new question")
    busy, cleared = [], []
    orch.busy_cursor_requested.connect(busy.append)
    orch.bubble_clear_requested.connect(lambda: cleared.append(True))

    orch.clear_history()

    assert orch.is_web_busy
    assert orch._current_web_request_id not in (None, old_id)
    assert orch._pending_web_question == "new question"
    assert orch._auto_read_used
    assert busy == [True]
    assert cleared == []


@pytest.mark.parametrize("kind", ["read", "read_current", "login", "verify"])
def test_clear_prevents_queued_browser_work_from_starting(web_chat, kind):
    orch, controller, runtime = web_chat
    old_work = Mock()
    setattr(runtime, f"_do_{kind}", old_work)
    begin = {
        "read": lambda: orch._begin_web_read("https://old.example", "old question"),
        "read_current": lambda: orch._begin_web_read_current("old question"),
        "login": lambda: orch._begin_login("https://old.example"),
        "verify": lambda: orch._begin_verify("old question"),
    }[kind]
    begin()
    # New work may be submitted during the cancellation notification.
    controller.clear_history.side_effect = lambda: orch._begin_web_read(
        "https://new.example", "new"
    )
    new_work = Mock()
    runtime._do_read = new_work
    orch.clear_history()
    new_id = orch._current_web_request_id
    runtime.shutdown()
    runtime._run_loop()

    old_work.assert_not_called()
    new_work.assert_called_once_with(new_id, "https://new.example")

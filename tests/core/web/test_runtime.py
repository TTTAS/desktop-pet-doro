"""WebRuntime signal contracts without live browser or network access."""

import gc
import threading
import weakref
from unittest.mock import ANY, Mock

import pytest

from doro_app.core.web.runtime import WebRuntime


def test_verify_tags_progress_and_completion_with_request_id(qapp, tmp_path):
    runtime = WebRuntime(tmp_path)
    provider = Mock()
    provider.search.return_value = []
    ask = Mock()
    progress, finished = [], []
    runtime.verify_progress.connect(lambda *args: progress.append(args))
    runtime.verify_finished.connect(lambda *args: finished.append(args))

    runtime._do_verify("request-1", "question", ask, provider)

    assert progress
    assert all(len(args) == 2 and args[0] == "request-1" for args in progress)
    assert len(finished) == 1
    assert finished[0][0] == "request-1"
    assert finished[0][1]
    ask.assert_not_called()


@pytest.mark.parametrize("kind", ["read", "read_current", "login", "verify"])
def test_cancel_pending_request_skips_old_work_and_runs_new(qapp, tmp_path, kind):
    runtime = WebRuntime(tmp_path)
    work = Mock()
    setattr(runtime, f"_do_{kind}", work)
    args = {
        "read": ("https://example.test",),
        "read_current": (),
        "login": ("https://example.test",),
        "verify": ("question", Mock(), Mock()),
    }[kind]
    submit = getattr(runtime, f"submit_{kind}")
    submit("old", *args)
    assert runtime.cancel_pending_request("old")
    assert not runtime.cancel_pending_request("old")
    submit("new", *args)
    runtime.shutdown()
    runtime._run_loop()

    if kind == "verify":
        work.assert_called_once_with("new", *args, should_cancel=ANY)
        assert not work.call_args.kwargs["should_cancel"]()
    else:
        work.assert_called_once_with("new", *args)
    assert not runtime.cancel_pending_request("new")


def test_cancel_does_not_interrupt_running_request_or_website_operation(qapp, tmp_path):
    runtime = WebRuntime(tmp_path)
    entered, release = threading.Event(), threading.Event()
    executed, worker_threads = [], []

    def read(request_id, _url):
        worker_threads.append(threading.get_ident())
        executed.append(request_id)
        if request_id == "running":
            entered.set()
            assert release.wait(2)

    def operate(_goal, _ask):
        worker_threads.append(threading.get_ident())
        executed.append("operation")

    runtime._do_read = read
    runtime._do_operation = operate
    runtime._close_session = lambda: worker_threads.append(threading.get_ident())
    runtime.submit_read("running", "https://example.test")
    runtime.start()
    try:
        assert entered.wait(2)
        assert not runtime.cancel_pending_request("running")
        runtime.submit_read("cancelled", "https://old.example")
        runtime.submit_operation("existing operation", Mock())
        assert runtime.cancel_pending_request("cancelled")
        assert not runtime._cancel.is_set()
        runtime.submit_read("new", "https://new.example")
    finally:
        runtime.shutdown()
        release.set()
        runtime._thread.join(2)
    assert not runtime._thread.is_alive()
    assert executed == ["running", "operation", "new"]
    assert worker_threads and set(worker_threads) == {runtime._thread.ident}
    assert runtime._thread.ident != threading.get_ident()


def test_cancel_releases_captured_request_before_worker_drains_queue(qapp, tmp_path):
    runtime = WebRuntime(tmp_path)
    ask = lambda _prompt: None
    ref = weakref.ref(ask)
    runtime.submit_verify("old", "question", ask, Mock())
    del ask
    assert ref() is not None

    assert runtime.cancel_pending_request("old")
    gc.collect()
    assert ref() is None


def test_reused_id_does_not_run_new_request_in_old_queue_position(qapp, tmp_path):
    runtime = WebRuntime(tmp_path)
    executed = []
    runtime._do_read = lambda _id, url: executed.append(url)
    runtime.submit_read("reused", "old")
    assert runtime.cancel_pending_request("reused")
    runtime.submit_read("middle", "middle")
    runtime.submit_read("reused", "new")
    runtime.shutdown()
    runtime._run_loop()
    assert executed == ["middle", "new"]


@pytest.mark.parametrize("kind", ["read", "verify"])
def test_failed_request_releases_registration_and_worker_continues(qapp, tmp_path, kind):
    runtime = WebRuntime(tmp_path)
    executed = []

    def work(request_id, *_args, **_kwargs):
        executed.append(request_id)
        if request_id == "failed":
            raise RuntimeError("controlled failure")

    runtime._do_read = work
    if kind == "verify":
        runtime._do_verify = work
        runtime.submit_verify("failed", "question", Mock(), Mock())
    else:
        runtime.submit_read("failed", "https://example.test")
    runtime.submit_read("next", "https://example.test")
    runtime.shutdown()
    runtime._run_loop()
    assert executed == ["failed", "next"]
    assert not runtime.cancel_pending_request("failed")
    assert not runtime.cancel_request("failed")


@pytest.mark.parametrize("stage", ["search", "snapshot", "llm"])
def test_cancel_running_verify_allows_fresh_work_and_cleans_up_on_worker(qapp, tmp_path, stage):
    from doro_app.core.chat.orchestrator import ChatOrchestrator
    from doro_app.core.web.search_providers import SearchResult
    from doro_app.core.web.session import PageView

    runtime = WebRuntime(tmp_path)
    entered, release, next_done = threading.Event(), threading.Event(), threading.Event()
    calls, close_threads, finished = [], [], []

    def checkpoint(name):
        calls.append(name)
        if stage == name:
            entered.set()
            assert release.wait(2)

    def search(_query, _limit):
        checkpoint("search")
        return [SearchResult(url="https://a.test", title="A", snippet="summary")]

    session = Mock()
    session.ensure_open.return_value = None
    session.goto.return_value = None
    session.snapshot.side_effect = lambda **_kwargs: (
        checkpoint("snapshot"),
        PageView(url="https://a.test", title="A", text="content"),
    )[1]
    session.close.side_effect = lambda: close_threads.append(threading.get_ident())
    runtime._session = session
    ask = lambda _prompt: (checkpoint("llm"), "old answer")[1]
    provider = Mock()
    provider.search.side_effect = search
    runtime.verify_finished.connect(lambda *args: finished.append(args))
    orch = ChatOrchestrator(Mock(is_inflight=False), Mock(), Mock(), web_runtime=runtime)
    orch._make_verify_ask = lambda: ask
    orch._build_search_provider = lambda: provider
    orch._begin_verify("question")
    old_id = orch._current_web_request_id
    runtime.start()
    try:
        assert entered.wait(2)
        assert not runtime.cancel_pending_request(old_id)
        orch.clear_history()
        assert not orch.is_web_busy
        # Starting a website operation must not reset this request's token.
        runtime._do_operation = Mock()
        runtime.submit_operation("goal", Mock())
        fresh_provider = Mock()
        fresh_provider.search.return_value = []
        fresh_ask = Mock()
        runtime.submit_verify("new", "next", fresh_ask, fresh_provider)
        runtime._queue.put(next_done.set)
        release.set()
        assert next_done.wait(2)
        assert not runtime.cancel_request(old_id)
        assert not runtime.cancel_request("new")
    finally:
        release.set()
        runtime.shutdown()
        runtime._thread.join(2)
    qapp.processEvents()
    assert not runtime._thread.is_alive()
    assert calls == ["search", "snapshot", "llm"][: ["search", "snapshot", "llm"].index(stage) + 1]
    assert close_threads == [runtime._thread.ident]
    assert len(finished) == 1 and finished[0][0] == "new"
    assert runtime._session is None
    runtime._do_operation.assert_called_once()

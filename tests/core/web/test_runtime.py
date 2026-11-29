"""WebRuntime signal contracts without live browser or network access."""

import gc
import threading
import weakref
from unittest.mock import Mock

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


def test_failed_request_releases_registration_and_worker_continues(qapp, tmp_path):
    runtime = WebRuntime(tmp_path)
    executed = []

    def read(request_id, _url):
        executed.append(request_id)
        if request_id == "failed":
            raise RuntimeError("controlled failure")

    runtime._do_read = read
    runtime.submit_read("failed", "https://example.test")
    runtime.submit_read("next", "https://example.test")
    runtime.shutdown()
    runtime._run_loop()
    assert executed == ["failed", "next"]
    assert not runtime.cancel_pending_request("failed")

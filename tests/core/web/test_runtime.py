"""WebRuntime signal contracts without live browser or network access."""

from unittest.mock import Mock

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

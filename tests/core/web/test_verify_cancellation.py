"""Cooperative cancellation stops at stage boundaries, without live I/O."""

import threading
from types import SimpleNamespace

import pytest

from doro_app.core.web.search_providers import SearchResult
from doro_app.core.web.session import PageView
from doro_app.core.web.verify import VerifyPipeline


@pytest.mark.parametrize(
    "stop_at",
    [
        "before",
        "progress",
        "search",
        "search_error",
        "session",
        "open",
        "goto",
        "snapshot",
        "llm",
        "llm_error",
        None,
    ],
)
def test_cancel_skips_remaining_stages_and_final_answer(stop_at):
    cancelled = threading.Event()
    calls, final = [], []

    def stage(name):
        calls.append(name)
        if stop_at == name:
            cancelled.set()

    def search(_query, _limit):
        stage("search")
        if stop_at == "search_error":
            cancelled.set()
            raise RuntimeError("search unavailable")
        return [
            SearchResult(url=f"https://{host}.test", title=host, snippet="summary")
            for host in ("a", "b")
        ]

    def ensure_open():
        stage("open")

    def goto(url, **_kwargs):
        stage("goto")

    def snapshot(**_kwargs):
        stage("snapshot")
        return PageView(url="https://a.test", title="article", text="page content")

    def session():
        stage("session")
        return SimpleNamespace(ensure_open=ensure_open, goto=goto, snapshot=snapshot)

    def ask(_prompt):
        stage("llm")
        if stop_at == "llm_error":
            cancelled.set()
            raise RuntimeError("model unavailable")
        return "answer"

    progress = []

    def emit_progress(text):
        progress.append(text)
        if stop_at == "progress":
            cancelled.set()

    if stop_at == "before":
        cancelled.set()
    pipeline = VerifyPipeline(
        SimpleNamespace(search=search),
        session,
        ask,
        emit_progress,
        final.append,
        should_cancel=cancelled.is_set,
    )
    pipeline.run("question")

    all_calls = ["search", "session", "open", "goto", "snapshot", "goto", "snapshot", "llm"]
    if stop_at is None:
        assert calls == all_calls
        assert final == ["answer"]
        assert pipeline.keep_browser
    else:
        last_stage = {"search_error": "search", "llm_error": "llm"}.get(stop_at, stop_at)
        expected = (
            []
            if last_stage in {"before", "progress"}
            else all_calls[: all_calls.index(last_stage) + 1]
        )
        assert calls == expected
        assert final == []
        if stop_at == "before":
            assert progress == []

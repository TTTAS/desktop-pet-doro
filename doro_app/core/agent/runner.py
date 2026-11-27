"""Qt glue for the research loop (ADR 0009): one step at a time, cancellable.

Model calls and searches run on short-lived daemon threads; page reads go
through the shared ``WebRuntime`` (its own browser thread). Every result comes
back to the GUI thread through a queued signal tagged with an epoch, so a
cancelled or superseded run can never act on a late answer.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from PySide6 import QtCore

from ...utils.logger import get_logger
from .research import (
    MAX_SECONDS,
    SEARCH_RESULTS,
    AgentStep,
    ResearchState,
    answer_prompt,
    step_prompt,
)

logger = get_logger(__name__)

MAX_REJECTIONS = 2


class ResearchRunner(QtCore.QObject):
    progress = QtCore.Signal(str)
    finished = QtCore.Signal(object)  # validated character reply, or a fallback str

    _step_ready = QtCore.Signal(int, object)
    _search_ready = QtCore.Signal(int, str, object)
    _answer_ready = QtCore.Signal(int, object)

    def __init__(
        self,
        *,
        runtime,
        monotonic: Callable[[], float] = time.monotonic,
        run_in_thread: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        super().__init__()
        self._ask_step: Callable[[str], AgentStep | None] = lambda _p: None
        self._ask_answer: Callable[[str], object] = lambda _p: None
        self._search = None
        self._runtime = runtime
        self._monotonic = monotonic
        self._spawn = run_in_thread or (
            lambda fn: threading.Thread(target=fn, daemon=True, name="doro-research").start()
        )
        self._epoch = 0
        self._active = False
        self._state: ResearchState | None = None
        self._deadline = 0.0
        self._rejections = 0
        self._read_id: str | None = None
        q = QtCore.Qt.ConnectionType.QueuedConnection
        self._step_ready.connect(self._on_step, q)
        self._search_ready.connect(self._on_search, q)
        self._answer_ready.connect(self._on_answer, q)
        if runtime is not None:
            runtime.read_finished.connect(self._on_read, q)

    @property
    def active(self) -> bool:
        return self._active

    @property
    def state(self) -> ResearchState | None:
        return self._state

    # ------------------------------------------------------------------ control
    def start(
        self,
        goal: str,
        user_text: str = "",
        *,
        ask_step: Callable[[str], AgentStep | None],
        ask_answer: Callable[[str], object],
        search_provider,
    ) -> None:
        """Run one research job; settings are frozen by the caller per run."""
        self._ask_step = ask_step
        self._ask_answer = ask_answer
        self._search = search_provider
        self._epoch += 1
        self._active = True
        self._state = ResearchState(goal=goal.strip(), user_text=(user_text or "").strip())
        self._deadline = self._monotonic() + MAX_SECONDS
        self._rejections = 0
        self._read_id = None
        logger.info(f"Research started: {goal[:80]!r}")
        self.progress.emit("doro 來查查看～🔎")
        self._next()

    def cancel(self) -> None:
        """Stop now; anything still on its way is ignored."""
        if not self._active:
            return
        logger.info("Research cancelled by user")
        self._epoch += 1
        self._active = False
        self._read_id = None

    # ------------------------------------------------------------------ loop
    def _next(self) -> None:
        state = self._state
        if not self._active or state is None:
            return
        if state.budget_left <= 0 or self._monotonic() >= self._deadline:
            self._answer()
            return
        epoch, prompt = self._epoch, step_prompt(state)

        def work():
            step = None
            try:
                step = self._ask_step(prompt)
            except Exception as exc:
                logger.info(f"Research step unavailable ({type(exc).__name__})")
            self._step_ready.emit(epoch, step)

        self._spawn(work)

    @QtCore.Slot(int, object)
    def _on_step(self, epoch: int, step) -> None:
        if epoch != self._epoch or not self._active:
            return
        state = self._state
        if step is None:
            self._answer()
            return
        state.record_note(step.note)
        problem = state.check(step)
        if problem:
            self._rejections += 1
            logger.info(f"Research step refused: {problem}")
            state.last_problem = problem
            if self._rejections >= MAX_REJECTIONS:
                self._answer()
            else:
                self._next()
            return
        state.last_problem = ""
        n = state.steps_done + 1
        if step.action == "answer":
            self._answer()
        elif step.action == "read":
            url = step.url.strip()
            logger.info(f"Research read: {url}")
            self.progress.emit(f"({n}/{state.max_steps}) 讀：{url}")
            self._read_id = f"research-{epoch}-{n}"
            self._runtime.submit_read(self._read_id, url)
        else:
            query = " ".join(step.query.split())
            logger.info(f"Research search: {query!r}")
            self.progress.emit(f"({n}/{state.max_steps}) 搜尋：{query}")

            def work():
                results = []
                try:
                    results = list(self._search.search(query, SEARCH_RESULTS) or [])
                except Exception as exc:
                    logger.info(f"Research search failed ({type(exc).__name__})")
                self._search_ready.emit(epoch, query, results)

            self._spawn(work)

    @QtCore.Slot(str, object)
    def _on_read(self, request_id: str, result) -> None:
        if not self._active or request_id != self._read_id:
            return
        self._read_id = None
        self._state.record_read(
            getattr(result, "url", ""),
            getattr(result, "title", ""),
            getattr(result, "text", ""),
            getattr(result, "error", None),
        )
        self._next()

    @QtCore.Slot(int, str, object)
    def _on_search(self, epoch: int, query: str, results) -> None:
        if epoch != self._epoch or not self._active:
            return
        self._state.record_search(query, results or [])
        self._next()

    # ------------------------------------------------------------------ answer
    def _answer(self) -> None:
        epoch, prompt = self._epoch, answer_prompt(self._state)
        self.progress.emit("doro 整理一下查到的東西…")

        def work():
            reply = None
            try:
                reply = self._ask_answer(prompt)
            except Exception as exc:
                logger.info(f"Research answer unavailable ({type(exc).__name__})")
            self._answer_ready.emit(epoch, reply)

        self._spawn(work)

    @QtCore.Slot(int, object)
    def _on_answer(self, epoch: int, reply) -> None:
        if epoch != self._epoch or not self._active:
            return
        self._active = False
        logger.info(f"Research finished after {self._state.steps_done} step(s)")
        self.finished.emit(reply or "doro 查了一下，可是整理不出答案…")

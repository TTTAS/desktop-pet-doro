"""One hover gesture holds a dispatcher phase until the pointer rests."""

from __future__ import annotations

import random
import time
from collections.abc import Callable

from .catalog import PRIORITY_CLICK
from .director import ReactionDirector
from .timeline import SpeakStep, StateStep, Timeline


class PettingPhase:
    """The dispatcher owns restoration across both poses and on cancellation."""

    def __init__(
        self,
        director: ReactionDirector,
        *,
        keys: dict[str, str],
        quiet: Callable[[], bool],
        expression: Callable[[str], None],
        clear_line: Callable[[str], None],
        lines: Callable[[str], list[str]] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._director = director
        self._keys = keys
        self._quiet = quiet
        self._expression = expression
        self._clear_line = clear_line
        self._last_line = ""
        self._lines = lines
        self._clock = clock
        self._silent_until = 0.0
        self._done: Callable[[], None] | None = None

    def start(self, on_done: Callable[[], None], on_fail: Callable[[str], None]) -> None:
        self._silent = self._quiet() or self._clock() < self._silent_until
        self._done = on_done
        if not self._play("petted", "嘿嘿～", "heart"):
            self._done = None
            on_fail("A higher priority reaction is playing")

    def happier(self) -> None:
        if self._done is not None:
            self._play("petted_happy", "好舒服，再摸一下嘛！", "wiggle")

    def _play(self, slot: str, default: str, effect: str) -> bool:
        line = ""
        if not self._silent and not self._quiet():
            pool = self._lines(slot) if self._lines else []
            line = random.choice(pool) if pool else default
        timeline = Timeline(
            name=slot,
            priority=PRIORITY_CLICK,
            steps=(StateStep(self._keys[slot], force=True), SpeakStep(line)),
        )
        if not self._director.play(timeline):
            return False
        if line:
            self._last_line = line
        self._expression(effect)
        return True

    def finish(self) -> None:
        if self._done is not None:
            done = self._done
            self.cancel()
            done()

    def cancel(self) -> None:
        self._done = None
        self._silent_until = self._clock() + 10.0
        if self._last_line:
            self._clear_line(self._last_line)
            self._last_line = ""

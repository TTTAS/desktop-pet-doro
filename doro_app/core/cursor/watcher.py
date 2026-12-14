"""Sample global motion separately from movement relative to Doro."""

from collections import deque
from collections.abc import Callable
from itertools import pairwise
from math import hypot
from time import monotonic
from typing import TYPE_CHECKING

from PySide6 import QtCore

from .port import CursorPort, desktop_point

if TYPE_CHECKING:
    from ...ui.window import DoroWindow


class CursorWatcher(QtCore.QObject):
    """Emit once per visit, idle period or shake burst. Distances use Doro's logical pixels."""

    cursor_near = QtCore.Signal(float)
    cursor_left = QtCore.Signal()
    cursor_lingering = QtCore.Signal(float)
    cursor_shaking = QtCore.Signal()
    cursor_idle = QtCore.Signal(float)
    cursor_returned = QtCore.Signal()

    def __init__(
        self,
        window: "DoroWindow",
        port: CursorPort,
        *,
        clock: Callable[[], float] = monotonic,
        near_widths: float = 1.5,
        linger_seconds: float = 4.0,
        idle_seconds: float = 300.0,
        shake_speed: float = 1500.0,
    ) -> None:
        super().__init__(window)
        self._window = window
        self._port = port
        self._clock = clock
        self._near_widths = near_widths
        self._linger_seconds = linger_seconds
        self._idle_seconds = idle_seconds
        self._shake_speed = shake_speed
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._sample)
        self._reset()

    def _reset(self) -> None:
        self._side: str | None = None
        self._entered: float | None = None
        self._lingered = False
        self._idle = False
        self._last_motion = 0.0
        self._shaking = False
        self._samples: deque[tuple[float, int, int]] = deque()

    @property
    def cursor_side(self) -> str | None:
        """Left or right of the visual foot, or None before the first sample."""
        return self._side

    def set_enabled(self, enabled: bool) -> None:
        if not enabled:
            self.stop()
        elif not self._timer.isActive():
            self._timer.start(100)

    def stop(self) -> None:
        self._timer.stop()
        self._reset()

    def _sample(self) -> None:
        now = self._clock()
        (x, y), _ = desktop_point(self._port.position())
        width = self._window.sprite_contact_rect().width()
        (fx, fy), scale = desktop_point(self._window.foot_position().toTuple())
        distance = hypot(x - fx, y - fy) / scale
        self._side = "left" if x < fx else "right"
        slow = not self._window.isVisible() or distance > 3 * width
        interval = 500 if slow else 100
        if self._timer.interval() != interval:
            self._timer.setInterval(interval)

        self._check_visit(now, distance, width)
        self._check_motion(now, x, y, scale)

    def _check_visit(self, now: float, distance: float, width: int) -> None:
        if distance > self._near_widths * width:
            if self._entered is not None:
                self._entered = None
                self.cursor_left.emit()
        elif self._entered is None:
            self._entered = now
            self._lingered = False
            self.cursor_near.emit(distance)
        elif not self._lingered and now - self._entered >= self._linger_seconds:
            self._lingered = True
            self.cursor_lingering.emit(now - self._entered)

    def _check_motion(self, now: float, x: int, y: int, scale: float) -> None:
        # Doro can walk past a stationary pointer. Only global motion ends idle.
        if not self._samples or self._samples[-1][1:] != (x, y):
            self._last_motion = now
            if self._idle:
                self._idle = False
                self.cursor_returned.emit()
        elif not self._idle and now - self._last_motion >= self._idle_seconds:
            self._idle = True
            self.cursor_idle.emit(now - self._last_motion)

        self._samples.append((now, x, y))
        while self._samples[0][0] < now - 0.6:
            self._samples.popleft()
        shaking = self._is_shaking(scale)
        if shaking and not self._shaking:
            self.cursor_shaking.emit()
        self._shaking = shaking

    def _is_shaking(self, scale: float) -> bool:
        reversals = 0
        last_dx = last_dy = 0
        for (start, x0, y0), (end, x1, y1) in pairwise(self._samples):
            dx, dy = x1 - x0, y1 - y0
            if dx == dy == 0:
                continue
            if end > start and hypot(dx, dy) > self._shake_speed * scale * (end - start):
                return True
            if dx * last_dx + dy * last_dy < 0:
                reversals += 1
            last_dx, last_dy = dx, dy
        return reversals >= 4

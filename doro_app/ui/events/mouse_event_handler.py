"""Mouse event handler for DoroWindow."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable

from PySide6 import QtCore, QtGui


class MouseEventHandler(QtCore.QObject):
    """
    Handles all mouse events for the Doro window.

    This class decouples mouse event handling from the window,
    using signals to communicate actions instead of direct window manipulation.

    Signals:
        window_drag_requested: Emitted when window should be moved (with delta position)
        drag_started: Emitted once per gesture when movement first exceeds
            the click/drag threshold — wired by the app to cancel any
            in-flight movement + queued click so dragging Doro mid-walk
            doesn't fire an unwanted click at the end.
        drag_finished: Emitted once on release or cancellation of a drag.
        click_detected: Emitted when a click (not drag) is detected
        user_activity_detected: Emitted when any user interaction occurs
    """

    # Signals
    window_drag_requested = QtCore.Signal(QtCore.QPoint)  # global position for window
    drag_started = QtCore.Signal()
    drag_finished = QtCore.Signal()
    click_detected = QtCore.Signal()
    user_activity_detected = QtCore.Signal()
    petting_started = QtCore.Signal()
    petting_happy = QtCore.Signal()
    petting_finished = QtCore.Signal()

    def __init__(self, click_threshold: int = 5, *, clock: Callable[[], float] = time.monotonic):
        """
        Initialize mouse event handler.

        Args:
            click_threshold: Minimum movement distance to count as drag (pixels)
        """
        super().__init__()
        self._click_threshold = click_threshold
        self._clock = clock
        self._turns: deque[float] = deque(maxlen=3)
        self._last_x: float | None = None
        self._direction = 0
        self._petting_since: float | None = None
        self._last_stroke = 0.0
        self._happy = False
        self._stop_petting = QtCore.QTimer(self)
        self._stop_petting.setSingleShot(True)
        self._stop_petting.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self._stop_petting.setInterval(1000)
        self._stop_petting.timeout.connect(self.finish_petting)

        # Internal state
        self._drag_pos: QtCore.QPoint | None = None
        self._click_press_pos: QtCore.QPointF | None = None
        self._click_was_dragging = False

    @property
    def is_dragging(self) -> bool:
        return self._click_was_dragging

    def handle_press(self, event: QtGui.QMouseEvent, frame_geometry: QtCore.QRect) -> bool:
        """
        Handle mouse press event.

        Args:
            event: Mouse event
            frame_geometry: Current window frame geometry

        Returns:
            True if event was handled, False to pass to parent
        """
        self.finish_petting()
        self.user_activity_detected.emit()

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            # Start window drag
            self._drag_pos = event.globalPosition().toPoint() - frame_geometry.topLeft()
            self._click_press_pos = event.globalPosition()
            self._click_was_dragging = False
            return True

        return False

    def handle_move(self, event: QtGui.QMouseEvent, sprite: QtCore.QRect | None = None) -> bool:
        """
        Handle mouse move event.

        Args:
            event: Mouse event

        Returns:
            True if event was handled, False to pass to parent
        """
        if event.buttons() == QtCore.Qt.MouseButton.NoButton and self._drag_pos is None:
            if sprite is not None:
                self._hover(event, sprite)
            return False

        self.finish_petting()
        # Track user activity if dragging
        if event.buttons() & QtCore.Qt.MouseButton.LeftButton:
            self.user_activity_detected.emit()

        # Handle window drag
        if self._drag_pos is not None and event.buttons() & QtCore.Qt.MouseButton.LeftButton:
            # Check if movement exceeds click threshold
            if (
                self._click_press_pos is not None
                and not self._click_was_dragging
                and (event.globalPosition() - self._click_press_pos).manhattanLength()
                > self._click_threshold
            ):
                self._click_was_dragging = True
                # One-shot: fires only on the false→true transition so
                # downstream cancel handlers run once per drag gesture.
                self.drag_started.emit()

            # Emit drag request
            if self._click_was_dragging:
                self.window_drag_requested.emit(event.globalPosition().toPoint() - self._drag_pos)
            return True

        return False

    def handle_release(self, event: QtGui.QMouseEvent) -> tuple[bool, bool]:
        """
        Handle mouse release event.

        Args:
            event: Mouse event

        Returns:
            Tuple of (handled, was_click)
            - handled: True if event was handled
            - was_click: True if this was a click (not drag)
        """
        self.user_activity_detected.emit()

        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            # Check if this was a click (not drag)
            was_click = (
                not self._click_was_dragging
                and self._click_press_pos is not None
                and (event.globalPosition() - self._click_press_pos).manhattanLength()
                <= self._click_threshold
            )

            # Reset state
            self.reset()

            # Emit click signal if detected
            if was_click:
                self.click_detected.emit()

            return (True, was_click)

        # Releasing another button must not end an ongoing left-button drag.
        return (False, False)

    def _hover(self, event: QtGui.QMouseEvent, sprite: QtCore.QRect) -> None:
        # The speech panel can grow above or below the sprite during a stroke.
        local = event.position()
        if (
            not QtCore.QRectF(sprite).contains(local)
            or local.y() >= sprite.top() + 0.4 * sprite.height()
        ):
            self.handle_leave()
            return

        # Resizing the bubble changes local coordinates under a stationary cursor.
        now = self._clock()
        if self._petting_since is not None and now - self._last_stroke >= 1.0:
            # A delayed Qt timeout can arrive after the next mouse event.
            self.finish_petting()
        x = event.globalPosition().x()
        if self._last_x is None:
            self._last_x = x
            return
        dx = x - self._last_x
        if dx == 0:
            return
        self._last_x = x
        if dx * self._direction < 0:
            self._turns.append(now)
        self._direction = 1 if dx > 0 else -1

        if self._petting_since is None:
            if len(self._turns) < 3 or now - self._turns[0] > 1.2:
                return
            self._petting_since = now
            self.user_activity_detected.emit()
            self.petting_started.emit()
        elif not self._happy and now - self._petting_since >= 4.0:
            self._happy = True
            self.petting_happy.emit()
        self._last_stroke = now
        self._stop_petting.start()

    def handle_leave(self):
        """Break the stroke sequence, keeping the one-second release delay."""
        self._turns.clear()
        self._last_x = None
        self._direction = 0

    def finish_petting(self) -> None:
        self.handle_leave()
        self._stop_petting.stop()
        if self._petting_since is not None:
            self._petting_since = None
            self._happy = False
            self.petting_finished.emit()

    def reset(self):
        """Reset internal state (e.g., when window loses focus)."""
        self.finish_petting()
        was_dragging = self._click_was_dragging
        self._drag_pos = None
        self._click_press_pos = None
        self._click_was_dragging = False
        if was_dragging:
            self.drag_finished.emit()

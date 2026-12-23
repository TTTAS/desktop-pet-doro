"""Read Qt global positions without installing a mouse hook."""

import sys
from typing import Protocol

from PySide6 import QtCore, QtGui

from ..automation.coordinates import compute_physical_pixel_at


class CursorPort(Protocol):
    def position(self) -> tuple[int, int]:
        """Global Qt logical coordinates, including negative monitor origins."""
        ...


class QtCursorPort:
    def position(self) -> tuple[int, int]:
        return QtGui.QCursor.pos().toTuple()


def desktop_point(point: tuple[int, int]) -> tuple[tuple[int, int], float]:
    """Return a common desktop pixel position and pixels per logical unit.

    Qt's logical screens can have a gap at a Windows scaling boundary.
    Map each endpoint from its own screen origin before subtracting them.
    macOS already uses a continuous desktop in points.
    """
    screen = QtGui.QGuiApplication.screenAt(QtCore.QPoint(*point))
    if screen is None or sys.platform == "darwin":
        return point, 1.0
    scale = screen.devicePixelRatio()
    pixels = compute_physical_pixel_at(
        point,
        screen_origin_logical=screen.geometry().topLeft().toTuple(),
        device_pixel_ratio=scale,
    )
    return pixels, scale

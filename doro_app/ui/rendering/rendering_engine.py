"""Rendering engine for the Doro sprite."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6 import QtCore, QtGui

from ..viewmodels.doro_viewmodel import DoroViewModel

if TYPE_CHECKING:
    from .sprite_renderer import SpriteRenderer


class RenderingEngine:
    """
    Places the sprite inside the window and delegates drawing to a
    SpriteRenderer implementation. The speech bubble is drawn by
    ``ui.components.speech_bubble_window``.
    This class does not depend on DoroWindow, only on ViewModel.
    """

    def __init__(self, view_model: DoroViewModel):
        """
        Initialize the rendering engine.

        Args:
            view_model: ViewModel containing presentation state
        """
        self._view_model = view_model

    def calculate_sprite_center(self, window_size: QtCore.QSize) -> QtCore.QPointF:
        """Sprite centre inside the window.

        The window is always sized to the character (the speech bubble lives in
        its own ``SpeechBubbleWindow``), so the sprite is simply centred.
        """
        return QtCore.QPointF(window_size.width() / 2.0, window_size.height() / 2.0)

    def render_sprite(
        self,
        painter: QtGui.QPainter,
        sprite_renderer: SpriteRenderer,
        sprite_center: QtCore.QPointF,
        bob: float = 0.0,
        scale: float = 1.0,
    ) -> None:
        """
        Render the sprite via the supplied *sprite_renderer*.

        The renderer is responsible for drawing the character
        (GIF, Spine, or fallback) — this method only delegates.
        """
        sprite_renderer.render(painter, sprite_center, bob, scale)

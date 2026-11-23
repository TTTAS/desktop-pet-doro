"""Sprite controller — manages sprite loading and the active SpriteRenderer."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6 import QtCore, QtGui

from ...utils.logger import get_logger
from ..components.gif_player import GifPlayer
from ..rendering.gif_sprite_renderer import GifSpriteRenderer
from ..rendering.sprite_renderer import SpriteRenderer

if TYPE_CHECKING:
    from ..viewmodels.doro_viewmodel import DoroViewModel

logger = get_logger(__name__)


class SpriteController(QtCore.QObject):
    """
    Manages sprite loading for the single GifSpriteRenderer.

    GIF, APNG and WebP all go through the same QMovie path; there is no
    second renderer (Live2D was removed, Spine is not planned).
    """

    # Signals
    sprite_renderer_changed = QtCore.Signal()  # renderer replaced or content updated
    sprite_size_changed = QtCore.Signal(QtCore.QSize)  # new_size
    frame_changed = QtCore.Signal(int)  # frame_number
    repaint_requested = QtCore.Signal()

    def __init__(self, view_model: DoroViewModel) -> None:
        super().__init__()
        self._view_model = view_model
        self._gif_player = GifPlayer()
        self._gif_renderer = GifSpriteRenderer(view_model)
        self._current_movie: QtGui.QMovie | None = None
        self._drag_movie: QtGui.QMovie | None = None
        self._pet_click_movie: QtGui.QMovie | None = None
        self._pet_click_last_frame = -1
        self._pet_click_timer = QtCore.QTimer(self)
        self._pet_click_timer.setSingleShot(True)
        self._pet_click_timer.timeout.connect(self.end_pet_click_animation)

    @property
    def renderer(self) -> SpriteRenderer:
        """The sprite renderer."""
        return self._gif_renderer

    @property
    def gif_player(self) -> GifPlayer:
        """GifPlayer instance (needed by Window for resource cleanup)."""
        return self._gif_player

    def dispose_all(self) -> None:
        """Release sprite resources (call on application exit)."""
        self.end_drag_animation()
        self.end_pet_click_animation()

    def load_sprite(self, path: str | Path | None) -> bool:
        """
        Load a sprite from *path*.

        GIF, APNG and WebP are all loaded as a QMovie.
        """
        if not path:
            self._clear()
            return False

        path_obj = Path(path) if isinstance(path, str) else path
        if not path_obj.exists():
            logger.warning(f"Sprite file not found: {path}")
            self._clear()
            return False

        # Default: GIF
        return self._load_gif(path_obj)

    def set_movie_directly(self, movie: QtGui.QMovie, sprite_size: QtCore.QSize) -> None:
        """
        Set a QMovie directly (used by TransitionPlayer for transition GIFs).

        This bypasses the normal load path — the caller owns the movie lifetime.
        """
        self._gif_renderer.set_movie(movie)
        self._view_model.set_sprite_size(sprite_size)
        self.sprite_renderer_changed.emit()
        self.repaint_requested.emit()

    def start_pet_click_animation(self, path: Path) -> bool:
        """Play one loop over the current sprite; subsequent clicks restart it."""
        if self._drag_movie is not None:
            return False
        movie = self._gif_player.load(path, size=self._view_model.sprite_size)
        if movie is None:
            return False
        self.end_pet_click_animation()
        self._pet_click_movie = movie
        self._pet_click_last_frame = movie.currentFrameNumber()
        movie.frameChanged.connect(self._on_pet_click_frame_changed)
        movie.finished.connect(self.end_pet_click_animation)
        self._gif_renderer.set_temporary_movie(movie)
        # Static images have no future frame/finished signal; also bound
        # malformed playback so a gesture can never permanently hide Doro.
        self._pet_click_timer.start(400 if movie.frameCount() == 1 else 30000)
        self.repaint_requested.emit()
        return True

    def end_pet_click_animation(self) -> None:
        """Release the gesture and reveal the latest normal/transition sprite."""
        self._pet_click_timer.stop()
        movie, self._pet_click_movie = self._pet_click_movie, None
        if movie is None:
            return
        self._gif_renderer.set_temporary_movie(None)
        movie.frameChanged.disconnect(self._on_pet_click_frame_changed)
        movie.finished.disconnect(self.end_pet_click_animation)
        self._gif_player.stop(movie)
        self.repaint_requested.emit()

    def _on_pet_click_frame_changed(self, frame_number: int) -> None:
        if self._pet_click_last_frame > 0 and frame_number <= self._pet_click_last_frame:
            self.end_pet_click_animation()
            return
        self._pet_click_last_frame = frame_number
        self.repaint_requested.emit()

    def start_drag_animation(self, path: Path) -> bool:
        """Play a temporary gesture sprite without changing persisted state."""
        if self._drag_movie is not None:
            return True
        movie = self._gif_player.load(path, size=self._view_model.sprite_size)
        if movie is None:
            return False
        self.end_pet_click_animation()
        self._drag_movie = movie
        movie.frameChanged.connect(self._on_drag_frame_changed)
        movie.finished.connect(movie.start)
        self._gif_renderer.set_temporary_movie(movie)
        self.repaint_requested.emit()
        return True

    def end_drag_animation(self) -> None:
        """Reveal the latest normal/transition sprite and release the drag movie."""
        movie, self._drag_movie = self._drag_movie, None
        if movie is None:
            return
        self._gif_renderer.set_temporary_movie(None)
        movie.frameChanged.disconnect(self._on_drag_frame_changed)
        movie.finished.disconnect(movie.start)
        self._gif_player.stop(movie)
        self.repaint_requested.emit()

    def _on_drag_frame_changed(self, _frame_number: int) -> None:
        self.repaint_requested.emit()

    # ── Private helpers ────────────────────────────────────────

    def _load_gif(self, path: Path) -> bool:
        try:
            movie = self._gif_player.load(str(path))
            if not movie:
                logger.warning(f"Failed to load GIF: {path}")
                self._clear()
                return False

            # Disconnect old movie
            old_movie = self._current_movie
            if old_movie is not None:
                try:
                    old_movie.frameChanged.disconnect(self._on_frame_changed)
                except (TypeError, RuntimeError):
                    pass

            self._current_movie = movie
            movie.frameChanged.connect(self._on_frame_changed)

            self._gif_renderer.set_movie(movie)

            frame_rect = movie.frameRect()
            if frame_rect.isValid():
                frame_size = frame_rect.size()
                self._view_model.set_sprite_size(QtCore.QSize(frame_size))
                self.sprite_size_changed.emit(QtCore.QSize(frame_size))

            self.sprite_renderer_changed.emit()
            self.repaint_requested.emit()

            # Now that the new movie is live, release the previous one. Without
            # this the GifPlayer accumulates a QMovie for every state shown this
            # session — a memory leak, and on Windows each keeps its GIF file
            # open, so editing/deleting that GIF later fails with WinError 32
            # even after Doro has switched away from the state.
            if old_movie is not None:
                self._gif_player.stop(old_movie)

            logger.debug(f"Loaded GIF sprite: {path}")
            return True

        except Exception as e:
            logger.error(f"Error loading sprite {path}: {e}")
            self._clear()
            return False

    def _clear(self) -> None:
        if self._current_movie:
            try:
                self._current_movie.frameChanged.disconnect(self._on_frame_changed)
            except (TypeError, RuntimeError):
                pass
            # Release the file handle too, not just the signal — otherwise the
            # movie lingers in the GifPlayer and keeps its GIF locked.
            self._gif_player.stop(self._current_movie)
            self._current_movie = None

        self._gif_renderer.set_movie(None)
        self.sprite_renderer_changed.emit()
        self.repaint_requested.emit()

    def _on_frame_changed(self, frame_number: int) -> None:
        if not self._current_movie:
            return

        self.frame_changed.emit(frame_number)
        self.repaint_requested.emit()

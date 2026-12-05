"""GIF Player - unified QMovie resource management.

Movies play from owned memory buffers, so editing a displayed asset never
requires closing a file held by this player.
"""

from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtGui
from typing_extensions import Self


def movie_source_path(movie: QtGui.QMovie | None) -> str:
    """Original asset identity for buffered movies, with legacy file fallback."""
    if movie is None:
        return ""
    source = movie.property("doro_source_path") if hasattr(movie, "property") else None
    if isinstance(source, str):
        return source
    return movie.fileName() if hasattr(movie, "fileName") else ""


class GifPlayer:
    """
    Unified GIF player with automatic resource cleanup.

    Manages QMovie lifecycle to prevent memory leaks and ensure
    proper cleanup when dialogs close or components are destroyed.

    Usage:
        # As context manager (recommended):
        with GifPlayer() as player:
            movie = player.load(path, size=QSize(96, 96))
            label.setMovie(movie)
        # Automatically cleaned up

        # Or manual management:
        player = GifPlayer()
        movie = player.load(path)
        label.setMovie(movie)
        # ... later
        player.clear()  # Must call manually
    """

    def __init__(self):
        """Initialize empty GIF player."""
        self._movies: list[QtGui.QMovie] = []

    def load(
        self,
        path: Path | str,
        size: QtCore.QSize | None = None,
        cache_mode: QtGui.QMovie.CacheMode = QtGui.QMovie.CacheMode.CacheAll,
    ) -> QtGui.QMovie | None:
        """
        Load and start playing a GIF.

        Args:
            path: Path to GIF file
            size: Optional size to scale to
            cache_mode: QMovie cache mode (default: CacheAll)

        Returns:
            QMovie object if successful, None if invalid
        """
        # QMovie(filename) keeps a QFile open throughout playback, even with
        # CacheAll. Windows then prevents editing the currently displayed asset.
        try:
            content = Path(path).read_bytes()
        except OSError:
            return None
        movie = QtGui.QMovie()
        buffer = QtCore.QBuffer(movie)  # Own the device for the movie's lifetime.
        buffer.setData(content)
        buffer.open(QtCore.QIODevice.OpenModeFlag.ReadOnly)
        movie.setDevice(buffer)
        movie.setProperty("doro_source_path", str(path))
        if not movie.isValid():
            self._release(movie)
            return None

        movie.setCacheMode(cache_mode)

        if size:
            movie.setScaledSize(size)

        movie.start()
        self._movies.append(movie)
        return movie

    def stop(self, movie: QtGui.QMovie) -> bool:
        """
        Stop and remove a specific movie.

        Args:
            movie: QMovie to stop

        Returns:
            True if movie was found and removed
        """
        if movie in self._movies:
            self._release(movie)
            self._movies.remove(movie)
            return True
        return False

    def clear(self) -> None:
        """Stop and clean up all movies."""
        for movie in self._movies:
            try:
                self._release(movie)
            except RuntimeError:
                # Already deleted
                pass
        self._movies.clear()

    @staticmethod
    def _release(movie: QtGui.QMovie) -> None:
        movie.stop()
        buffer = movie.device()
        movie.setFileName("")  # Detach the image reader before freeing its bytes.
        movie.setProperty("doro_source_path", None)
        if isinstance(buffer, QtCore.QBuffer):
            buffer.close()
            buffer.setData(QtCore.QByteArray())
        movie.deleteLater()

    def count(self) -> int:
        """Get number of active movies."""
        return len(self._movies)

    def __enter__(self) -> Self:
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit - auto cleanup."""
        self.clear()

    def __del__(self):
        """Destructor - ensure cleanup."""
        self.clear()

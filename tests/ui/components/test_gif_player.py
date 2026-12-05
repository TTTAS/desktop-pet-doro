"""Exercise real Qt playback without holding editable source files open."""

import gc
import os
from pathlib import Path

import pytest
from PIL import Image
from PySide6 import QtCore, QtGui

from doro_app.ui.components.gif_player import GifPlayer, movie_source_path


@pytest.fixture
def gif(tmp_path):
    path = tmp_path / "動畫.gif"
    frames = [Image.new("RGB", (8, 8), color) for color in ("red", "blue")]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=100, loop=0)
    return path


def assert_source_closed(path):
    # POSIX permits unlinking open files; Windows enforces this at the file API.
    descriptors = Path("/proc/self/fd")
    if descriptors.exists():
        for fd in descriptors.iterdir():
            try:
                target = os.readlink(fd)
            except OSError:
                continue
            assert target != str(path.resolve())


@pytest.mark.parametrize(
    "cache", [QtGui.QMovie.CacheMode.CacheNone, QtGui.QMovie.CacheMode.CacheAll]
)
def test_playback_survives_replacement_and_deletion(qapp, gif, cache):
    with GifPlayer() as player:
        movie = player.load(gif, cache_mode=cache)
        assert movie is not None
        assert movie_source_path(movie) == str(gif)
        assert player.count() == 1
        assert_source_closed(gif)
        moved = gif.with_name("renamed.gif")
        gif.replace(moved)
        Image.new("RGB", (8, 8), "green").save(gif)
        moved.unlink()
        gif.unlink()
        assert movie_source_path(movie) == str(gif)
        gc.collect()
        # CacheNone forces further reads/seeks after the original has gone.
        assert movie.jumpToFrame(1)
        assert movie.currentImage().pixelColor(0, 0) == QtGui.QColor("blue")
        assert movie.jumpToFrame(0)
        assert movie.currentImage().pixelColor(0, 0) == QtGui.QColor("red")


def test_size_and_string_path(qapp, gif):
    with GifPlayer() as player:
        movie = player.load(str(gif), size=QtCore.QSize(4, 4))
        assert movie is not None
        assert movie.currentPixmap().size() == QtCore.QSize(4, 4)


@pytest.mark.parametrize("kind", ["missing", "invalid", "unreadable"])
def test_failed_load_leaves_player_empty(qapp, gif, monkeypatch, kind):
    if kind == "missing":
        gif.unlink()
    elif kind == "invalid":
        gif.write_bytes(b"not an image")
    else:

        def fail(_path):
            raise PermissionError("file in use")

        monkeypatch.setattr(Path, "read_bytes", fail)
    with GifPlayer() as player:
        assert player.load(gif) is None
        assert player.count() == 0


def test_stop_releases_only_selected_movie_and_buffer_immediately(qapp, gif):
    with GifPlayer() as player:
        first, second = player.load(gif), player.load(gif)
        buffer = first.device()
        assert isinstance(buffer, QtCore.QBuffer)
        assert player.stop(first)
        assert not player.stop(first)
        assert player.count() == 1
        assert not buffer.isOpen()
        assert buffer.size() == 0
        assert second.jumpToFrame(1)


def test_context_manager_releases_all_buffers(qapp, gif):
    with GifPlayer() as player:
        movies = [player.load(gif), player.load(gif)]
        buffers = [movie.device() for movie in movies]
        assert all(isinstance(buffer, QtCore.QBuffer) for buffer in buffers)
    assert player.count() == 0
    assert all(not buffer.isOpen() and buffer.size() == 0 for buffer in buffers)
    player.clear()

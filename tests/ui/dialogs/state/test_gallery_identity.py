"""Thumbnail actions must identify a selection, not its display filename."""

import pytest
from PIL import Image
from PySide6 import QtGui, QtWidgets

from doro_app.ui.dialogs.state.gif_gallery_dialog import GifGalleryDialog


@pytest.fixture
def same_names(tmp_path):
    paths = []
    for folder, color in (("stored", "red"), ("a", "blue"), ("b", "green")):
        path = tmp_path / folder / "walk.gif"
        path.parent.mkdir()
        Image.new("RGB", (8, 8), color).save(path)
        paths.append(path)
    return paths


@pytest.mark.parametrize("reflow", [False, True])
def test_delete_second_same_named_selection(qtbot, same_names, monkeypatch, reflow):
    _, first, second = same_names
    originals = {path: path.read_bytes() for path in same_names}
    gallery = GifGalleryDialog("idle", "Idle", [], allow_empty=True)
    qtbot.addWidget(gallery)
    monkeypatch.setattr(
        QtWidgets.QFileDialog,
        "getOpenFileNames",
        lambda *a, **kw: ([str(first), str(second)], ""),
    )
    gallery._on_add()
    if reflow:
        gallery.resizeEvent(QtGui.QResizeEvent(gallery.size(), gallery.size()))
    gallery._thumbnails[1]._del_btn.click()

    assert gallery.added_paths == [first]
    assert gallery.removed_filenames == []
    assert gallery._count_label.text() == "1 GIF(s)"
    assert {path: path.read_bytes() for path in same_names} == originals
    labels = gallery._thumbnails[0].findChildren(QtWidgets.QLabel)
    assert any(label.toolTip() == str(first) for label in labels)
    gallery.reject()


@pytest.mark.parametrize("clicked_index", [0, 1])
def test_existing_and_pending_same_name_are_distinct(qtbot, same_names, clicked_index):
    stored, pending, _ = same_names
    gallery = GifGalleryDialog("idle", "Idle", [stored], pending_paths=[pending])
    qtbot.addWidget(gallery)
    gallery._thumbnails[clicked_index]._del_btn.click()

    assert gallery.removed_filenames == ([stored.name] if clicked_index == 0 else [])
    assert gallery.added_paths == ([pending] if clicked_index == 0 else [])
    assert [thumb.gif_path for thumb in gallery._thumbnails] == [
        pending if clicked_index == 0 else stored
    ]
    assert stored.exists() and pending.exists()  # Only edit the selection until confirmation.
    gallery.reject()


def test_repeated_source_removes_clicked_occurrence(qtbot, same_names):
    _, first, second = same_names
    gallery = GifGalleryDialog(
        "idle", "Idle", [], allow_empty=True, pending_paths=[first, second, first]
    )
    qtbot.addWidget(gallery)
    gallery._thumbnails[2]._del_btn.click()

    assert gallery.added_paths == [first, second]
    gallery._thumbnails[0]._del_btn.click()
    assert gallery.added_paths == [second]
    gallery._thumbnails[0]._del_btn.click()
    assert gallery.added_paths == []
    assert gallery.removed_filenames == []
    gallery.reject()


def test_old_thumbnail_event_cannot_remove_new_grid_item(qtbot, same_names):
    _, first, second = same_names
    gallery = GifGalleryDialog("idle", "Idle", [], allow_empty=True, pending_paths=[first, second])
    qtbot.addWidget(gallery)
    old_second = gallery._thumbnails[1]
    gallery._thumbnails[0]._del_btn.click()
    # The old widget is queued for deletion; a late click must not edit the rebuilt grid.
    old_second._del_btn.click()
    assert gallery.added_paths == [second]
    gallery._thumbnails[0]._del_btn.click()
    assert gallery.added_paths == []
    gallery.reject()

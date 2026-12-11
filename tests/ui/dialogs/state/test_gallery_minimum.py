"""Required galleries cannot submit or remove their last selected image."""

from unittest.mock import Mock

import pytest
from PIL import Image
from PySide6 import QtCore, QtWidgets

from doro_app.ui.dialogs.state.gif_gallery_dialog import GifGalleryDialog


@pytest.fixture
def images(tmp_path):
    paths = []
    for color in ("red", "blue"):
        path = tmp_path / f"{color}.gif"
        Image.new("RGB", (8, 8), color).save(path)
        paths.append(path)
    return paths


@pytest.fixture
def warning(monkeypatch):
    warning = Mock()
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", warning)
    return warning


def click_button(dialog, text):
    next(b for b in dialog.findChildren(QtWidgets.QPushButton) if b.text() == text).click()


def confirm(dialog, method, qtbot):
    if method == "ok":
        click_button(dialog, "OK")
    elif method == "enter":
        qtbot.keyClick(dialog, QtCore.Qt.Key.Key_Return)
    elif method == "accept":
        dialog.accept()
    else:
        dialog.done(QtWidgets.QDialog.DialogCode.Accepted)


@pytest.mark.parametrize("allow_empty", [False, True])
def test_remove_original_then_pending_respects_minimum(qtbot, images, warning, allow_empty):
    stored, pending = images
    originals = {path: path.read_bytes() for path in images}
    gallery = GifGalleryDialog(
        "idle", "Idle", [stored], pending_paths=[pending], allow_empty=allow_empty
    )
    qtbot.addWidget(gallery)
    gallery._thumbnails[0]._del_btn.click()
    assert gallery.removed_filenames == [stored.name]
    assert gallery.added_paths == [pending]
    gallery._thumbnails[0]._del_btn.click()

    assert gallery.added_paths == ([] if allow_empty else [pending])
    assert warning.call_count == (0 if allow_empty else 1)
    if not allow_empty:
        assert gallery._count_label.text() == "1 GIF(s)"
        assert gallery._gif_player.count() == 1
    gallery.reject()
    assert gallery._gif_player.count() == 0
    assert {path: path.read_bytes() for path in images} == originals


def test_required_gallery_keeps_last_pending_image(qtbot, images, warning):
    gallery = GifGalleryDialog("idle", "Idle", [], pending_paths=images)
    qtbot.addWidget(gallery)
    gallery._thumbnails[0]._del_btn.click()
    assert gallery.added_paths == images[1:]
    gallery._thumbnails[0]._del_btn.click()
    assert gallery.added_paths == images[1:]
    warning.assert_called_once()
    gallery.reject()


@pytest.mark.parametrize("method", ["ok", "enter", "accept", "done"])
@pytest.mark.parametrize("allow_empty", [False, True])
def test_empty_confirmation_and_repair(qtbot, images, warning, monkeypatch, method, allow_empty):
    gallery = GifGalleryDialog("idle", "Idle", [], allow_empty=allow_empty)
    qtbot.addWidget(gallery)
    accepted = Mock()
    gallery.accepted.connect(accepted)
    gallery.show()
    confirm(gallery, method, qtbot)

    if allow_empty:
        assert not gallery.isVisible()
        accepted.assert_called_once()
        warning.assert_not_called()
    else:
        assert gallery.isVisible()
        assert gallery.result() != QtWidgets.QDialog.DialogCode.Accepted
        accepted.assert_not_called()
        warning.assert_called_once()
        monkeypatch.setattr(
            QtWidgets.QFileDialog,
            "getOpenFileNames",
            lambda *a, **kw: ([str(images[0])], ""),
        )
        click_button(gallery, "+ Add GIF(s)")
        assert gallery._gif_player.count() == 1
        confirm(gallery, method, qtbot)
        accepted.assert_called_once()
        warning.assert_called_once()
    assert gallery.result() == QtWidgets.QDialog.DialogCode.Accepted
    assert gallery._gif_player.count() == 0


@pytest.mark.parametrize("method", ["cancel", "escape", "close"])
def test_empty_required_gallery_can_always_be_dismissed(qtbot, warning, method):
    gallery = GifGalleryDialog("idle", "Idle", [])
    qtbot.addWidget(gallery)
    gallery.show()
    if method == "cancel":
        click_button(gallery, "Cancel")
    elif method == "escape":
        qtbot.keyClick(gallery, QtCore.Qt.Key.Key_Escape)
    else:
        gallery.close()
    assert not gallery.isVisible()
    assert gallery.result() == QtWidgets.QDialog.DialogCode.Rejected
    warning.assert_not_called()

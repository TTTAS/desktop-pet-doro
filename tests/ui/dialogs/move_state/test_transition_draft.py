"""A new transition's gallery remains a draft until the outer editor saves."""

from unittest.mock import Mock

import pytest
from PIL import Image
from PySide6 import QtWidgets

from doro_app.core.exceptions import ConfigSaveError
from doro_app.core.state.models import Transition
from doro_app.ui.dialogs.move_state.edit_dialog import EditMoveStateDialog, select_transition_state
from doro_app.ui.dialogs.state.gif_gallery_dialog import GifGalleryDialog


@pytest.fixture
def draft(qtbot, real_state_service, tmp_path, monkeypatch):
    service = real_state_service
    service.add_state("idle", "Idle")
    service.add_state("rest", "Rest")
    sources = []
    for color in ("red", "blue", "green"):
        path = tmp_path / f"{color}.gif"
        Image.new("RGB", (8, 8), color).save(path)
        sources.append(path)
    dialog = EditMoveStateDialog(service, None)
    qtbot.addWidget(dialog)
    dialog.type_combo.setCurrentText("Transition")
    dialog.key_edit.setText(" TARGET ")
    select_transition_state(dialog.from_state_combo, "idle")
    select_transition_state(dialog.to_state_combo, "rest")
    warning = Mock()
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", warning)
    return service, dialog, sources, warning


def choose(dialog, paths, monkeypatch):
    def run(gallery):
        monkeypatch.setattr(
            QtWidgets.QFileDialog,
            "getOpenFileNames",
            lambda *a, **kw: ([str(p) for p in paths], ""),
        )
        gallery._on_add()
        gallery.accept()
        return gallery.result()

    monkeypatch.setattr(GifGalleryDialog, "exec", run)
    dialog._on_manage_transition_gifs()


def test_cancel_new_transition_leaves_no_artwork(draft, monkeypatch):
    service, dialog, sources, _warning = draft
    choose(dialog, sources, monkeypatch)
    assert service.list_transition_gif_paths("target") == []
    dialog.reject()
    assert service.get_transition("target") is None
    assert not list(service._transition_gif_repo.storage_dir.rglob("*.gif"))
    assert all(p.exists() for p in sources)


def test_reopen_and_cancel_gallery_preserves_previous_draft(draft, monkeypatch):
    service, dialog, sources, _warning = draft
    choose(dialog, sources[:2], monkeypatch)

    def cancel(gallery):
        assert gallery.added_paths == sources[:2]
        next(t for t in gallery._thumbnails if t.gif_path == sources[0])._del_btn.click()
        gallery.reject()
        return gallery.result()

    monkeypatch.setattr(GifGalleryDialog, "exec", cancel)
    dialog._on_manage_transition_gifs()
    dialog._on_accept()
    assert len(service.list_transition_gif_paths("target")) == 2


def test_remove_all_draft_images_and_save_without_art(draft, monkeypatch):
    service, dialog, sources, warning = draft
    choose(dialog, sources[:1], monkeypatch)

    def remove(gallery):
        next(t for t in gallery._thumbnails if t.gif_path == sources[0])._del_btn.click()
        gallery.accept()
        return gallery.result()

    monkeypatch.setattr(GifGalleryDialog, "exec", remove)
    dialog._on_manage_transition_gifs()
    dialog._on_accept()
    assert service.get_transition("target") is not None
    assert service.list_transition_gif_paths("target") == []
    warning.assert_not_called()


def test_failed_settings_save_preserves_draft_without_importing(draft, monkeypatch):
    service, dialog, sources, warning = draft
    choose(dialog, sources, monkeypatch)
    with monkeypatch.context() as blocked:
        blocked.setattr(
            service._transition_repo,
            "save_all",
            Mock(side_effect=ConfigSaveError("config", "locked")),
        )
        dialog._on_accept()
    assert service.get_transition("target") is None
    assert service.list_transition_gif_paths("target") == []
    warning.assert_called_once()
    dialog._on_accept()
    assert len(service.list_transition_gif_paths("target")) == 3


@pytest.mark.parametrize("retry", [True, False])
def test_partial_import_retries_only_unfinished_images(draft, monkeypatch, retry):
    service, dialog, sources, warning = draft
    choose(dialog, sources, monkeypatch)
    real_add = service.add_transition_gif

    def partial(key, path):
        if path == sources[1]:
            return False
        if path == sources[2]:
            raise OSError("locked")
        return real_add(key, path)

    with monkeypatch.context() as blocked:
        blocked.setattr(service, "add_transition_gif", partial)
        dialog._on_accept()
    assert dialog.result() != QtWidgets.QDialog.DialogCode.Accepted
    assert service.get_transition("target") is not None
    assert len(service.list_transition_gif_paths("target")) == 1
    warning.assert_called_once()
    assert "已保存" in warning.call_args.args[2]
    if retry:

        def inspect(gallery):
            assert gallery.added_paths == sources[1:]
            gallery.accept()
            return gallery.result()

        monkeypatch.setattr(GifGalleryDialog, "exec", inspect)
        dialog._on_manage_transition_gifs()
        add = Mock(wraps=real_add)
        monkeypatch.setattr(service, "add_transition_gif", add)
        dialog._on_accept()
        assert [call.args[1] for call in add.call_args_list] == sources[1:]
        assert len(service.list_transition_gif_paths("target")) == 3
    else:
        dialog.reject()
        assert len(service.list_transition_gif_paths("target")) == 1


def test_draft_uses_final_key_without_touching_existing_transition(draft, monkeypatch):
    service, dialog, sources, warning = draft
    service.add_transition(Transition("target", "rest", "idle"))
    choose(dialog, sources[:1], monkeypatch)
    dialog._on_accept()
    warning.assert_called_once()
    assert service.list_transition_gif_paths("target") == []
    dialog.key_edit.setText(" RENAMED ")
    dialog._on_accept()
    assert len(service.list_transition_gif_paths("renamed")) == 1
    assert service.list_transition_gif_paths("target") == []


def test_existing_transition_gallery_still_saves_immediately(draft, qtbot, monkeypatch):
    service, _dialog, sources, _warning = draft
    service.add_transition(Transition("target", "idle", "rest"))
    editor = EditMoveStateDialog(service, "target")
    qtbot.addWidget(editor)
    editor._on_action_type_changed("Transition")
    editor.key_edit.setText("target")
    choose(editor, sources[:2], monkeypatch)
    assert len(service.list_transition_gif_paths("target")) == 2
    assert "立即保存" in editor.info_label.text()
    editor.reject()
    assert len(service.list_transition_gif_paths("target")) == 2


def test_switching_to_movement_does_not_import_transition_draft(draft, monkeypatch):
    service, dialog, sources, _warning = draft
    choose(dialog, sources, monkeypatch)
    dialog.type_combo.setCurrentText("Movement")
    dialog.state_combo.setCurrentText("rest")
    dialog._on_accept()
    assert service.get_move_state("target") is not None
    assert service.get_transition("target") is None
    assert not list(service._transition_gif_repo.storage_dir.rglob("*.gif"))

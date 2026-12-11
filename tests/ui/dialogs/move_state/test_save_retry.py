"""Real editor/repository flows keep unsaved choices available for retry."""

from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image
from PySide6.QtWidgets import QMessageBox

from doro_app.core.state.models import Transition
from doro_app.ui.dialogs.move_state.edit_dialog import EditMoveStateDialog, select_transition_state
from doro_app.utils import atomic_file


@pytest.fixture(params=["movement", "transition"])
def editor(request, qtbot, real_state_service, tmp_path, monkeypatch, editing):
    kind = request.param
    service = real_state_service
    for key in ("idle", "old", "new"):
        service.add_state(key, key)
    if editing:
        if kind == "movement":
            service.add_move_state("target", "old")
        else:
            service.add_transition(Transition("target", "idle", "old", "legacy.gif"))
    dialog = EditMoveStateDialog(service, "target" if editing else None)
    qtbot.addWidget(dialog)
    if kind == "transition":
        dialog._on_action_type_changed("Transition")
        select_transition_state(dialog.from_state_combo, "idle")
        select_transition_state(dialog.to_state_combo, "new")
    else:
        dialog.state_combo.setCurrentText("new")
    dialog.key_edit.setText(" TARGET ")
    source = tmp_path / "chosen.gif"
    Image.new("RGB", (8, 8), "red").save(source)
    dialog.selected_gif_path = source
    accepted = Mock()
    dialog.accepted.connect(accepted)
    warning = Mock()
    monkeypatch.setattr(QMessageBox, "warning", warning)
    return kind, service, dialog, source, accepted, warning


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("editing", [False, True])
def test_config_failure_leaves_assets_and_choices_untouched(editor, editing, monkeypatch):
    kind, service, dialog, source, accepted, warning = editor
    repo = service._move_repo if kind == "movement" else service._transition_repo
    get = service.get_move_state if kind == "movement" else service.get_transition
    original = get("target")
    before = snapshot(repo.config_path.parent)
    real_replace = atomic_file.os.replace

    def replace(src, dst):
        if Path(dst) == repo.config_path:
            raise PermissionError("config locked")
        return real_replace(src, dst)

    with monkeypatch.context() as blocked:
        blocked.setattr(atomic_file.os, "replace", replace)
        dialog._on_accept()

    accepted.assert_not_called()
    warning.assert_called_once()
    assert "config locked" in warning.call_args.args[2]
    assert get("target") == original
    assert snapshot(repo.config_path.parent) == before
    assert dialog.selected_gif_path == source
    assert dialog.is_edit == editing
    warning.reset_mock()
    dialog._on_accept()
    accepted.assert_called_once_with()
    warning.assert_not_called()
    assert get("target") is not None
    assert dialog.selected_gif_path is None
    if kind == "transition":
        assert len(service.list_transition_gif_paths("target")) == 1
        assert get("target").transition_gif_id == ("legacy.gif" if editing else None)


@pytest.mark.parametrize("editing", [False])
def test_cancel_after_gif_failure_keeps_saved_settings(editor, editing, monkeypatch):
    kind, service, dialog, _source, accepted, _warning = editor
    method = "set_gif" if kind == "movement" else "add_transition_gif"
    monkeypatch.setattr(service, method, Mock(return_value=False))
    dialog._on_accept()
    dialog.reject()
    accepted.assert_not_called()
    repo = service._move_repo if kind == "movement" else service._transition_repo
    assert "target" in repo.load_all()
    assert not list(service._gif_repo.storage_dir.rglob("*.gif"))


@pytest.mark.parametrize("editing", [False, True])
@pytest.mark.parametrize("failure", ["false", "exception"])
def test_gif_failure_retains_saved_action_and_retries(editor, editing, failure, monkeypatch):
    kind, service, dialog, source, accepted, warning = editor
    method = "set_gif" if kind == "movement" else "add_transition_gif"
    get = service.get_move_state if kind == "movement" else service.get_transition
    original_upload = getattr(service, method)
    failed_upload = (
        Mock(return_value=False) if failure == "false" else Mock(side_effect=OSError("GIF locked"))
    )
    with monkeypatch.context() as blocked:
        blocked.setattr(service, method, failed_upload)
        dialog._on_accept()

    accepted.assert_not_called()
    warning.assert_called_once()
    assert "已保存" in warning.call_args.args[2]
    assert dialog.selected_gif_path == source
    assert dialog.is_edit
    assert not dialog.key_edit.isEnabled()
    if hasattr(dialog, "type_combo"):
        assert not dialog.type_combo.isEnabled()
    assert get("target") is not None
    warning.reset_mock()
    upload = Mock(wraps=original_upload)
    monkeypatch.setattr(service, method, upload)
    dialog._on_accept()
    accepted.assert_called_once_with()
    warning.assert_not_called()
    upload.assert_called_once()
    assert dialog.selected_gif_path is None
    if kind == "transition":
        assert len(service.list_transition_gif_paths("target")) == 1

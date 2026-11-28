"""Creation and partial imports can be retried without losing successful work."""

from unittest.mock import Mock

import pytest
from PySide6 import QtWidgets

from doro_app.core.exceptions import ConfigSaveError
from doro_app.core.state import StateRepository
from doro_app.ui.dialogs.state.add_dialog import AddStateDialog


@pytest.fixture
def creation(qtbot, real_state_service, tmp_path, monkeypatch):
    service = real_state_service
    service.initialize()
    widget = AddStateDialog(service)
    qtbot.addWidget(widget)
    widget.key_edit.setText("NewPose")
    widget.label_edit.setText("New pose")
    warnings = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *args: warnings.append(args[2]))
    paths = []
    for index in range(3):
        path = tmp_path / f"animation{index}.gif"
        path.write_bytes(f"animation {index}".encode())
        paths.append(path)
    return widget, service, paths, warnings


def test_creation_save_failure_preserves_input_and_allows_retry(creation, monkeypatch):
    widget, service, paths, warnings = creation
    widget.selected_gif_paths = paths[:1]
    service.on_states_modified = Mock()

    def fail(*args, **kwargs):
        raise ConfigSaveError("states.json", "disk full")

    with monkeypatch.context() as patch:
        patch.setattr(StateRepository, "save_all", fail)
        widget._on_accept()
    assert service.get_state("newpose") is None
    service.on_states_modified.assert_not_called()
    assert widget.key_edit.text() == "NewPose"
    assert widget.label_edit.text() == "New pose"
    assert widget.selected_gif_paths == paths[:1]
    assert widget.result() != QtWidgets.QDialog.DialogCode.Accepted
    assert "儲存" in warnings[0]
    widget._on_accept()
    assert widget.result() == QtWidgets.QDialog.DialogCode.Accepted
    assert widget.key_edit.text() == "newpose"
    assert service.get_gif_path("newpose").read_bytes() == paths[0].read_bytes()


@pytest.mark.parametrize("count", [1, 3])
@pytest.mark.parametrize("failure", ["false", "settings"])
def test_partial_import_retries_only_pending_files(creation, monkeypatch, count, failure):
    widget, service, paths, warnings = creation
    paths = paths[:count]
    widget.selected_gif_paths = paths.copy()
    method = "set_gif" if count == 1 else "add_gif"
    original = getattr(service, method)
    failed_path = paths[0] if count == 1 else paths[1]

    def fail_one(key, path):
        if path == failed_path:
            if failure == "settings":
                raise ConfigSaveError("states.json", "disk full")
            return False
        return original(key, path)

    with monkeypatch.context() as patch:
        patch.setattr(service, method, fail_one)
        widget._on_accept()
    assert widget.result() != QtWidgets.QDialog.DialogCode.Accepted
    assert widget.selected_gif_paths == [failed_path]
    assert widget.imported_gif_paths == [p for p in paths if p != failed_path]
    assert len(warnings) == 1 and failed_path.name in warnings[0]
    assert not widget.key_edit.isEnabled()
    assert not widget.label_edit.isEnabled()
    widget._on_accept()
    assert widget.result() == QtWidgets.QDialog.DialogCode.Accepted
    assert widget.selected_gif_paths == []
    assert set(widget.imported_gif_paths) == set(paths)
    if count == 3:
        assert len(service.list_gif_paths("newpose")) == 3
        assert {p.read_bytes() for p in service.list_gif_paths("newpose")} == {
            p.read_bytes() for p in paths
        }
    else:
        assert service.get_gif_path("newpose").read_bytes() == paths[0].read_bytes()


@pytest.mark.parametrize("finish", ["reject", "close"])
def test_finish_after_partial_import_keeps_created_state(creation, monkeypatch, finish):
    widget, service, paths, _ = creation
    widget.selected_gif_paths = paths[:1]
    monkeypatch.setattr(service, "set_gif", lambda *_: False)
    widget.show()
    widget._on_accept()
    getattr(widget, finish)()
    assert widget.result() == QtWidgets.QDialog.DialogCode.Accepted
    assert service.get_state("newpose") is not None
    assert widget.selected_gif_paths == paths[:1]


def test_cancel_before_creation_changes_nothing(creation):
    widget, service, _, _ = creation
    widget.reject()
    assert widget.result() == QtWidgets.QDialog.DialogCode.Rejected
    assert service.get_state("newpose") is None


def test_create_without_artwork_still_succeeds(creation):
    widget, service, _, warnings = creation
    widget._on_accept()
    assert widget.result() == QtWidgets.QDialog.DialogCode.Accepted
    assert service.get_state("newpose").label == "New pose"
    assert warnings == []


def test_existing_pose_cannot_be_reused_as_a_retry(creation):
    widget, service, paths, warnings = creation
    existing = service.add_state("newpose", "Existing")
    widget.selected_gif_paths = paths
    widget._on_accept()
    assert widget.result() != QtWidgets.QDialog.DialogCode.Accepted
    assert service.get_state("newpose") == existing
    assert service.list_gif_paths("newpose") == []
    assert warnings

"""Locked transition artwork must be retried without contaminating a new action."""

from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image
from PySide6.QtWidgets import QMessageBox

from doro_app.core.exceptions import ConfigSaveError, GifStorageError
from doro_app.core.state.models import Transition
from doro_app.ui.dialogs.move_state import manager_dialog


@pytest.fixture
def cleanup_case(real_state_service, tmp_path, monkeypatch):
    service = real_state_service
    source = tmp_path / "original.gif"
    Image.new("RGB", (8, 8), "red").save(source)
    service.add_transition(Transition("target", "idle", "rest"))
    service.add_transition_gif("target", source)
    stored = service.list_transition_gif_paths("target")[0]
    locked = {stored}
    unlink = Path.unlink

    def maybe_unlink(path, *args, **kwargs):
        if path in locked:
            raise PermissionError(32, "file is in use", str(path))
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", maybe_unlink)
    return service, source, stored, locked


def test_removed_transition_cleanup_retries_without_touching_pose(cleanup_case):
    service, source, stored, locked = cleanup_case
    service.add_state("target", "Pose with same key")
    service.add_gif("target", source)
    pose = service.get_gif_path("target")
    assert service.remove_transition(" TARGET ")
    assert service.get_transition("target") is None
    assert "target" not in service._transition_repo.load_all()
    assert service.pending_transition_gif_deletions == frozenset({"target"})
    assert not service.pending_gif_deletions
    service.retry_pending_gif_deletions()
    assert stored.exists()
    locked.clear()
    service.retry_pending_gif_deletions()
    assert not stored.exists()
    assert not service.pending_transition_gif_deletions
    assert pose.exists()


@pytest.mark.parametrize("entry", ["settings", "gallery"])
def test_same_key_cannot_reuse_locked_art_and_can_retry(cleanup_case, entry, tmp_path):
    service, _source, stored, locked = cleanup_case
    service.remove_transition("target")
    replacement = tmp_path / "new.gif"
    Image.new("RGB", (8, 8), "blue").save(replacement)
    new = Transition(" TARGET ", "rest", "idle")

    def create():
        if entry == "settings":
            return service.add_transition(new)
        return service.add_transition_gif(" TARGET ", replacement)

    with pytest.raises(GifStorageError, match="target"):
        create()
    assert service.get_transition("target") is None
    assert "target" not in service._transition_repo.load_all()
    assert service.list_transition_gif_paths("target") == [stored]
    locked.clear()
    assert create()
    if entry == "settings":
        assert service.add_transition_gif("target", replacement)
    else:
        assert service.add_transition(new)
    assert not service.pending_transition_gif_deletions
    service.retry_pending_gif_deletions()
    paths = service.list_transition_gif_paths("target")
    assert len(paths) == 1
    assert paths[0].read_bytes() == replacement.read_bytes()


def test_new_gallery_and_existing_edit_keep_their_artwork(cleanup_case):
    service, source, stored, _locked = cleanup_case
    assert service.add_transition_gif(" FRESH ", source)
    assert service.add_transition(Transition("fresh", "rest", "idle"))
    assert len(service.list_transition_gif_paths("fresh")) == 1
    assert service.add_transition(Transition("target", "idle", "happy"))
    assert stored.exists()
    assert not service.pending_transition_gif_deletions


def test_failed_settings_delete_does_not_queue_cleanup(cleanup_case, monkeypatch):
    service, _source, stored, _locked = cleanup_case
    monkeypatch.setattr(
        service._transition_repo, "save_all", Mock(side_effect=ConfigSaveError("config", "locked"))
    )
    with pytest.raises(ConfigSaveError):
        service.remove_transition("target")
    assert not service.pending_transition_gif_deletions
    assert service.get_transition("target") is not None
    assert stored.exists()


def test_directory_access_failure_is_queued_and_retryable(cleanup_case, monkeypatch):
    service, _source, stored, locked = cleanup_case
    with monkeypatch.context() as blocked:
        blocked.setattr(
            service._transition_gif_repo,
            "delete_all_gifs",
            Mock(side_effect=PermissionError("cannot enumerate directory")),
        )
        assert service.remove_transition("target")
        service.retry_pending_gif_deletions()
        assert service.pending_transition_gif_deletions == frozenset({"target"})
    locked.clear()
    service.retry_pending_gif_deletions()
    assert not stored.exists()
    assert not service.pending_transition_gif_deletions


@pytest.mark.parametrize("exit_mode", ["close", "reject", "wrapper", "wrapper-error"])
def test_manager_reports_pending_cleanup_and_retries_on_exit(
    cleanup_case, qtbot, monkeypatch, exit_mode
):
    service, _source, stored, locked = cleanup_case
    monkeypatch.setattr(QMessageBox, "question", Mock(return_value=QMessageBox.StandardButton.Yes))
    information = Mock()
    monkeypatch.setattr(QMessageBox, "information", information)
    warning = Mock()
    monkeypatch.setattr(QMessageBox, "warning", warning)

    def remove_and_unlock(dialog):
        qtbot.addWidget(dialog)
        dialog._on_remove("transition", "target")
        information.assert_called_once()
        assert "已刪除" in information.call_args.args[2]
        assert "清理" in information.call_args.args[2]
        assert not any(card._key == "target" for card in dialog._cards)
        assert stored.exists()
        locked.clear()

    if exit_mode.startswith("wrapper"):

        def run(dialog):
            remove_and_unlock(dialog)
            if exit_mode == "wrapper-error":
                raise RuntimeError("dialog failed")
            return 0

        monkeypatch.setattr(manager_dialog.MoveStateManagerDialog, "exec", run)
        if exit_mode == "wrapper-error":
            with pytest.raises(RuntimeError, match="dialog failed"):
                manager_dialog.show_move_state_manager(service)
        else:
            manager_dialog.show_move_state_manager(service)
    else:
        dialog = manager_dialog.MoveStateManagerDialog(service)
        remove_and_unlock(dialog)
        if exit_mode == "close":
            dialog.close()
        else:
            dialog.reject()
    assert not stored.exists()
    assert not service.pending_transition_gif_deletions
    warning.assert_not_called()

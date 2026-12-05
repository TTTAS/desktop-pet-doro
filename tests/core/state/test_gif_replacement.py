"""Replacing a single animation preserves the last usable file on failure."""

import os
import shutil
from pathlib import Path
from unittest.mock import Mock

import pytest

from doro_app.core.exceptions import ConfigSaveError, GifStorageError
from doro_app.core.state import GifRepository, StateRepository


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("failure", ["copy", "publish"])
def test_store_failure_preserves_original(tmp_path, monkeypatch, existing, failure):
    repo = GifRepository(tmp_path / "storage")
    source = tmp_path / "new.gif"
    source.write_bytes(b"new animation")
    target = repo.storage_dir / "pose.gif"
    if existing:
        target.write_bytes(b"old animation")
    copy = shutil.copy2
    replace = os.replace

    def broken_copy(src, dst, *args, **kwargs):
        if src == source:
            Path(dst).write_bytes(b"partial")
            raise OSError("copy interrupted")
        return copy(src, dst, *args, **kwargs)

    def broken_publish(src, dst, *args, **kwargs):
        if Path(dst) == target:
            raise OSError("target locked")
        return replace(src, dst, *args, **kwargs)

    with monkeypatch.context() as patch:
        if failure == "copy":
            patch.setattr(shutil, "copy2", broken_copy)
        else:
            patch.setattr(os, "replace", broken_publish)
        with pytest.raises(GifStorageError):
            repo.store_gif(source, "pose")
    assert source.read_bytes() == b"new animation"
    assert list(repo.storage_dir.iterdir()) == ([target] if existing else [])
    if existing:
        assert target.read_bytes() == b"old animation"
    assert repo.get_path(repo.store_gif(source, "pose")).read_bytes() == b"new animation"
    assert list(repo.storage_dir.iterdir()) == [target]


@pytest.mark.parametrize("binding", ["none", "primary", "shared", "same_source"])
def test_failed_settings_restore_file_state_and_events(
    real_state_service, temp_gif_storage, temp_state_file, tmp_path, monkeypatch, binding
):
    service = real_state_service
    service.initialize()
    service.add_state("pose", "Pose")
    target = temp_gif_storage / "pose.gif"
    source = tmp_path / "incoming.gif"
    source.write_bytes(b"new animation")
    if binding != "none":
        old = temp_gif_storage / ("shared.gif" if binding == "shared" else "pose.gif")
        old.write_bytes(b"old animation")
        assert service.update_state("pose", gif_id=old.name)
        if binding == "same_source":
            source = old
    service.set_state("pose")
    original = service.get_state("pose")
    before = {p.name: p.read_bytes() for p in temp_gif_storage.iterdir() if p.is_file()}
    saved = temp_state_file.read_bytes()
    service.on_state_changed = Mock()

    def fail(*args, **kwargs):
        raise ConfigSaveError(str(temp_state_file), "disk full")

    with monkeypatch.context() as patch:
        patch.setattr(StateRepository, "save_all", fail)
        with pytest.raises(ConfigSaveError):
            service.set_gif("pose", source)
    assert service.get_state("pose") == original
    assert {p.name: p.read_bytes() for p in temp_gif_storage.iterdir() if p.is_file()} == before
    assert temp_state_file.read_bytes() == saved
    service.on_state_changed.assert_not_called()
    assert service.set_gif("pose", source)
    service.on_state_changed.assert_called_once()
    assert target.read_bytes() == source.read_bytes()
    assert StateRepository(temp_state_file).load_all()["pose"] == service.get_state("pose")


def test_backup_copy_failure_never_overwrites_original(tmp_path, monkeypatch):
    repo = GifRepository(tmp_path / "storage")
    source = tmp_path / "new.gif"
    source.write_bytes(b"new")
    target = repo.storage_dir / "pose.gif"
    target.write_bytes(b"old")
    copy = shutil.copy2

    def fail_backup(src, dst, *args, **kwargs):
        if src == target:
            Path(dst).write_bytes(b"partial backup")
            raise OSError("backup disk full")
        return copy(src, dst, *args, **kwargs)

    monkeypatch.setattr(shutil, "copy2", fail_backup)
    with pytest.raises(GifStorageError, match="backup disk full"):
        repo.store_gif(source, "pose")
    assert target.read_bytes() == b"old"
    assert list(repo.storage_dir.iterdir()) == [target]


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("raise_error", [False, True])
def test_uncommitted_replacement_restores_original(tmp_path, existing, raise_error):
    repo = GifRepository(tmp_path / "storage")
    source = tmp_path / "new.gif"
    source.write_bytes(b"new")
    target = repo.storage_dir / "pose.gif"
    if existing:
        target.write_bytes(b"old")

    def replace_without_commit():
        with repo.stage_gif_replacement(source, "pose"):
            assert target.read_bytes() == b"new"
            if raise_error:
                raise ValueError("cancelled")

    if raise_error:
        with pytest.raises(ValueError, match="cancelled"):
            replace_without_commit()
    else:
        replace_without_commit()
    assert list(repo.storage_dir.iterdir()) == ([target] if existing else [])
    if existing:
        assert target.read_bytes() == b"old"


def test_failed_restore_retains_original_backup(tmp_path, monkeypatch):
    repo = GifRepository(tmp_path / "storage")
    source = tmp_path / "new.gif"
    source.write_bytes(b"new")
    target = repo.storage_dir / "pose.gif"
    target.write_bytes(b"old")
    replace = os.replace

    def fail_restore(src, dst, *args, **kwargs):
        if Path(src).suffix == ".replacement-backup":
            raise OSError("restore locked")
        return replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", fail_restore)
    with (
        pytest.raises(GifStorageError, match="backup retained"),
        repo.stage_gif_replacement(source, "pose"),
    ):
        pass
    (backup,) = repo.storage_dir.glob("*.replacement-backup")
    assert backup.read_bytes() == b"old"
    assert target.read_bytes() == b"new"
    assert sorted(repo.storage_dir.iterdir()) == sorted([target, backup])


def test_cleanup_failure_after_commit_keeps_successful_replacement(tmp_path, monkeypatch, caplog):
    repo = GifRepository(tmp_path / "storage")
    source = tmp_path / "new.gif"
    source.write_bytes(b"new")
    target = repo.storage_dir / "pose.gif"
    target.write_bytes(b"old")
    unlink = Path.unlink

    def fail_cleanup(path, *args, **kwargs):
        if path.suffix == ".replacement-backup":
            raise OSError("cleanup locked")
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_cleanup)
    assert repo.store_gif(source, "pose") == "pose.gif"
    assert target.read_bytes() == b"new"
    (backup,) = repo.storage_dir.glob("*.replacement-backup")
    assert backup.read_bytes() == b"old"
    assert str(backup) in caplog.text

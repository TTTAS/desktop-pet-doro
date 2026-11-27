"""Failed pose imports restore files and bindings, including shared movement art."""

import os
import shutil

import pytest

from doro_app.core.exceptions import ConfigSaveError
from doro_app.core.state import StateRepository


@pytest.fixture(params=["empty", "primary", "pool", "shared", "movement"])
def pose_import(request, real_state_service, temp_gif_storage, temp_data_dir, tmp_path):
    service = real_state_service
    service.initialize()
    service.add_state("pose", "Pose")
    key = "pose"
    old = None
    if request.param == "primary":
        old = temp_gif_storage / "pose.gif"
    elif request.param == "pool":
        old = temp_gif_storage / "pose" / "pose_1.gif"
    elif request.param == "shared":
        old = temp_gif_storage / "shared.gif"
    elif request.param == "movement":
        key = "walking"
        old = temp_gif_storage.parent / "ACTION" / "MOVE" / "walking.gif"
    if old is not None:
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_bytes(b"previous animation")
        if request.param != "movement":
            assert service.update_state(key, gif_id=old.relative_to(temp_gif_storage).as_posix())
    incoming = tmp_path / "incoming.webp"
    incoming.write_bytes(b"incoming animation")
    return service, key, old, incoming, temp_data_dir


def files_under(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


@pytest.mark.parametrize("failure", ["settings", "copy"])
def test_failed_import_restores_files_and_binding(
    pose_import, temp_state_file, monkeypatch, failure
):
    service, key, old, incoming, root = pose_import
    before = files_under(root)
    original_state = service.get_state(key)
    replace = os.replace
    copy = shutil.copy2

    def fail_settings(source, destination, *args, **kwargs):
        if destination == temp_state_file:
            raise OSError("simulated settings failure")
        return replace(source, destination, *args, **kwargs)

    def fail_incoming(source, destination, *args, **kwargs):
        if source == incoming:
            destination.write_bytes(b"partial animation")
            raise OSError("simulated import failure")
        return copy(source, destination, *args, **kwargs)

    with monkeypatch.context() as patch:
        if failure == "settings":
            patch.setattr(os, "replace", fail_settings)
            with pytest.raises(ConfigSaveError):
                service.add_gif(key, incoming)
        else:
            patch.setattr(shutil, "copy2", fail_incoming)
            assert service.add_gif(key, incoming) is False

    assert service.get_state(key) == original_state
    assert files_under(root) == before
    assert service.get_gif_path(key) == old
    assert incoming.read_bytes() == b"incoming animation"

    # Retrying imports exactly one new item and retains the prior artwork.
    assert service.add_gif(key, incoming)
    pool = service.list_gif_paths(key)
    assert len(pool) == (2 if old else 1)
    assert sorted(path.read_bytes() for path in pool) == sorted(
        [b"incoming animation"] + ([b"previous animation"] if old else [])
    )
    if key == "pose":
        assert StateRepository(temp_state_file).load_all()[key] == service.get_state(key)


def test_failed_import_of_primary_itself_restores_source(
    real_state_service, temp_gif_storage, temp_state_file, monkeypatch
):
    service = real_state_service
    service.initialize()
    service.add_state("pose", "Pose")
    primary = temp_gif_storage / "pose.gif"
    primary.write_bytes(b"original animation")
    assert service.update_state("pose", gif_id="pose.gif")
    original = service.get_state("pose")
    saved = temp_state_file.read_bytes()

    def fail(*args, **kwargs):
        raise ConfigSaveError(str(temp_state_file), "disk full")

    with monkeypatch.context() as patch:
        patch.setattr(StateRepository, "save_all", fail)
        with pytest.raises(ConfigSaveError):
            service.add_gif("pose", primary)
    assert primary.read_bytes() == b"original animation"
    assert service.list_gif_paths("pose") == []
    assert service.get_state("pose") == original
    assert temp_state_file.read_bytes() == saved

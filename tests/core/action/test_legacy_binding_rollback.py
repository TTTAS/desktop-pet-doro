"""Legacy single-file bindings keep artwork and settings consistent on failure."""

import shutil

import pytest

from doro_app.core.action.repository import ActionRepository
from doro_app.core.action.service import ActionService
from doro_app.core.state import GifRepository


@pytest.fixture
def bindings(real_state_service, temp_gif_storage, tmp_path):
    states = real_state_service
    states.initialize()
    states.add_state("rest", "Rest")
    repo = ActionRepository(tmp_path / "actions.json")
    gifs = GifRepository(temp_gif_storage)
    service = ActionService(repo, states, gifs)
    service.bootstrap()
    source = tmp_path / "new.gif"
    source.write_bytes(b"new animation")
    return service, states, repo, gifs, source


def snapshot(gifs):
    return {p.name: p.read_bytes() for p in gifs.storage_dir.iterdir() if p.is_file()}


@pytest.mark.parametrize("key", ["click", "pet_click"])
@pytest.mark.parametrize("previous", ["empty", "owned", "shared"])
@pytest.mark.parametrize("failure", ["settings", "copy"])
def test_single_binding_failure_restores_files_and_settings(
    bindings, monkeypatch, key, previous, failure
):
    service, states, repo, gifs, source = bindings
    owned = "click_action.gif" if key == "click" else "pet_click_action.gif"
    old_id = None
    if previous != "empty":
        old_id = owned if previous == "owned" else "shared.gif"
        (gifs.storage_dir / old_id).write_bytes(b"old animation")
    assert repo.update_gif_id(key, old_id)
    service.bootstrap()
    before = snapshot(gifs)
    config = repo.file_path.read_bytes()
    original_states = [states.get_state(k) for k in ("click_action", "click_failed")]
    bind = service.bind_click_gif if key == "click" else service.bind_pet_click_gif

    def fail_copy(*args, **kwargs):
        raise OSError("copy interrupted")

    with monkeypatch.context() as patch:
        if failure == "settings":
            patch.setattr(repo, "save", lambda: False)
        else:
            patch.setattr(shutil, "copy2", fail_copy)
        assert bind(source) is False
    assert snapshot(gifs) == before
    assert repo.file_path.read_bytes() == config
    assert repo.get(key).gif_id == old_id
    assert [states.get_state(k) for k in ("click_action", "click_failed")] == original_states
    assert bind(source) is True
    assert repo.get(key).gif_id == owned
    assert service.resolve_action_gif_path(key).read_bytes() == b"new animation"
    if previous == "shared":
        assert (gifs.storage_dir / "shared.gif").read_bytes() == b"old animation"
    reopened = ActionRepository(repo.file_path)
    reopened.load()
    assert reopened.get(key).gif_id == owned


@pytest.mark.parametrize("failed_state", ["click_action", "click_failed"])
def test_display_save_failure_compensates_binding_and_artwork(bindings, monkeypatch, failed_state):
    service, states, repo, gifs, source = bindings
    (gifs.storage_dir / "shared.gif").write_bytes(b"old animation")
    assert repo.update_gif_id("click", "shared.gif")
    service.bootstrap()
    original = [states.get_state(k) for k in ("click_action", "click_failed")]
    config = repo.file_path.read_bytes()
    files = snapshot(gifs)
    update = states.update_state

    def fail_once(key, **changes):
        if key == failed_state and changes.get("gif_id") == "click_action.gif":
            return False
        return update(key, **changes)

    with monkeypatch.context() as patch:
        patch.setattr(states, "update_state", fail_once)
        assert service.bind_click_gif(source) is False
    assert repo.file_path.read_bytes() == config
    assert repo.get("click").gif_id == "shared.gif"
    assert snapshot(gifs) == files
    assert [states.get_state(k) for k in ("click_action", "click_failed")] == original
    assert service.bind_click_gif(source)
    assert states.get_state("click_action").gif_id == "click_action.gif"
    assert states.get_state("click_failed").gif_id == "click_action.gif"


def test_rebinding_keeps_custom_failure_artwork(bindings):
    service, states, _, gifs, source = bindings
    assert service.bind_click_gif(source)
    custom = gifs.storage_dir / "custom.gif"
    custom.write_bytes(b"custom failure")
    assert states.update_state("click_failed", gif_id=custom.name)
    source.write_bytes(b"replacement")
    assert service.bind_click_gif(source)
    assert service.resolve_action_gif_path("click").read_bytes() == b"replacement"
    assert states.get_state("click_failed").gif_id == custom.name
    assert custom.read_bytes() == b"custom failure"


@pytest.mark.parametrize("key", ["click", "pet_click"])
def test_rebinding_owned_source_itself_is_safe(bindings, monkeypatch, key):
    service, _, repo, gifs, source = bindings
    bind = service.bind_click_gif if key == "click" else service.bind_pet_click_gif
    assert bind(source)
    stored = service.resolve_action_gif_path(key)
    before = snapshot(gifs)
    config = repo.file_path.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(repo, "save", lambda: False)
        assert bind(stored) is False
    assert snapshot(gifs) == before
    assert repo.file_path.read_bytes() == config
    assert bind(stored)
    assert snapshot(gifs) == before

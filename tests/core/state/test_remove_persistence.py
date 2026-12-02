"""Failed deletion commits must leave the service usable and retryable."""

from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image

from doro_app.core.exceptions import ConfigSaveError
from doro_app.core.state.models import Transition
from doro_app.utils import atomic_file


@pytest.mark.parametrize("kind", ["state", "move_state", "transition"])
@pytest.mark.parametrize("has_survivor", [False, True], ids=["unlink", "replace"])
def test_failed_removal_preserves_data_and_can_retry(
    real_state_service, tmp_path, monkeypatch, kind, has_survivor
):
    service = real_state_service
    service.add_state("idle", "Idle")
    source = tmp_path / "source.gif"
    Image.new("RGB", (8, 8), "red").save(source)

    def add(key):
        if kind == "state":
            service.add_state(key, key)
            assert service.add_gif(key, source)
        elif kind == "move_state":
            service.add_move_state(key, "idle")
        else:
            assert service.add_transition(Transition(key, "idle", key))
            assert service.add_transition_gif(key, source)

    add("target")
    if has_survivor:
        add("survivor")
    if kind == "state":
        service.request_state("target", force=True)
    service.write_state_list()
    repo = getattr(
        service,
        {"state": "_state_repo", "move_state": "_move_repo", "transition": "_transition_repo"}[
            kind
        ],
    )
    get = getattr(service, f"get_{kind}")
    remove = getattr(service, f"remove_{kind}")
    original = get("target")
    config = repo.config_path.read_bytes()
    summary = service._state_list_writer.output_path.read_bytes()
    assets = {p: p.read_bytes() for p in service._gif_repo.storage_dir.rglob("*.gif")}
    current = service.get_current_state_key()
    modified = service.on_states_modified = Mock()
    changed = service.on_state_changed = Mock()
    real_unlink = Path.unlink

    def deny_unlink(path, *args, **kwargs):
        if path == repo.config_path:
            raise PermissionError("config is locked")
        return real_unlink(path, *args, **kwargs)

    with monkeypatch.context() as blocked:
        if has_survivor:
            blocked.setattr(
                atomic_file.os, "replace", Mock(side_effect=PermissionError("config is locked"))
            )
        else:
            blocked.setattr(Path, "unlink", deny_unlink)
        with pytest.raises(ConfigSaveError, match="config is locked"):
            remove(" TARGET ")

    assert get("target") == original
    assert repo.config_path.read_bytes() == config
    assert service._state_list_writer.output_path.read_bytes() == summary
    assert {p: p.read_bytes() for p in service._gif_repo.storage_dir.rglob("*.gif")} == assets
    assert service.get_current_state_key() == current
    assert not service.pending_gif_deletions
    modified.assert_not_called()
    changed.assert_not_called()
    if kind == "move_state":
        assert service.is_movement_only_state("idle")
    elif kind == "transition":
        assert service.find_transition("idle", "target") == original

    assert remove(" TARGET ") is True
    assert get("target") is None
    assert "target" not in repo.load_all()
    assert (get("survivor") is not None) == has_survivor
    if kind == "state":
        assert service.get_current_state_key() == "idle"
        modified.assert_called_once_with()
    elif kind == "move_state":
        assert service.is_movement_only_state("idle") == has_survivor
    else:
        assert service.find_transition("idle", "target") is None
    if kind != "move_state":
        assert not any("target" in p.name for p in service._gif_repo.storage_dir.rglob("*.gif"))

"""Adding/editing actions commits before changing live collections and indexes."""

from unittest.mock import Mock

import pytest

from doro_app.core.exceptions import ConfigSaveError
from doro_app.core.state.models import Transition
from doro_app.utils import atomic_file


@pytest.mark.parametrize("kind", ["movement", "transition"])
@pytest.mark.parametrize("editing", [False, True], ids=["new", "edit"])
def test_save_failure_preserves_action_and_indexes(real_state_service, monkeypatch, kind, editing):
    service = real_state_service
    for key in ("idle", "old", "new"):
        service.add_state(key, key)
    if kind == "movement":
        repo = service._move_repo
        get = service.get_move_state
        save = lambda endpoint: service.add_move_state(" TARGET ", endpoint, "left", 25, "fast")
    else:
        repo = service._transition_repo
        get = service.get_transition
        save = lambda endpoint: service.add_transition(Transition(" TARGET ", " IDLE ", endpoint))
    if editing:
        save("old")
    service.write_state_list()
    original = get("target")
    config = repo.config_path.read_bytes() if repo.config_path.exists() else None
    summary = service._state_list_writer.output_path.read_bytes()

    with monkeypatch.context() as blocked:
        blocked.setattr(
            atomic_file.os, "replace", Mock(side_effect=PermissionError("config locked"))
        )
        with pytest.raises(ConfigSaveError, match="config locked"):
            save(" NEW ")

    assert get("target") == original
    assert (repo.config_path.read_bytes() if repo.config_path.exists() else None) == config
    assert service._state_list_writer.output_path.read_bytes() == summary
    if kind == "movement":
        assert service.is_movement_only_state("old") == editing
        assert not service.is_movement_only_state("new")
    else:
        assert service.find_transition("idle", "old") == original
        assert service.find_transition("idle", "new") is None

    assert save(" NEW ")
    stored = get("target")
    assert repo.load_all()["target"] == stored
    assert stored.key == "target"
    if kind == "movement":
        assert stored.state_key == "new"
        assert not service.is_movement_only_state("old")
        assert service.is_movement_only_state("new")
    else:
        assert stored.to_state == "new"
        assert service.find_transition("idle", "old") is None
        assert service.find_transition("idle", "new") == stored


def test_changing_pose_keeps_other_movements_reserved(real_state_service):
    service = real_state_service
    service.add_move_state("first", "old")
    service.add_move_state("second", "old")
    service.add_move_state("first", "new")
    assert service.is_movement_only_state("old")
    assert service.is_movement_only_state("new")
    service.remove_move_state("second")
    assert not service.is_movement_only_state("old")

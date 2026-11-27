"""Built-in visual preferences survive startup without replacing built-in identities."""

import json
import os
from pathlib import Path

import pytest

from doro_app.core.movement.repository import MovementRepository
from doro_app.core.state import (
    GifRepository,
    MoveStateRepository,
    StateRepository,
    StateService,
)
from doro_app.core.state.models import VisualConfig


@pytest.fixture
def restart(tmp_path):
    def create(default_gif_path=None, movement_repo=None):
        service = StateService(
            state_repo=StateRepository(tmp_path / "states.json"),
            move_repo=MoveStateRepository(tmp_path / "moves.json"),
            gif_repo=GifRepository(tmp_path / "gifs"),
            state_list_path=tmp_path / "state_list.txt",
            transition_gif_repo=GifRepository(tmp_path / "transitions"),
            movement_repo=movement_repo,
        )
        service.initialize(default_gif_path=default_gif_path)
        return service

    return create


@pytest.mark.parametrize("key", ["idle", "walking", "click_action", "click_failed"])
def test_builtin_visuals_survive_restart_with_runtime_identity(restart, tmp_path, key):
    service = restart()
    if key.startswith("click_"):
        service.ensure_action_state(key, "Click", "old.gif")
    assert service.update_visual_config(key, bubble_visible=False, bubble_alpha=90)
    saved = json.loads((tmp_path / "states.json").read_text())
    assert saved[key] == {
        "_builtin_visual": True,
        "bubble_visible": False,
        "bubble_alpha": 90,
    }

    reloaded = restart()
    if key.startswith("click_"):
        # Other saves can happen before ActionService registers its hidden states.
        assert reloaded.update_visual_config("idle", eye_color="#123456")
        reloaded = restart()
        assert reloaded.get_state(key) is None
        reloaded.ensure_action_state(key, "New action label", "new.gif")
        assert key not in reloaded.visible_state_keys()
        assert reloaded.get_state(key).label == "New action label"
        assert reloaded.get_state(key).gif_id == "new.gif"
    assert reloaded.is_state_protected(key)
    assert reloaded.get_state(key).visual.bubble_visible is False
    assert reloaded.get_state(key).visual.bubble_alpha == 90
    assert reloaded.remove_state(key) is False


def test_custom_state_removal_and_builtin_reset(restart, tmp_path):
    service = restart()
    assert service.update_visual_config("idle", bubble_visible=False)
    service.add_state("rest", "休息")
    service.update_visual_config("rest", bubble_alpha=95)
    reloaded = restart()
    assert reloaded.get_state("rest").label == "休息"
    assert reloaded.get_state("rest").visual.bubble_alpha == 95
    assert reloaded.remove_state("rest")
    assert restart().get_state("idle").visual.bubble_visible is False
    assert reloaded.update_visual_config("idle", bubble_visible=True)
    assert restart().get_state("idle").visual == VisualConfig()
    assert not (tmp_path / "states.json").exists()


def test_failed_builtin_save_keeps_disk_and_live_preference(restart, tmp_path, monkeypatch):
    service = restart()
    assert service.update_visual_config("idle", bubble_visible=False)
    original = (tmp_path / "states.json").read_bytes()

    def fail(*args, **kwargs):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail)
        assert service.update_visual_config("idle", bubble_alpha=80) is False
    assert (tmp_path / "states.json").read_bytes() == original
    assert service.get_state("idle").visual.bubble_alpha == 170
    assert restart().get_state("idle").visual.bubble_alpha == 170
    assert service.update_visual_config("idle", bubble_alpha=80)
    assert restart().get_state("idle").visual.bubble_alpha == 80


def test_legacy_custom_states_load_unchanged(restart, tmp_path):
    (tmp_path / "states.json").write_text(
        json.dumps({"rest": {"label": "Rest", "primary_gif_id": "rest.gif", "bubble_alpha": 70}})
    )
    service = restart()
    assert service.get_state("rest").gif_id == "rest.gif"
    assert service.get_state("rest").visual.bubble_alpha == 70
    assert not service.is_state_protected("rest")
    assert service.get_state("idle").visual == VisualConfig()


def test_idle_preferences_keep_startup_animation(restart, tmp_path):
    assert restart().update_visual_config("idle", bubble_visible=False)
    # File bytes suffice: this service stores animation files without decoding.
    animation = tmp_path / "default.gif"
    animation.write_bytes(b"GIF89a")
    service = restart(default_gif_path=animation)
    assert service.get_gif_path("idle").read_bytes() == animation.read_bytes()
    assert service.get_state("idle").visual.bubble_visible is False


def test_configured_movement_keeps_protection_and_preferences(restart, tmp_path):
    path = tmp_path / "movements.json"
    path.write_text(json.dumps({"movement_states": {"run": {"state_key": "running"}}}))
    movements = MovementRepository(path)
    movements.load()
    service = restart(movement_repo=movements)
    assert service.update_visual_config("running", bubble_visible=False)
    reloaded = restart(movement_repo=movements)
    assert reloaded.get_state("running").visual.bubble_visible is False
    assert reloaded.is_state_protected("running")
    assert reloaded.remove_state("running") is False


def test_failed_reset_preserves_override_and_can_retry(restart, tmp_path, monkeypatch):
    service = restart()
    assert service.update_visual_config("idle", bubble_visible=False)
    unlink = Path.unlink

    def fail_config_removal(path, *args, **kwargs):
        if path == tmp_path / "states.json":
            raise OSError("permission denied")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", fail_config_removal)
        assert service.update_visual_config("idle", bubble_visible=True) is False
    assert service.get_state("idle").visual.bubble_visible is False
    assert restart().get_state("idle").visual.bubble_visible is False
    assert service.update_visual_config("idle", bubble_visible=True)
    assert restart().get_state("idle").visual == VisualConfig()

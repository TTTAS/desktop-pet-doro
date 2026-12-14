"""Exercise protected reaction pools with real files and the normal state API."""

import pytest
from PIL import Image

from doro_app.core.state import GifRepository, MoveStateRepository, StateRepository, StateService
from doro_app.core.state.repository import REACTION_SLOTS
from doro_app.utils.paths import STATE_DIR


@pytest.fixture
def states(real_state_service):
    real_state_service.initialize(STATE_DIR / "idle.gif")
    return real_state_service


@pytest.mark.parametrize("slot", REACTION_SLOTS)
def test_empty_slot_plays_idle_without_exposing_pose_or_owning_idle(states, slot):
    assert states.reaction_key(slot) == slot
    assert states.is_state_protected(slot)
    assert not states.remove_state(slot)
    assert slot not in states.visible_state_keys()
    assert f"({slot})" not in states.write_state_list()
    played = []
    states.on_state_changed = lambda event: played.append(
        states.get_gif_path(states.get_current_state_key())
    )
    assert states.set_state(slot)
    idle = states.get_gif_path("idle")
    assert idle.is_file()
    assert played == [idle]
    assert not states.list_gif_paths(slot)
    assert not states.remove_gif(slot, idle.name)
    assert idle.is_file()


def test_petting_fallback_tracks_edits_without_copying_borrowed_assets(states, monkeypatch):
    states.ensure_action_state("click_action", "Click")
    source = STATE_DIR / "idle.gif"
    for key in ("click_action", "petted", "petted_happy"):
        assert states.add_gif(key, source)
        owned = states.list_gif_paths(key)
        assert len(owned) == 1
        assert states.get_gif_path("petted_happy") == owned[0]
    assert states.add_gif("petted_happy", source)
    pool = states.list_gif_paths("petted_happy")
    assert len(pool) == 2
    monkeypatch.setattr("doro_app.core.state.repository.random.choice", lambda files: files[-1])
    assert states.get_gif_path("petted_happy") == pool[-1]
    for key, fallback in (
        ("petted_happy", "petted"),
        ("petted", "click_action"),
        ("click_action", "idle"),
    ):
        for path in states.list_gif_paths(key):
            assert states.remove_gif(key, path.name)
        assert states.get_gif_path("petted_happy") == states.get_gif_path(fallback)


def test_upgrade_preserves_custom_pose_with_same_name(tmp_path):
    def load():
        service = StateService(
            StateRepository(tmp_path / "states.json"),
            MoveStateRepository(tmp_path / "moves.json"),
            GifRepository(tmp_path / "art"),
            tmp_path / "list.txt",
            transition_gif_repo=GifRepository(tmp_path / "transitions"),
        )
        service.initialize()
        return service

    from doro_app.core.state import State

    old = State(key="sleep", label="午睡")
    StateRepository(tmp_path / "states.json").save_all({"sleep": old}, set())
    service = load()
    key = service.reaction_key("sleep")
    assert key != "sleep"
    assert service.add_gif(key, STATE_DIR / "idle.gif")
    assert service.save_states()
    reopened = load()
    assert reopened.get_state("sleep") == old
    assert "sleep" in reopened.visible_state_keys()
    assert reopened.get_gif_path("sleep") is None
    assert reopened.is_state_protected(key)
    assert reopened.get_gif_path(reopened.reaction_key("sleep")).is_file()


def test_apng_plays_both_frames_in_qt(states, tmp_path, qapp):
    from doro_app.ui.components.gif_player import GifPlayer

    source = tmp_path / "wave.apng"
    Image.new("RGBA", (12, 12), "red").save(
        source,
        format="PNG",
        save_all=True,
        duration=[80, 160],
        loop=0,
        append_images=[Image.new("RGBA", (12, 12), "blue")],
    )
    original = source.read_bytes()
    assert states.add_gif("look_left", source)
    assert source.read_bytes() == original
    with GifPlayer() as player:
        movie = player.load(states.get_gif_path("look_left"))
        assert movie.frameCount() == 2
        assert movie.currentImage().pixelColor(0, 0).name() == "#ff0000"
        assert movie.jumpToFrame(1)
        assert movie.currentImage().pixelColor(0, 0).name() == "#0000ff"
    source.write_bytes(b"broken")
    assert not states.add_gif("look_left", source)
    assert len(states.list_gif_paths("look_left")) == 1

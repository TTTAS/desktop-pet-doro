"""Overlapping transitions keep deterministic priority through edits and reloads."""

from unittest.mock import Mock

import pytest

from doro_app.core.exceptions import ConfigSaveError
from doro_app.core.state.models import Transition
from doro_app.core.state.transition_coordinator import TransitionCoordinator
from doro_app.utils import atomic_file


@pytest.mark.parametrize(
    "pair",
    [("idle", "happy"), ("idle", "*"), ("*", "happy"), ("*", "*")],
    ids=["exact", "from-any", "any-to", "universal"],
)
@pytest.mark.parametrize("operation", ["remove", "move", "edit"])
@pytest.mark.parametrize("key", ["first", "second"])
def test_duplicate_pair_survives_mutation_and_reload(real_state_service, pair, operation, key):
    service = real_state_service
    if pair != ("*", "*"):
        service.add_transition(Transition("fallback", "*", "*"))
    first = Transition("first", *pair, "first.gif")
    second = Transition("second", *pair, "second.gif")
    service.add_transition(first)
    service.add_transition(second)
    assert service.find_transition(" IDLE ", " HAPPY ") == second
    selected = service.get_transition(key)
    normalized_key_input = f" {key.upper()} "

    if operation == "remove":
        assert service.remove_transition(normalized_key_input)
    elif operation == "move":
        service.add_transition(
            selected.with_changes(key=normalized_key_input, from_state="rest", to_state="sleep")
        )
        assert service.find_transition("rest", "sleep").key == key
    else:
        service.add_transition(
            selected.with_changes(key=normalized_key_input, transition_gif_id="edited.gif")
        )

    expected = "first" if key == "second" and operation != "edit" else "second"
    result = service.find_transition("idle", "happy")
    assert result is not None
    assert result.key == expected
    if operation == "edit" and key == "second":
        assert result.transition_gif_id == "edited.gif"

    # Reconstruct the same lookup from the actual saved file, as on restart.
    loaded = TransitionCoordinator(service._transition_repo)
    loaded.load_from_repo()
    assert loaded.find("idle", "happy") == result
    assert loaded.find("rest", "sleep") == service.find_transition("rest", "sleep")
    assert loaded.get_all_items() == service._transition_coordinator.get_all_items()


@pytest.mark.parametrize("operation", ["remove", "move"])
def test_failed_duplicate_mutation_preserves_winner_then_retries(
    real_state_service, monkeypatch, operation
):
    service = real_state_service
    first = Transition("first", "idle", "happy")
    second = Transition("second", "idle", "happy")
    service.add_transition(first)
    service.add_transition(second)
    before = service._transition_repo.config_path.read_bytes()

    def change():
        if operation == "remove":
            return service.remove_transition("second")
        return service.add_transition(second.with_changes(to_state="rest"))

    with monkeypatch.context() as blocked:
        blocked.setattr(atomic_file.os, "replace", Mock(side_effect=PermissionError("locked")))
        with pytest.raises(ConfigSaveError):
            change()
    assert service.find_transition("idle", "happy") == second
    assert service._transition_repo.config_path.read_bytes() == before
    assert change()
    assert service.find_transition("idle", "happy") == first


def test_removed_pair_falls_back_and_readded_key_has_new_priority(real_state_service):
    service = real_state_service
    fallback = Transition("fallback", "*", "*")
    first = Transition("first", "idle", "happy")
    second = Transition("second", "idle", "happy")
    for transition in (fallback, first, second):
        service.add_transition(transition)
    assert not service.remove_transition("missing")
    assert service.find_transition("idle", "happy") == second
    service.remove_transition("first")
    service.add_transition(first)
    assert service.find_transition("idle", "happy") == first
    service.remove_transition("first")
    assert service.find_transition("idle", "happy") == second
    service.remove_transition("second")
    assert service.find_transition("idle", "happy") == fallback
    service.remove_transition("fallback")
    assert service.find_transition("idle", "happy") is None

"""Recovery across fresh services, including interruptions between journal/config writes."""

from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image

from doro_app.core.exceptions import ConfigLoadError, ConfigSaveError, GifStorageError
from doro_app.core.state import StateService
from doro_app.core.state.models import Transition
from doro_app.utils import atomic_file


@pytest.fixture(params=["state", "transition"])
def recovery_case(request, real_state_service, tmp_path, monkeypatch):
    service = real_state_service
    kind = request.param
    source = tmp_path / "old.gif"
    Image.new("RGB", (8, 8), "red").save(source)
    if kind == "state":
        service.add_state("target", "Old")
        service.add_gif("target", source)
        stored = service.get_gif_path("target")
    else:
        service.add_transition(Transition("target", "idle", "rest"))
        service.add_transition_gif("target", source)
        stored = service.get_transition_gif_path("target")
    locked = set()
    original_unlink = Path.unlink

    def unlink(path, *args, **kwargs):
        if path in locked:
            raise PermissionError("asset locked")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)

    def restart():
        fresh = StateService(
            service._state_repo,
            service._move_repo,
            service._gif_repo,
            service._state_list_writer.output_path,
            service._transition_repo,
            transition_gif_repo=service._transition_gif_repo,
        )
        fresh.initialize()
        return fresh

    return kind, service, stored, source, locked, restart


def create(service, kind):
    if kind == "state":
        return service.add_state("target", "New")
    return service.add_transition(Transition("target", "rest", "idle"))


def pending(service, kind):
    return (
        service.pending_gif_deletions
        if kind == "state"
        else service.pending_transition_gif_deletions
    )


def test_restart_keeps_locked_cleanup_and_guards_recreation(recovery_case, tmp_path):
    kind, service, stored, _source, locked, restart = recovery_case
    locked.add(stored)
    assert getattr(service, f"remove_{kind}")("target")
    fresh = restart()
    assert "target" in pending(fresh, kind)
    with pytest.raises(GifStorageError):
        create(fresh, kind)
    assert getattr(fresh, f"get_{kind}")("target") is None
    locked.clear()
    assert create(fresh, kind)
    replacement = tmp_path / "new.gif"
    Image.new("RGB", (8, 8), "blue").save(replacement)
    upload = fresh.add_gif if kind == "state" else fresh.add_transition_gif
    assert upload("target", replacement)
    reloaded = restart()
    path = (
        reloaded.get_gif_path("target")
        if kind == "state"
        else reloaded.get_transition_gif_path("target")
    )
    assert path.read_bytes() == replacement.read_bytes()
    assert not pending(reloaded, kind)


def test_interruption_after_intent_preserves_still_saved_item(recovery_case):
    kind, service, stored, _source, _locked, restart = recovery_case
    service._cleanup_journal.add(kind, "target")
    fresh = restart()
    assert getattr(fresh, f"get_{kind}")("target") is not None
    assert stored.exists()
    assert not pending(fresh, kind)


def test_interruption_after_config_delete_replays_cleanup(recovery_case, monkeypatch):
    kind, service, stored, _source, _locked, restart = recovery_case
    method = "_delete_state_gifs" if kind == "state" else "_delete_transition_gifs"
    monkeypatch.setattr(service, method, Mock(side_effect=SystemExit("interrupted")))
    with pytest.raises(SystemExit):
        getattr(service, f"remove_{kind}")("target")
    fresh = restart()
    assert getattr(fresh, f"get_{kind}")("target") is None
    assert not stored.exists()
    assert not pending(fresh, kind)


def test_journal_write_failure_keeps_settings_and_artwork(recovery_case, monkeypatch):
    kind, service, stored, _source, _locked, _restart = recovery_case
    original = atomic_file.os.replace

    def deny(src, dst):
        if Path(dst) == service._cleanup_journal.config_path:
            raise PermissionError("journal locked")
        return original(src, dst)

    monkeypatch.setattr(atomic_file.os, "replace", deny)
    with pytest.raises(ConfigSaveError, match="journal locked"):
        getattr(service, f"remove_{kind}")("target")
    assert getattr(service, f"get_{kind}")("target") is not None
    assert stored.exists()
    assert not pending(service, kind)


def test_completed_cleanup_cannot_reuse_key_until_journal_cleared(recovery_case, monkeypatch):
    kind, service, stored, _source, _locked, restart = recovery_case
    with monkeypatch.context() as blocked:
        blocked.setattr(
            service._cleanup_journal,
            "discard",
            Mock(side_effect=ConfigSaveError("journal", "locked")),
        )
        assert getattr(service, f"remove_{kind}")("target")
        assert not stored.exists()
        assert "target" in pending(service, kind)
        with pytest.raises(GifStorageError):
            create(service, kind)
    assert create(service, kind)
    fresh = restart()
    assert getattr(fresh, f"get_{kind}")("target") is not None
    assert not pending(fresh, kind)


def test_failed_config_save_and_failed_journal_clear_do_not_delete_live_art(
    recovery_case, monkeypatch
):
    kind, service, stored, _source, _locked, restart = recovery_case
    repo = service._state_repo if kind == "state" else service._transition_repo
    with monkeypatch.context() as blocked:
        blocked.setattr(repo, "save_all", Mock(side_effect=ConfigSaveError("settings", "locked")))
        blocked.setattr(
            service._cleanup_journal,
            "discard",
            Mock(side_effect=ConfigSaveError("journal", "locked")),
        )
        with pytest.raises(ConfigSaveError, match="settings"):
            getattr(service, f"remove_{kind}")("target")
    fresh = restart()
    assert getattr(fresh, f"get_{kind}")("target") is not None
    assert stored.exists()
    assert not pending(fresh, kind)


@pytest.mark.parametrize(
    "data", ["{broken", '{"version": 9}', '{"version": 1, "state": "target", "transition": []}']
)
def test_corrupt_journal_stops_recovery_without_deleting_art(recovery_case, data):
    _kind, service, stored, _source, _locked, restart = recovery_case
    path = service._cleanup_journal.config_path
    path.write_text(data)
    with pytest.raises(ConfigLoadError):
        restart()
    assert stored.exists()
    assert path.read_text() == data


def test_recovery_leaves_unsaved_transition_gallery_alone(recovery_case):
    _kind, service, _stored, source, _locked, restart = recovery_case
    assert service.add_transition_gif("draft", source)
    draft = service.list_transition_gif_paths("draft")[0]
    fresh = restart()
    assert fresh.get_transition("draft") is None
    assert draft.exists()
    assert fresh.list_transition_gif_paths("draft") == [draft]


def test_recovery_keeps_same_key_namespaces_separate(recovery_case):
    kind, service, stored, source, locked, restart = recovery_case
    other = "transition" if kind == "state" else "state"
    assert create(service, other)
    upload = service.add_transition_gif if other == "transition" else service.add_gif
    assert upload("target", source)
    locked.add(stored)
    assert getattr(service, f"remove_{kind}")("target")
    fresh = restart()
    assert "target" in pending(fresh, kind)
    assert not pending(fresh, other)
    assert getattr(fresh, f"get_{other}")("target") is not None
    other_path = (
        fresh.get_gif_path("target")
        if other == "state"
        else fresh.get_transition_gif_path("target")
    )
    assert other_path.exists()
    locked.clear()
    fresh.retry_pending_gif_deletions()
    assert other_path.exists()
    assert not stored.exists()

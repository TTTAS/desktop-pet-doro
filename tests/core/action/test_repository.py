"""Tests for ActionRepository — actions.json persistence + click builtin."""

from __future__ import annotations

import json
import os
import tempfile

import pytest

from doro_app.core.action.repository import (
    CLICK_ACTION_KEY,
    PET_CLICK_ACTION_KEY,
    ActionEntry,
    ActionRepository,
)


@pytest.fixture
def actions_path(tmp_path):
    return tmp_path / "actions.json"


def test_load_creates_click_builtin_when_file_missing(actions_path):
    repo = ActionRepository(actions_path)
    repo.load()

    click = repo.get(CLICK_ACTION_KEY)
    assert click is not None
    assert click.key == CLICK_ACTION_KEY
    assert click.is_builtin is True
    assert click.gif_id is None
    assert click.display_name == "Click"


def test_load_preserves_user_gif_id_from_existing_file(actions_path):
    actions_path.write_text(
        json.dumps(
            {
                "actions": [
                    {
                        "key": CLICK_ACTION_KEY,
                        "display_name": "Click",
                        "gif_id": "click/my_winding.gif",
                        "is_builtin": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    repo = ActionRepository(actions_path)
    repo.load()

    click = repo.get(CLICK_ACTION_KEY)
    assert click is not None
    assert click.gif_id == "click/my_winding.gif"
    assert click.is_builtin is True


def test_load_reaffirms_builtin_flag_even_if_stored_as_false(actions_path):
    actions_path.write_text(
        json.dumps(
            {
                "actions": [
                    {
                        "key": CLICK_ACTION_KEY,
                        "display_name": "Click",
                        "gif_id": None,
                        "is_builtin": False,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    repo = ActionRepository(actions_path)
    repo.load()

    # The builtin flag MUST be authoritative — we never want a user to
    # accidentally turn click into a non-builtin and then remove it.
    assert repo.get(CLICK_ACTION_KEY).is_builtin is True


def test_load_tolerates_corrupted_json(actions_path):
    actions_path.write_text("{not valid json", encoding="utf-8")

    repo = ActionRepository(actions_path)
    repo.load()
    # Corrupted file: warning logged, click builtin still gets created.
    assert repo.get(CLICK_ACTION_KEY) is not None


def test_update_gif_id_persists_and_returns_true(actions_path):
    repo = ActionRepository(actions_path)
    repo.load()

    assert repo.update_gif_id(CLICK_ACTION_KEY, "user/upload.gif") is True

    # Reload from disk to confirm persistence.
    fresh = ActionRepository(actions_path)
    fresh.load()
    assert fresh.get(CLICK_ACTION_KEY).gif_id == "user/upload.gif"


def test_update_gif_id_to_none_clears_binding(actions_path):
    repo = ActionRepository(actions_path)
    repo.load()
    repo.update_gif_id(CLICK_ACTION_KEY, "something.gif")
    repo.update_gif_id(CLICK_ACTION_KEY, None)

    fresh = ActionRepository(actions_path)
    fresh.load()
    assert fresh.get(CLICK_ACTION_KEY).gif_id is None


def test_update_gif_id_returns_false_for_unknown_key(actions_path):
    repo = ActionRepository(actions_path)
    repo.load()
    assert repo.update_gif_id("nonexistent_action", "x.gif") is False


def test_actionentry_round_trip_through_dict():
    entry = ActionEntry(key="click", display_name="Click", gif_id="x.gif", is_builtin=True)
    restored = ActionEntry.from_dict(entry.to_dict())
    assert restored == entry


def test_actionentry_from_dict_fills_defaults():
    # Older actions.json may only carry `key` — display_name and flags
    # should be reconstructed without crashing.
    entry = ActionEntry.from_dict({"key": "click"})
    assert entry.key == "click"
    assert entry.display_name == "Click"
    assert entry.gif_id is None
    assert entry.is_builtin is False


@pytest.mark.parametrize("key", [CLICK_ACTION_KEY, PET_CLICK_ACTION_KEY])
@pytest.mark.parametrize("new_id", [None, "新動作/動畫.webp"])
def test_failed_binding_update_restores_live_entry(actions_path, monkeypatch, key, new_id):
    repo = ActionRepository(actions_path)
    repo.load()
    assert repo.update_gif_id(key, "previous.gif")
    previous = repo.get(key)
    original = actions_path.read_bytes()

    with monkeypatch.context() as patch:
        patch.setattr(repo, "save", lambda: False)
        assert repo.update_gif_id(key, new_id) is False

    assert repo.get(key) == previous
    assert actions_path.read_bytes() == original
    # Saving an unrelated entry later must not accidentally commit the failed edit.
    other = PET_CLICK_ACTION_KEY if key == CLICK_ACTION_KEY else CLICK_ACTION_KEY
    assert repo.update_gif_id(other, "other.gif")
    fresh = ActionRepository(actions_path)
    fresh.load()
    assert fresh.get(key) == previous
    assert repo.update_gif_id(key, new_id)
    fresh.load()
    assert fresh.get(key).gif_id == new_id


@pytest.mark.parametrize("failure", ["create", "write", "fsync", "replace"])
@pytest.mark.parametrize("existing", [False, True])
def test_storage_failure_preserves_actions_and_allows_retry(
    tmp_path, monkeypatch, failure, existing
):
    path = tmp_path / "nested" / "actions.json"
    repo = ActionRepository(path)
    repo.load()
    original = None
    if existing:
        assert repo.update_gif_id(PET_CLICK_ACTION_KEY, "old.gif")
        original = path.read_bytes()
    previous = repo.all_entries()

    def fail(*args, **kwargs):
        raise OSError("simulated storage failure")

    with monkeypatch.context() as patch:
        if failure == "create":
            patch.setattr(tempfile, "NamedTemporaryFile", fail)
        elif failure == "write":
            create_temp = tempfile.NamedTemporaryFile

            def partial_write_file(*args, **kwargs):
                handle = create_temp(*args, **kwargs)
                write = handle.write

                def partial_write(content):
                    write(content[:10])
                    handle.flush()
                    fail()

                patch.setattr(handle, "write", partial_write)
                return handle

            patch.setattr(tempfile, "NamedTemporaryFile", partial_write_file)
        else:
            patch.setattr(os, failure, fail)
        assert repo.update_gif_id(PET_CLICK_ACTION_KEY, "新動作/動畫.webp") is False

    assert repo.all_entries() == previous
    if existing:
        assert path.read_bytes() == original
        fresh = ActionRepository(path)
        fresh.load()
        assert fresh.all_entries() == previous
        assert list(path.parent.iterdir()) == [path]
    else:
        assert not path.exists()
        assert list(path.parent.iterdir()) == []

    assert repo.update_gif_id(PET_CLICK_ACTION_KEY, "新動作/動畫.webp")
    fresh = ActionRepository(path)
    fresh.load()
    assert fresh.get(PET_CLICK_ACTION_KEY).gif_id == "新動作/動畫.webp"
    assert fresh.get(CLICK_ACTION_KEY) == repo.get(CLICK_ACTION_KEY)
    assert "新動作" in path.read_text(encoding="utf-8")
    assert list(path.parent.iterdir()) == [path]

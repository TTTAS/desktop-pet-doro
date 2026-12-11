"""A failed settings save must leave the last usable configuration intact."""

import os
import tempfile

import pytest

from doro_app.core.exceptions import ConfigSaveError
from doro_app.core.state import (
    MoveState,
    MoveStateRepository,
    State,
    StateRepository,
    Transition,
    TransitionRepository,
)


@pytest.fixture(params=["state", "move", "transition"])
def configuration(request, tmp_path):
    path = tmp_path / "nested" / "settings.json"
    if request.param == "state":
        repo = StateRepository(path)
        old = {"rest": State("rest", "休息")}
        new = {"play": State("play", "玩耍", gif_id="play/動畫.webp")}

        def save(data):
            repo.save_all(data, protected_keys=set())

    elif request.param == "move":
        repo = MoveStateRepository(path)
        old = {"left": MoveState("left", "休息", direction="left")}
        new = {"right": MoveState("right", "玩耍", direction="right")}
        save = repo.save_all
    else:
        repo = TransitionRepository(path)
        old = {"sleep": Transition("sleep", "idle", "休息")}
        new = {"wake": Transition("wake", "休息", "玩耍")}
        save = repo.save_all
    return path, repo, save, old, new


def test_save_replaces_complete_configuration(configuration):
    path, repo, save, old, new = configuration
    save(old)
    assert repo.load_all() == old
    save(new)
    assert repo.load_all() == new
    assert "玩耍" in path.read_text(encoding="utf-8")
    assert list(path.parent.iterdir()) == [path]
    save({})
    assert repo.load_all() == {}
    assert not path.exists()


@pytest.mark.parametrize("failure", ["write", "fsync", "replace"])
@pytest.mark.parametrize("existing", [False, True])
def test_failed_save_preserves_configuration(configuration, monkeypatch, failure, existing):
    path, repo, save, old, new = configuration
    original = None
    if existing:
        save(old)
        original = path.read_bytes()

    def fail(*args, **kwargs):
        raise OSError("simulated storage failure")

    with monkeypatch.context() as patch:
        if failure == "write":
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

        with pytest.raises(ConfigSaveError, match="simulated storage failure"):
            save(new)

    if existing:
        assert path.read_bytes() == original
        assert repo.load_all() == old
        assert list(path.parent.iterdir()) == [path]
    else:
        assert not path.exists()
        assert list(path.parent.iterdir()) == []

    # A transient failure must not prevent a subsequent successful save.
    save(new)
    assert repo.load_all() == new

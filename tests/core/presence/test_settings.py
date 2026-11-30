"""Settings failures preserve the last saved pairing and restore the receiver."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from doro_app.core.presence.controller import PresenceController
from doro_app.utils import atomic_file


@pytest.fixture
def receiver(qapp, tmp_path, monkeypatch):
    instances, failed_ports = [], set()

    class Bridge:
        def __init__(self, _extension, token, _on_page, *, port=19846):
            self.port, self.token = port, token
            self.running = False
            self.current_page = None
            instances.append(self)

        def start(self):
            if self.port in failed_ports:
                raise OSError("port unavailable")
            self.running = True

        def shutdown(self):
            self.running = False

    monkeypatch.setattr("doro_app.core.presence.controller.PresenceBridge", Bridge)
    path = tmp_path / "presence.json"
    original = {"enabled": True, "react": True, "port": 19846, "token": "a" * 40}
    path.write_text(json.dumps(original), encoding="utf-8")
    controller = PresenceController(Mock(), path, lambda: False)
    controller._timer.stop()
    yield SimpleNamespace(
        controller=controller,
        path=path,
        original=original,
        instances=instances,
        failed_ports=failed_ports,
    )
    controller.shutdown()


@pytest.mark.parametrize("failure", ["write", "fsync", "replace"])
@pytest.mark.parametrize("enabled", [False, True])
def test_storage_failure_restores_old_pairing_and_allows_retry(
    receiver, monkeypatch, failure, enabled
):
    c, path = receiver.controller, receiver.path
    original_bytes = path.read_bytes()
    candidate = {"enabled": enabled, "react": False, "port": 19847, "token": "b" * 40}

    def fail(*_args, **_kwargs):
        raise OSError("storage unavailable")

    with monkeypatch.context() as patch:
        if failure == "write":
            create = atomic_file.tempfile.NamedTemporaryFile

            def partial_file(*args, **kwargs):
                file = create(*args, **kwargs)
                write = file.write

                def partial_write(content):
                    write(content[:12])
                    file.flush()
                    fail()

                patch.setattr(file, "write", partial_write)
                return file

            patch.setattr(atomic_file.tempfile, "NamedTemporaryFile", partial_file)
        else:
            patch.setattr(atomic_file.os, failure, fail)
        with pytest.raises(OSError, match="storage unavailable"):
            c.apply_settings(candidate)

    assert path.read_bytes() == original_bytes
    assert c.settings == receiver.original
    assert c._bridge.port == receiver.original["port"]
    assert c._bridge.token == receiver.original["token"]
    assert [b for b in receiver.instances if b.running] == [c._bridge]
    assert list(path.parent.iterdir()) == [path]
    c.apply_settings(candidate)
    assert c.settings == json.loads(path.read_text()) == candidate
    assert (c._bridge is not None) == enabled


def test_fixed_temporary_name_is_not_overwritten(receiver):
    legacy_temp = receiver.path.with_suffix(".tmp")
    legacy_temp.write_text("unrelated pending data")
    receiver.controller.apply_settings({"react": False})
    assert legacy_temp.read_text() == "unrelated pending data"
    assert not list(receiver.path.parent.glob(".presence.json.*.tmp"))


def test_new_receiver_failure_preserves_saved_settings_and_restores_old(receiver):
    original_bytes = receiver.path.read_bytes()
    receiver.failed_ports.add(19847)
    with pytest.raises(OSError, match="port unavailable"):
        receiver.controller.apply_settings({"port": 19847})
    assert receiver.path.read_bytes() == original_bytes
    assert receiver.controller.settings == receiver.original
    assert [b for b in receiver.instances if b.running] == [receiver.controller._bridge]
    assert receiver.controller._bridge.port == 19846


def test_failed_receiver_restore_reports_offline_without_hiding_save_error(
    receiver, monkeypatch, qapp
):
    original_bytes = receiver.path.read_bytes()

    def fail(*_args, **_kwargs):
        receiver.failed_ports.add(19846)
        raise OSError("storage unavailable")

    monkeypatch.setattr(atomic_file.os, "replace", fail)
    with pytest.raises(OSError, match="storage unavailable"):
        receiver.controller.apply_settings({"port": 19847})
    # The previous receiver's shutdown can have queued a disconnect event.
    receiver.controller.page_received.emit(None)
    qapp.processEvents()
    assert receiver.path.read_bytes() == original_bytes
    assert receiver.controller.settings == receiver.original
    assert receiver.controller._bridge is None
    assert not any(b.running for b in receiver.instances)
    assert "連線無法恢復" in receiver.controller.status


def test_first_save_failure_leaves_no_file_or_receiver(qapp, tmp_path, monkeypatch):
    path = tmp_path / "new" / "presence.json"
    controller = PresenceController(Mock(), path, lambda: False)
    original = dict(controller.settings)

    def fail(*_args, **_kwargs):
        raise OSError("storage unavailable")

    monkeypatch.setattr(atomic_file.os, "replace", fail)
    try:
        with pytest.raises(OSError, match="storage unavailable"):
            controller.apply_settings({"react": True})
        assert controller.settings == original
        assert controller._bridge is None
        assert not path.exists()
        assert list(path.parent.iterdir()) == []
    finally:
        controller.shutdown()

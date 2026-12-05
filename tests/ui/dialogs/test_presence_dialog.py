"""A save error should leave the editable settings available for retry."""

from unittest.mock import Mock

from PySide6 import QtWidgets

from doro_app.ui.dialogs.presence_dialog import PresenceDialog


def test_failed_save_shows_storage_guidance_and_preserves_edits(qtbot, monkeypatch):
    controller = Mock()
    controller.settings = {"enabled": True, "react": True, "port": 19846, "token": "a" * 40}
    controller.status = "等待擴充連線"

    def fail(_settings):
        controller.status = "設定未套用，原設定已保留，但分頁連線無法恢復。"
        raise OSError("disk full")

    controller.apply_settings.side_effect = fail
    warning = Mock()
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", warning)
    dialog = PresenceDialog(controller)
    qtbot.addWidget(dialog)
    accepted = Mock()
    dialog.accepted.connect(accepted)
    dialog.port.setValue(19847)
    dialog.token.setText("b" * 40)
    dialog.save()
    accepted.assert_not_called()
    assert "設定檔" in warning.call_args.args[2]
    assert "disk full" in warning.call_args.args[2]
    assert dialog.status.text() == controller.status
    assert dialog.port.value() == 19847
    assert dialog.token.text() == "b" * 40

    controller.apply_settings.side_effect = None
    dialog.save()
    accepted.assert_called_once()
    assert controller.apply_settings.call_args.args[0]["port"] == 19847

"""Memory dialog edits facts and the on/off switch; 全部忘記 wipes files."""

from PySide6 import QtWidgets

from doro_app.core.memory import MemoryStore
from doro_app.ui.dialogs.memory_dialog import MemoryDialog
from doro_app.utils.config_manager import ConfigManager


def test_edit_save_and_forget_all(qtbot, tmp_path, monkeypatch):
    config = ConfigManager(tmp_path / "settings.ini")
    memory = MemoryStore(tmp_path / "memory", enabled=lambda: config.chat.memory_enabled)
    memory.remember(["使用者叫小安"])
    memory.log_exchange("嗨", "嗨嗨")
    dialog = MemoryDialog(memory, config)
    qtbot.addWidget(dialog)
    assert dialog.facts.toPlainText() == "使用者叫小安"
    dialog.facts.setPlainText("使用者叫小安\n使用者喜歡貓")
    dialog.enabled.setChecked(False)
    dialog.accept()
    assert memory.facts() == ["使用者叫小安", "使用者喜歡貓"]
    assert config.chat.memory_enabled is False
    assert ConfigManager(tmp_path / "settings.ini").chat.memory_enabled is False

    monkeypatch.setattr(
        QtWidgets.QMessageBox,
        "question",
        staticmethod(lambda *a, **k: QtWidgets.QMessageBox.StandardButton.Yes),
    )
    dialog2 = MemoryDialog(memory, config)
    qtbot.addWidget(dialog2)
    dialog2._forget_all()
    assert memory.facts() == []
    assert list((tmp_path / "memory" / "log").iterdir()) == []
    assert dialog2.facts.toPlainText() == ""

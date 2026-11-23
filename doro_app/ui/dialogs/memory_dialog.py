"""「記憶…」 dialog: see, edit or wipe what Doro remembers about you."""

from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets


class MemoryDialog(QtWidgets.QDialog):
    """Edits ``MemoryStore`` facts and the ``chat.memory_enabled`` switch.

    Nothing is written until 儲存; 全部忘記 asks first and also deletes the daily
    logs.
    """

    def __init__(self, memory, config_manager, parent: QtWidgets.QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Doro 的記憶")
        self.setMinimumSize(420, 380)
        self._memory = memory
        self._config = config_manager

        root = QtWidgets.QVBoxLayout(self)
        self.enabled = QtWidgets.QCheckBox("讓 Doro 記得我（關掉後不讀也不寫記憶）")
        self.enabled.setChecked(bool(config_manager.chat.memory_enabled))
        root.addWidget(self.enabled)

        hint = QtWidgets.QLabel(
            "一行一件事。Doro 聊天時會自己記下值得記得的事，你也可以在這裡改或刪。\n"
            "記憶只存在這台電腦："
            f"{memory.root}"
        )
        hint.setWordWrap(True)
        hint.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(hint)

        self.facts = QtWidgets.QPlainTextEdit()
        self.facts.setPlaceholderText("（還沒有記得的事）")
        self.facts.setPlainText("\n".join(memory.facts()))
        root.addWidget(self.facts, 1)

        buttons = QtWidgets.QHBoxLayout()
        self.forget_all = QtWidgets.QPushButton("全部忘記…")
        self.forget_all.clicked.connect(self._forget_all)
        self.open_folder = QtWidgets.QPushButton("開啟資料夾")
        self.open_folder.clicked.connect(self._open_folder)
        buttons.addWidget(self.forget_all)
        buttons.addWidget(self.open_folder)
        buttons.addStretch(1)
        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Save
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        box.button(QtWidgets.QDialogButtonBox.StandardButton.Save).setText("儲存")
        box.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("取消")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        buttons.addWidget(box)
        root.addLayout(buttons)

    def accept(self) -> None:
        try:
            self._memory.set_facts(self.facts.toPlainText().splitlines())
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, "儲存失敗", f"記憶沒有存成功：{exc}")
            return
        self._config.update_chat(memory_enabled=self.enabled.isChecked())
        self._config.save()
        super().accept()

    def _confirm_forget(self) -> bool:
        reply = QtWidgets.QMessageBox.question(
            self,
            "全部忘記",
            "要讓 Doro 忘掉所有記得的事和聊天紀錄嗎？這無法復原。",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
            QtWidgets.QMessageBox.StandardButton.No,
        )
        return reply == QtWidgets.QMessageBox.StandardButton.Yes

    def _forget_all(self) -> None:
        if not self._confirm_forget():
            return
        try:
            self._memory.clear_all()
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, "刪除失敗", f"有些記憶檔沒有刪掉：{exc}")
        self.facts.clear()

    def _open_folder(self) -> None:
        self._memory.root.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self._memory.root)))

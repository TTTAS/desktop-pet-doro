"""Add State Dialog - create new states."""

from __future__ import annotations

from pathlib import Path

from PySide6 import QtWidgets

from ....core.exceptions import DoroError
from ....core.state import StateService
from ...components.frameless_dialog import FramelessDialog


class AddStateDialog(FramelessDialog):
    """Dialog for creating a new state."""

    def __init__(self, service: StateService, parent: QtWidgets.QWidget | None = None):
        super().__init__("Add new state", parent)
        self.service = service
        self.selected_gif_paths: list[Path] = []
        self.imported_gif_paths: list[Path] = []
        self._created_key: str | None = None
        self._use_pool = False
        self._setup_ui()

    def _setup_ui(self):
        layout = QtWidgets.QFormLayout()
        self.content_layout.addLayout(layout)

        self.key_edit = QtWidgets.QLineEdit()
        layout.addRow("Unique state key:", self.key_edit)

        self.label_edit = QtWidgets.QLineEdit()
        layout.addRow("Display name:", self.label_edit)

        # GIF selection
        gif_layout = QtWidgets.QHBoxLayout()
        self.gif_label = QtWidgets.QLabel("No GIF selected")
        self.gif_label.setStyleSheet("color: #9c6b8a;")
        gif_layout.addWidget(self.gif_label)

        select_gif_btn = QtWidgets.QPushButton("Select GIF(s)")
        select_gif_btn.clicked.connect(self._on_select_gif)
        self._select_gif_btn = select_gif_btn
        gif_layout.addWidget(select_gif_btn)

        layout.addRow("GIF file(s):", gif_layout)

        self._import_status = QtWidgets.QLabel()
        self._import_status.setWordWrap(True)
        layout.addRow(self._import_status)

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons
        layout.addRow(buttons)

    def _on_select_gif(self):
        """Handle GIF file selection (supports multiple files)."""
        file_paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Select GIF file(s)", "", "Animated Images (*.gif *.apng *.webp);;All Files (*.*)"
        )

        if file_paths:
            self.selected_gif_paths = [Path(p) for p in file_paths]
            count = len(self.selected_gif_paths)
            if count == 1:
                self.gif_label.setText(self.selected_gif_paths[0].name)
            else:
                self.gif_label.setText(f"{count} GIFs selected")
            self.gif_label.setStyleSheet("color: #4a2040;")

    def _on_accept(self):
        if self._created_key is not None:
            self._import_pending()
            return
        key = self.key_edit.text().strip()
        if not key:
            QtWidgets.QMessageBox.warning(self, "Add state", "Key cannot be empty.")
            return

        if self.service.get_state(key):
            QtWidgets.QMessageBox.warning(
                self, "Add state", "A state with this key already exists."
            )
            return

        if self.service.is_movement_only_state(key):
            QtWidgets.QMessageBox.warning(
                self, "Add state", "This key is reserved for movement animations."
            )
            return

        label = self.label_edit.text().strip() or key.capitalize()

        # Create state
        try:
            state = self.service.add_state(key, label)
        except DoroError as exc:
            QtWidgets.QMessageBox.warning(
                self, "建立姿勢失敗", exc.user_message + "。請確認儲存空間與寫入權限後重試。"
            )
            return
        if not state:
            QtWidgets.QMessageBox.warning(self, "Add state", "Failed to create state.")
            return

        self._created_key = state.key
        self._use_pool = len(self.selected_gif_paths) > 1
        self.key_edit.setText(state.key)
        self.key_edit.setEnabled(False)
        self.label_edit.setEnabled(False)
        self._select_gif_btn.setEnabled(False)
        self._import_pending()

    def _import_pending(self):
        """Keep the original import mode when only one file remains in a batch."""
        operation = self.service.add_gif if self._use_pool else self.service.set_gif
        pending = []
        errors = []
        for path in self.selected_gif_paths:
            reason = None
            try:
                if not operation(self._created_key, path):
                    reason = "無法匯入，請確認檔案仍可讀取"
            except DoroError as exc:
                reason = exc.user_message
            except (OSError, ValueError):
                reason = "無法讀取或儲存動畫"
            if reason is None:
                self.imported_gif_paths.append(path)
            else:
                pending.append(path)
                errors.append(f"{path.name}：{reason}")
        self.selected_gif_paths = pending
        if pending:
            self.gif_label.setText(f"尚有 {len(pending)} 個動畫未匯入")
            message = (
                f"姿勢已建立，已匯入 {len(self.imported_gif_paths)} 個動畫。\n"
                + "\n".join(errors)
                + "\n請確認檔案、儲存空間與寫入權限後重試。\n"
                + "選擇完成或關閉視窗，會保留已建立的姿勢與成功動畫。"
            )
            self._import_status.setText(message)
            self._buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText(
                "重試未完成動畫"
            )
            self._buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText(
                "完成並保留成果"
            )
            QtWidgets.QMessageBox.warning(self, "部分動畫未匯入", message)
            return
        self.accept()

    def reject(self):
        """Once creation succeeded, closing reports the saved result to callers."""
        if self._created_key is not None:
            self.accept()
        else:
            super().reject()


def show_add_state_dialog(
    service: StateService, parent: QtWidgets.QWidget | None = None
) -> str | None:
    """
    Show add state dialog.

    Returns:
        Created state key or None if cancelled
    """
    dialog = AddStateDialog(service, parent)
    if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
        return dialog.key_edit.text().strip()
    return None

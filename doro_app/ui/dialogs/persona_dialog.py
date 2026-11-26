"""「Edit persona…」: one tab per persona file (ADR 0008)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.persona.book import ALL_PARTS, FEELINGS, IDLE, SOUL, VOICE, PersonaBook

_HINTS = {
    SOUL.key: "她的身分與性格：叫什麼、怎麼稱呼你、是什麼樣的個性。",
    VOICE.key: "她怎麼說話：語氣、口頭禪、句子長短，可以放幾句範例。",
    FEELINGS.key: "聽到什麼樣的話，要挑哪一種情緒或姿勢。",
    IDLE.key: "沒人理她時自己說的台詞，一行一句（不會呼叫模型）。",
}


class PersonaDialog(QtWidgets.QDialog):
    """Edit soul / voice / feelings / idle lines; nothing is written until 儲存."""

    def __init__(
        self,
        persona: PersonaBook,
        parent: QtWidgets.QWidget | None = None,
        *,
        on_saved: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Doro 的人格")
        self.setMinimumSize(560, 480)
        self._persona = persona
        self._on_saved = on_saved or (lambda: None)

        root = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(
            "人格分成幾個檔案，每次聊天都照「她是誰 → 說話方式 → 情緒」的順序組起來，"
            "所有功能共用。回覆格式與她會做什麼由程式負責，不用寫在這裡。\n"
            f"檔案位置：{persona.root}"
        )
        intro.setWordWrap(True)
        intro.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(intro)

        self.tabs = QtWidgets.QTabWidget()
        self.editors: dict[str, QtWidgets.QPlainTextEdit] = {}
        for part in ALL_PARTS:
            page = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout(page)
            hint = QtWidgets.QLabel(_HINTS[part.key])
            hint.setWordWrap(True)
            layout.addWidget(hint)
            editor = QtWidgets.QPlainTextEdit()
            editor.setPlainText(persona.read(part))
            layout.addWidget(editor, 1)
            restore = QtWidgets.QPushButton("還原這一頁的預設內容")
            restore.clicked.connect(lambda _=False, p=part: self._restore(p))
            layout.addWidget(restore, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
            self.tabs.addTab(page, part.title)
            self.editors[part.key] = editor
        root.addWidget(self.tabs, 1)

        buttons = QtWidgets.QHBoxLayout()
        folder = QtWidgets.QPushButton("開啟資料夾")
        folder.clicked.connect(self._open_folder)
        buttons.addWidget(folder)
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

    def _restore(self, part) -> None:
        # Only fills the editor; the file changes when the user presses 儲存.
        self.editors[part.key].setPlainText(self._persona.default(part))

    def accept(self) -> None:
        try:
            for part in ALL_PARTS:
                self._persona.write(part, self.editors[part.key].toPlainText())
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self, "儲存失敗", f"人格檔案沒有存成功：{exc}")
            return
        self._on_saved()
        super().accept()

    def _open_folder(self) -> None:
        self._persona.root.mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self._persona.root)))

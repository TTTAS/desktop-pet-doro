"""State Manager Dialog - manage all states with GIF previews (card grid)."""

from __future__ import annotations

import random
from collections.abc import Callable
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from ....core.state import State, StateService
from ....core.state.repository import REACTION_SLOTS
from ....utils import paths
from ....utils.config_manager import ConfigManager
from ...components.frameless_dialog import FramelessDialog
from ...components.gif_player import GifPlayer

# ───────────────────────────────────────────────────────────
# State Card Widget
# ───────────────────────────────────────────────────────────


class _StateCard(QtWidgets.QFrame):
    """A card displaying a single state with GIF preview and actions."""

    edit_gif_clicked = QtCore.Signal(str)  # state_key
    edit_clicked = QtCore.Signal(str)  # state_key
    remove_clicked = QtCore.Signal(str)  # state_key

    CARD_WIDTH = 200
    PREVIEW_SIZE = 128

    def __init__(
        self,
        state: State,
        key: str,
        gif_paths: list[Path],
        gif_player: GifPlayer,
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__(parent)
        self._key = key
        self._gif_paths = gif_paths
        self._gif_player = gif_player
        self._preview_index = 0

        self.setObjectName("stateCard")
        self.setFixedWidth(self.CARD_WIDTH)
        self.setStyleSheet(
            "#stateCard { background: #ffffff; border: 1px solid rgba(232,96,156,0.25);"
            " border-radius: 12px; }"
            "#stateCard:hover { border-color: #e8609c;"
            " background: #fff8fb; }"
        )
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self._build(state)

    def _build(self, state: State):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        # ── GIF preview area ──
        preview_row = QtWidgets.QHBoxLayout()
        preview_row.setSpacing(2)

        self._left_btn = self._arrow_button("left")
        self._left_btn.clicked.connect(lambda: self._navigate(-1))
        preview_row.addWidget(self._left_btn, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)

        self._preview = QtWidgets.QLabel()
        self._preview.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self._preview.setFixedSize(self.PREVIEW_SIZE, self.PREVIEW_SIZE)
        self._preview.setStyleSheet("background: #fff5fa; border-radius: 8px;")
        preview_row.addWidget(self._preview, 1, QtCore.Qt.AlignmentFlag.AlignCenter)

        self._right_btn = self._arrow_button("right")
        self._right_btn.clicked.connect(lambda: self._navigate(1))
        preview_row.addWidget(self._right_btn, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)

        layout.addLayout(preview_row)

        # Counter
        count = len(self._gif_paths)
        self._counter = QtWidgets.QLabel(f"1/{count}" if count > 0 else "No GIF")
        self._counter.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self._counter.setStyleSheet("font-size: 12px; color: #e8609c; font-weight: 600;")
        layout.addWidget(self._counter)

        # Hide arrows if <= 1 GIF
        if count <= 1:
            self._left_btn.setVisible(False)
            self._right_btn.setVisible(False)

        # Load first GIF
        if self._gif_paths:
            movie = self._gif_player.load(
                self._gif_paths[0], size=QtCore.QSize(self.PREVIEW_SIZE, self.PREVIEW_SIZE)
            )
            if movie:
                self._preview.setMovie(movie)

        # ── Label ──
        label_text = state.label or self._key
        name = QtWidgets.QLabel(label_text)
        name.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        name.setStyleSheet("font-size: 15px; font-weight: bold; color: #4a2040;")
        name.setWordWrap(True)
        layout.addWidget(name)

        key_label = QtWidgets.QLabel(self._key)
        key_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        key_label.setStyleSheet("font-size: 12px; font-weight: 600; color: #9c6b8a;")
        layout.addWidget(key_label)

        # ── Action buttons ──
        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setSpacing(4)

        manage_btn = QtWidgets.QPushButton("Animation")
        manage_btn.setToolTip("Manage animations")
        manage_btn.setFixedHeight(26)
        manage_btn.setStyleSheet(self._small_btn_style())
        manage_btn.clicked.connect(lambda: self.edit_gif_clicked.emit(self._key))
        btn_row.addWidget(manage_btn)

        remove_btn = QtWidgets.QPushButton("Del")
        remove_btn.setToolTip("Remove state")
        remove_btn.setFixedHeight(26)
        remove_btn.setStyleSheet(self._small_btn_danger_style())
        remove_btn.clicked.connect(lambda: self.remove_clicked.emit(self._key))
        btn_row.addWidget(remove_btn)

        layout.addLayout(btn_row)

    # ── Navigation ──

    def _navigate(self, direction: int):
        if not self._gif_paths:
            return
        count = len(self._gif_paths)
        self._preview_index = (self._preview_index + direction) % count
        movie = self._gif_player.load(
            self._gif_paths[self._preview_index],
            size=QtCore.QSize(self.PREVIEW_SIZE, self.PREVIEW_SIZE),
        )
        if movie:
            self._preview.setMovie(movie)
        self._counter.setText(f"{self._preview_index + 1}/{count}")

    # ── Helpers ──

    def _arrow_button(self, direction: str) -> QtWidgets.QPushButton:
        btn = QtWidgets.QPushButton()
        btn.setFixedSize(22, 22)
        btn.setIcon(self._make_arrow_icon(direction))
        btn.setIconSize(QtCore.QSize(14, 14))
        btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; padding: 0; }"
            "QPushButton:hover { background: rgba(232,96,156,0.12); border-radius: 11px; }"
        )
        return btn

    @staticmethod
    def _make_arrow_icon(direction: str) -> QtGui.QIcon:
        px = QtGui.QPixmap(14, 14)
        px.fill(QtCore.Qt.GlobalColor.transparent)
        p = QtGui.QPainter(px)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor("#e8609c"))
        if direction == "left":
            pts = [QtCore.QPointF(10, 2), QtCore.QPointF(4, 7), QtCore.QPointF(10, 12)]
        else:
            pts = [QtCore.QPointF(4, 2), QtCore.QPointF(10, 7), QtCore.QPointF(4, 12)]
        p.drawPolygon(pts)
        p.end()
        return QtGui.QIcon(px)

    @staticmethod
    def _small_btn_style() -> str:
        return (
            "QPushButton { background: rgba(232,96,156,0.12); color: #c0266e;"
            " border: none; border-radius: 6px; padding: 2px 8px;"
            " font-size: 12px; font-weight: bold; }"
            "QPushButton:hover { background: rgba(232,96,156,0.25); }"
        )

    @staticmethod
    def _small_btn_danger_style() -> str:
        return (
            "QPushButton { background: rgba(200,40,40,0.10); color: #c62828;"
            " border: none; border-radius: 6px; padding: 2px 8px;"
            " font-size: 12px; font-weight: bold; }"
            "QPushButton:hover { background: rgba(200,40,40,0.22); }"
        )


# ───────────────────────────────────────────────────────────
# State Manager Dialog
# ───────────────────────────────────────────────────────────


class StateManagerDialog(FramelessDialog):
    """Dialog for managing states — card grid layout."""

    def __init__(
        self,
        service: StateService,
        parent: QtWidgets.QWidget | None = None,
        *,
        config: ConfigManager | None = None,
        open_factory: Callable | None = None,
    ):
        super().__init__("State Manager", parent)
        self.service = service
        self._config = config
        self._open_factory = open_factory
        self._reaction_player = GifPlayer()
        self.setMinimumWidth(660)
        self.setMinimumHeight(480)
        self._gif_player = GifPlayer()
        self._cards: list[_StateCard] = []
        self._setup_ui()
        self._populate()

    def _setup_ui(self):
        layout = self.content_layout
        self._tabs = QtWidgets.QTabWidget()
        layout.addWidget(self._tabs, 1)

        # Scroll area
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")

        self._grid_container = QtWidgets.QWidget()
        self._grid_container.setStyleSheet("background: transparent;")
        self._grid_layout = QtWidgets.QGridLayout(self._grid_container)
        self._grid_layout.setSpacing(14)
        self._grid_layout.setContentsMargins(4, 4, 4, 4)
        scroll.setWidget(self._grid_container)
        self._tabs.addTab(scroll, "姿勢")
        self._tabs.addTab(self._reaction_page(), "互動反應")

        # Bottom buttons
        button_row = QtWidgets.QHBoxLayout()
        button_row.addStretch()

        add_btn = QtWidgets.QPushButton("Add State")
        add_btn.clicked.connect(self._on_add)
        button_row.addWidget(add_btn)
        self._tabs.currentChanged.connect(lambda index: add_btn.setVisible(index == 0))
        self._tabs.currentChanged.connect(self._refresh_reaction)

        close_btn = QtWidgets.QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        button_row.addWidget(close_btn)

        layout.addLayout(button_row)

    def _reaction_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(page)
        self._slots = QtWidgets.QListWidget()
        for name, (label, _) in REACTION_SLOTS.items():
            item = QtWidgets.QListWidgetItem(label, self._slots)
            item.setData(QtCore.Qt.ItemDataRole.UserRole, name)
            item.setToolTip(name)
        self._slots.setCurrentRow(0)
        self._slots.currentRowChanged.connect(self._refresh_reaction)
        layout.addWidget(self._slots, 1)

        detail = QtWidgets.QVBoxLayout()
        layout.addLayout(detail, 2)
        self._preview = QtWidgets.QLabel()
        self._preview.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self._preview.setMinimumHeight(128)
        detail.addWidget(self._preview)
        self._line = QtWidgets.QLabel()
        self._line.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self._line.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self._line.setWordWrap(True)
        detail.addWidget(self._line)
        self._files = QtWidgets.QListWidget()
        detail.addWidget(self._files)
        detail.addWidget(QtWidgets.QLabel("匯入 APNG 時會另存為無損動畫 WebP。"))

        buttons = QtWidgets.QHBoxLayout()
        detail.addLayout(buttons)
        for text, action in (
            ("管理動畫", self._edit_reaction),
            ("素材工廠", self._import_reaction),
            ("編輯台詞", self._edit_lines),
            ("隨機預覽", self._refresh_reaction),
        ):
            if action == self._import_reaction and self._open_factory is None:
                continue
            button = QtWidgets.QPushButton(text)
            button.clicked.connect(action)
            buttons.addWidget(button)
        return page

    def _selected_slot(self) -> str:
        return self._slots.currentItem().data(QtCore.Qt.ItemDataRole.UserRole)

    def _refresh_reaction(self):
        self._preview.clear()
        self._reaction_player.clear()
        if self._tabs.currentIndex() != 1:
            return
        slot = self._selected_slot()
        key = self.service.reaction_key(slot)
        self._files.clear()
        assets = self.service.list_gif_paths(key)
        if assets:
            self._files.addItems([path.name for path in assets])
        else:
            chain = REACTION_SLOTS[slot][1]
            labels = {"click_action": "點擊", "idle": "待機"}
            labels.update({name: label for name, (label, _) in REACTION_SLOTS.items()})
            self._files.addItem("未設定動畫，依序使用 " + " → ".join(labels[k] for k in chain))

        path = self.service.get_gif_path(key)
        if path:
            size = QtGui.QImageReader(str(path)).size()
            scaled = size.scaled(128, 128, QtCore.Qt.AspectRatioMode.KeepAspectRatio)
            movie = self._reaction_player.load(path, size=scaled)
            if movie:
                self._preview.setMovie(movie)
            else:
                self._preview.setText("無法播放 " + path.name)
        else:
            self._preview.setText("尚無可播放的動畫")
        if self._config is None:
            self._config = ConfigManager()
        lines = self._config.reaction_lines(slot)
        self._line.setText(random.choice(lines) if lines else "尚未設定台詞")

    def _edit_reaction(self):
        self._on_edit_gif(self.service.reaction_key(self._selected_slot()))
        self._refresh_reaction()

    def _import_reaction(self):
        if self._open_factory:
            self._open_factory(reaction_key=self.service.reaction_key(self._selected_slot()))
            self._populate()
            self._refresh_reaction()

    def _edit_lines(self):
        slot = self._selected_slot()
        text, accepted = QtWidgets.QInputDialog.getMultiLineText(
            self,
            REACTION_SLOTS[slot][0],
            "每行一句，留空可清除台詞",
            "\n".join(self._config.reaction_lines(slot)),
        )
        if accepted:
            if not self._config.save_reaction_lines(slot, text):
                QtWidgets.QMessageBox.warning(
                    self, "儲存失敗", "無法儲存台詞，請確認設定檔可寫入。"
                )
            self._refresh_reaction()

    def done(self, result: int) -> None:
        self._reaction_player.clear()
        super().done(result)

    def _populate(self):
        # Clear old cards
        self._gif_player.clear()
        self._cards.clear()
        while self._grid_layout.count():
            item = self._grid_layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

        visible_keys = sorted(self.service.visible_state_keys())
        cols = max(1, (self.width() - 80) // (_StateCard.CARD_WIDTH + 14))

        for i, key in enumerate(visible_keys):
            state = self.service.get_state(key)
            if not state:
                continue

            gif_paths = self._get_all_gif_paths(state, key)
            card = _StateCard(state, key, gif_paths, self._gif_player, self._grid_container)
            card.edit_gif_clicked.connect(self._on_edit_gif)
            card.remove_clicked.connect(self._on_remove)
            self._grid_layout.addWidget(card, i // cols, i % cols)
            self._cards.append(card)

    # ── GIF path helpers ──

    def _get_all_gif_paths(self, state: State, key: str) -> list[Path]:
        multi_gifs = self.service.list_gif_paths(key)
        if multi_gifs:
            return multi_gifs

        if state.gif_id:
            gif_path = self.service.get_gif_path_by_id(state.gif_id)
            if gif_path and gif_path.exists():
                return [gif_path]

        fixed_path = paths.STATE_DIR / f"{key}.gif"
        if fixed_path.exists():
            return [fixed_path]

        move_path = paths.STATE_DIR.parent / "ACTION" / "MOVE" / f"{key}.gif"
        if move_path.exists():
            return [move_path]

        return []

    # ── Actions ──

    def _on_add(self):
        from .add_dialog import AddStateDialog

        dialog = AddStateDialog(self.service, self)
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self._populate()

    def _on_edit_gif(self, state_key: str):
        from .gif_gallery_dialog import GifGalleryDialog, apply_gallery_changes

        state = self.service.get_state(state_key)
        if not state:
            return

        gif_paths = self._get_all_gif_paths(state, state_key)
        label = state.label or state_key

        dialog = GifGalleryDialog(state_key, label, gif_paths, parent=self)
        try:
            accepted = dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
        finally:
            # accept()/reject() call hide(), not close(), so the dialog's
            # closeEvent (and the cleanup it runs) never fires. Release the
            # preview QMovies and their buffers before applying gallery edits.
            dialog.cleanup()

        if not accepted:
            return

        # Discard our cards' old animation snapshots before editing files;
        # _populate() rebuilds previews from the resulting assets.
        apply_gallery_changes(
            dialog,
            self,
            self._gif_player.clear,
            lambda filename: self.service.remove_gif(state_key, filename),
            lambda path: self.service.add_gif(state_key, path),
        )

        self._populate()

    def _on_remove(self, key: str):
        if self.service.is_state_protected(key):
            QtWidgets.QMessageBox.warning(
                self, "Remove state", f"Cannot remove built-in state '{key}'."
            )
            return

        reply = QtWidgets.QMessageBox.question(
            self,
            "Remove state",
            f"Remove state '{key}'?",
            QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
        )

        if reply != QtWidgets.QMessageBox.StandardButton.Yes:
            return

        # Release the old card previews before deleting and rebuilding the grid.
        self._gif_player.clear()
        try:
            removed = self.service.remove_state(key)
        except Exception as exc:  # keep the dialog usable whatever went wrong
            removed = False
            QtWidgets.QMessageBox.warning(self, "Remove state", f"Failed to remove state: {exc}")
        else:
            if not removed:
                QtWidgets.QMessageBox.warning(self, "Remove state", "Failed to remove state.")
        finally:
            self._populate()

        if removed and key in self.service.pending_gif_deletions:
            QtWidgets.QMessageBox.information(
                self,
                "Remove state",
                f"已刪除狀態「{key}」，但素材或清理紀錄尚未清理完成（可能被占用或沒有權限）。"
                "關閉此視窗、結束 Doro 或下次啟動時會重試；清理完成前無法重建同名狀態。",
            )

    # ── Lifecycle ──

    def resizeEvent(self, event: QtGui.QResizeEvent):
        super().resizeEvent(event)
        if self._cards:
            self._populate()

    def closeEvent(self, event: QtGui.QCloseEvent):
        self._gif_player.clear()
        self.service.retry_pending_gif_deletions()
        super().closeEvent(event)


def show_state_manager(
    service: StateService,
    parent: QtWidgets.QWidget | None = None,
    *,
    config: ConfigManager | None = None,
    open_factory: Callable | None = None,
):
    """Show state manager dialog."""
    dialog = StateManagerDialog(service, parent, config=config, open_factory=open_factory)
    try:
        dialog.exec()
    finally:
        # reject() only hides the dialog, so closeEvent may never run: release
        # the previews and finish deleting GIFs of removed states here too.
        dialog._gif_player.clear()
        service.retry_pending_gif_deletions()

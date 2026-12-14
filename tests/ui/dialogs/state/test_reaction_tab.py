from pathlib import Path

import pytest
from PySide6 import QtCore, QtWidgets

from doro_app.core.state.repository import REACTION_SLOTS
from doro_app.ui.components.gif_player import movie_source_path
from doro_app.ui.controllers.dialog_manager import DialogManager
from doro_app.ui.dialogs.state import GifGalleryDialog, StateManagerDialog
from doro_app.utils.config_manager import ConfigManager
from doro_app.utils.paths import STATE_DIR


@pytest.fixture
def manager(real_state_service, qtbot, tmp_path):
    real_state_service.initialize(STATE_DIR / "idle.gif")
    config = ConfigManager(tmp_path / "user.ini")
    controller = DialogManager(None, real_state_service, config_manager=config)
    dialog = StateManagerDialog(
        real_state_service, config=config, open_factory=controller.show_asset_factory
    )
    qtbot.addWidget(dialog)
    assert dialog._tabs.tabText(1) == "互動反應"
    dialog._tabs.setCurrentIndex(1)
    yield dialog
    dialog.reject()
    dialog._gif_player.clear()


def test_preview_gallery_and_line_persistence(manager, monkeypatch, tmp_path):
    assert manager._slots.count() == 17
    manager._slots.setCurrentRow(list(REACTION_SLOTS).index("petted_happy"))
    assert "被摸頭 → 點擊 → 待機" in manager._files.item(0).text()
    assert manager._preview.movie().currentImage().height() <= 128
    assert Path(movie_source_path(manager._preview.movie())) == manager.service.get_gif_path("idle")

    def accept(dialog):
        assert not dialog._gif_paths
        dialog._on_add()
        return QtWidgets.QDialog.DialogCode.Accepted

    monkeypatch.setattr(GifGalleryDialog, "exec", accept)
    monkeypatch.setattr(
        QtWidgets.QFileDialog, "getOpenFileNames", lambda *args: ([str(STATE_DIR / "idle.gif")], "")
    )
    manager._edit_reaction()
    (path,) = manager.service.list_gif_paths("petted_happy")
    assert manager._files.item(0).text() == path.name
    assert movie_source_path(manager._preview.movie()) == str(path)

    replies = iter([(" 嘿嘿 \n\n 好舒服！", True), ("取消", False), ("", True)])
    monkeypatch.setattr(QtWidgets.QInputDialog, "getMultiLineText", lambda *args: next(replies))
    manager._edit_lines()
    manager._edit_lines()
    saved = ConfigManager(tmp_path / "user.ini")
    assert saved.reaction_lines("petted_happy") == ["嘿嘿", "好舒服！"]
    assert manager._line.text() in saved.reaction_lines("petted_happy")
    assert not saved.reaction_lines("petted")
    manager._edit_lines()
    assert not saved.reaction_lines("petted_happy")
    manager._tabs.setCurrentIndex(0)
    assert manager._reaction_player.count() == 0


def test_open_factory_targets_selected_reaction(manager, monkeypatch, tmp_path):
    pytest.importorskip("cv2")
    from PIL import Image

    from doro_app.ui.dialogs import asset_factory_dialog as factory

    source = tmp_path / "reaction.webp"
    Image.new("RGBA", (12, 12), "red").save(source)
    monkeypatch.setattr(factory, "load_config", dict)
    monkeypatch.setattr(factory, "save_config", lambda config: None)

    def import_result(dialog):
        assert dialog.target.currentData() == "landed"
        dialog._add_result(str(source))
        dialog._import_selected()
        assert "互動反應" in dialog.status.text()

    monkeypatch.setattr(factory.AssetFactoryDialog, "exec", import_result)
    manager._slots.setCurrentRow(list(REACTION_SLOTS).index("landed"))
    assert manager._slots.currentItem().data(QtCore.Qt.ItemDataRole.UserRole) == "landed"
    manager._import_reaction()
    (imported,) = manager.service.list_gif_paths("landed")
    assert imported.read_bytes() == source.read_bytes()
    assert manager._files.item(0).text() == imported.name

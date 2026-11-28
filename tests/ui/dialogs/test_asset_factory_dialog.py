"""Exercise the real Qt worker boundary and media import without an AI download."""

from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest

pytest.importorskip("cv2")
pytest.importorskip("PIL")
from PIL import Image
from PySide6 import QtCore, QtWidgets

from doro_app.core.exceptions import ConfigSaveError, GifStorageError
from doro_app.core.gif_factory.pipeline import ProcessingCancelled
from doro_app.core.state import StateRepository
from doro_app.ui.dialogs import asset_factory_dialog as module


@pytest.fixture
def dialog(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr(module, "load_config", dict)
    monkeypatch.setattr(module, "save_config", lambda config: None)
    service = Mock()
    service.visible_state_keys.return_value = ["idle"]
    service.get_state.return_value = Mock(label="Idle")
    service.add_gif.return_value = True
    widget = module.AssetFactoryDialog(service)
    qtbot.addWidget(widget)
    widget.mode.setCurrentIndex(1)
    widget.output_dir.setText(str(tmp_path))
    yield widget
    widget.shutdown()


def test_load_preview_export_and_import(qtbot, dialog):
    fixture = Path(__file__).parents[2] / "gif_factory/fixtures/ComfyUI_00012_.mp4"
    dialog._paths = [fixture]
    dialog._load_video(0)
    qtbot.waitUntil(lambda: dialog._job is None and bool(dialog._frames), timeout=15000)
    qtbot.waitUntil(
        lambda: dialog._job is None and "預覽完成" in dialog.status.text(), timeout=15000
    )
    assert not dialog.preview.pixmap().isNull()
    dialog._export_frame()
    qtbot.waitUntil(lambda: dialog._job is None, timeout=15000)
    png = Path(dialog.results.item(0).text())
    assert Image.open(png).mode == "RGBA"
    dialog.size.setValue(48)
    dialog._export_animation()
    qtbot.waitUntil(lambda: dialog._job is None, timeout=30000)
    webp = Path(dialog.results.item(1).text())
    with Image.open(webp) as image:
        assert image.n_frames > 1
        assert max(image.size) == 48
    dialog.target.setCurrentIndex(1)
    dialog._import_selected()
    dialog.service.add_gif.assert_called_once_with("idle", webp)


def test_gif_converts_to_uniform_canvas_gif_and_imports(qtbot, dialog, tmp_path):
    source = tmp_path / "web.gif"
    frames = [Image.new("RGBA", (30, 12), (0, 0, 0, 0)) for _ in range(3)]
    for i, frame in enumerate(frames):
        frame.paste((255, 0, 0, 255), (i * 5, 2, i * 5 + 5, 8))
    frames[0].save(source, save_all=True, append_images=frames[1:], duration=80, loop=0)
    dialog.mode.setCurrentIndex(dialog.mode.findData("none"))
    dialog.fmt.setCurrentText("gif")
    dialog.size_mode.setCurrentIndex(dialog.size_mode.findData("canvas"))
    dialog.size.setValue(64)
    dialog._paths = [source]
    dialog._load_video(0)
    qtbot.waitUntil(lambda: dialog._job is None and bool(dialog._frames), timeout=15000)
    qtbot.waitUntil(lambda: dialog._job is None and "預覽完成" in dialog.status.text())
    dialog._export_animation()
    qtbot.waitUntil(lambda: dialog._job is None and dialog.results.count() == 1, timeout=15000)
    gif = Path(dialog.results.item(0).text())
    assert gif.suffix == ".gif" and gif != source
    with Image.open(gif) as image:
        assert image.size == (64, 64)
        assert image.n_frames == 3
    dialog.target.setCurrentIndex(1)
    dialog._import_selected()
    dialog.service.add_gif.assert_called_once_with("idle", gif)


def test_original_size_mode_disables_size_box(dialog):
    dialog.size_mode.setCurrentIndex(dialog.size_mode.findData("original"))
    assert not dialog.size.isEnabled()
    assert dialog._export_settings()[1] == {"size": None, "canvas": False, "doro": None}


def test_doro_mode_previews_against_reference_and_exports_doro_layout(qtbot, dialog, tmp_path):
    source = tmp_path / "padded.gif"
    frames = [Image.new("RGBA", (400, 400), (0, 0, 0, 0)) for _ in range(2)]
    for i, frame in enumerate(frames):
        frame.paste((255, 0, 0, 255), (150 + i * 10, 100, 250 + i * 10, 300))
    frames[0].save(source, save_all=True, append_images=frames[1:], duration=80, loop=0)
    dialog.mode.setCurrentIndex(dialog.mode.findData("none"))
    dialog.size_mode.setCurrentIndex(dialog.size_mode.findData("doro"))
    assert dialog.body_height.isVisibleTo(dialog) and not dialog.size.isVisibleTo(dialog)
    dialog.body_height.setValue(120)
    dialog._paths = [source]
    dialog._load_video(0)
    qtbot.waitUntil(lambda: dialog._job is None and bool(dialog._frames), timeout=15000)
    qtbot.waitUntil(lambda: dialog._job is None and "參考 Doro" in dialog.status.text())
    assert "估算" not in dialog.status.text()
    dialog._export_animation()
    qtbot.waitUntil(lambda: dialog._job is None and dialog.results.count() == 1, timeout=15000)
    with Image.open(dialog.results.item(0).text()) as image:
        assert image.size == (200, 200)
        image.seek(0)
        first = image.convert("RGBA")
    _, top, _, bottom = first.getchannel("A").getbbox()
    assert (top, bottom) == (66, 186)


def test_png_frame_matches_same_frame_of_doro_animation(qtbot, dialog, tmp_path):
    source = tmp_path / "jump.gif"
    frames = [Image.new("RGBA", (300, 300), (0, 0, 0, 0)) for _ in range(3)]
    for frame, top in zip(frames, (150, 148, 120)):  # 最後一格跳起
        frame.paste((255, 0, 0, 255), (100, top, 150, top + 100))
    frames[0].save(source, save_all=True, append_images=frames[1:], duration=80, loop=0, disposal=2)
    dialog.mode.setCurrentIndex(dialog.mode.findData("none"))
    dialog.size_mode.setCurrentIndex(dialog.size_mode.findData("doro"))
    dialog._paths = [source]
    dialog._load_video(0)
    qtbot.waitUntil(lambda: dialog._job is None and bool(dialog._frames), timeout=15000)
    qtbot.waitUntil(lambda: dialog._job is None and "參考 Doro" in dialog.status.text())
    assert "估算" not in dialog.status.text()
    dialog.frame.setValue(2)
    qtbot.waitUntil(lambda: dialog._job is None and "參考 Doro" in dialog.status.text())
    dialog._export_frame()
    qtbot.waitUntil(lambda: dialog._job is None and dialog.results.count() == 1)
    dialog.fmt.setCurrentText("webp")
    dialog._export_animation()
    qtbot.waitUntil(lambda: dialog._job is None and dialog.results.count() == 2, timeout=15000)
    png = Image.open(dialog.results.item(0).text()).convert("RGBA")
    with Image.open(dialog.results.item(1).text()) as animation:
        animation.seek(2)
        third = animation.convert("RGBA")
    assert png.getchannel("A").getbbox() == third.getchannel("A").getbbox()
    assert png.getchannel("A").getbbox()[3] < 186  # 跳起的那格沒有被拉回地面


def test_doro_export_reports_clipped_frames(qtbot, dialog, tmp_path):
    source = tmp_path / "travel.gif"
    frames = [Image.new("RGBA", (600, 200), (0, 0, 0, 0)) for _ in range(2)]
    frames[0].paste((255, 0, 0, 255), (20, 50, 80, 170))
    frames[1].paste((255, 0, 0, 255), (500, 50, 560, 170))
    frames[0].save(source, save_all=True, append_images=frames[1:], duration=80, loop=0)
    dialog.mode.setCurrentIndex(dialog.mode.findData("none"))
    dialog.size_mode.setCurrentIndex(dialog.size_mode.findData("doro"))
    dialog._paths = [source]
    dialog._load_video(0)
    qtbot.waitUntil(
        lambda: dialog._job is None and "參考 Doro" in dialog.status.text(), timeout=15000
    )
    assert "超出畫布" in dialog.status.text()
    dialog._export_animation()
    qtbot.waitUntil(lambda: dialog._job is None and dialog.results.count() == 1, timeout=15000)
    assert "travel.gif 2 格" in dialog.status.text()


def test_flip_applies_to_preview_png_and_animation(qtbot, dialog, tmp_path):
    source = tmp_path / "facing_left.gif"
    frames = [Image.new("RGBA", (40, 20), (0, 0, 0, 0)) for _ in range(2)]
    for i, frame in enumerate(frames):
        frame.paste((255, 0, 0, 255), (2 + i, 2, 6 + i, 6))  # 左上角的紅點
    frames[0].save(source, save_all=True, append_images=frames[1:], duration=80, loop=0, disposal=2)
    dialog.mode.setCurrentIndex(dialog.mode.findData("none"))
    dialog.size_mode.setCurrentIndex(dialog.size_mode.findData("original"))
    dialog._paths = [source]
    dialog._load_video(0)
    qtbot.waitUntil(lambda: dialog._job is None and bool(dialog._frames), timeout=15000)
    qtbot.waitUntil(lambda: dialog._job is None and "預覽完成" in dialog.status.text())

    dialog.flip_h.setChecked(True)
    assert dialog.source.source.getpixel((35, 3))[3] == 255  # 原圖預覽已翻到右邊
    qtbot.waitUntil(lambda: dialog._job is None and "預覽完成" in dialog.status.text())
    dialog.frame.setValue(0)
    qtbot.waitUntil(lambda: dialog._job is None)
    dialog._export_frame()
    qtbot.waitUntil(lambda: dialog._job is None and dialog.results.count() == 1)
    dialog._export_animation()
    qtbot.waitUntil(lambda: dialog._job is None and dialog.results.count() == 2, timeout=15000)

    png = Image.open(dialog.results.item(0).text()).convert("RGBA")
    with Image.open(dialog.results.item(1).text()) as animation:
        first = animation.convert("RGBA")
    for image in (png, first):
        assert image.getpixel((35, 3))[3] == 255
        assert image.getpixel((3, 3))[3] == 0


def test_failed_load_clears_previous_source(qtbot, dialog, tmp_path):
    dialog._frames = [Image.new("RGB", (20, 20))]
    dialog._paths = [tmp_path / "missing.mp4"]
    dialog._load_video(0)
    qtbot.waitUntil(lambda: dialog._job is None)
    assert not dialog._frames
    assert not dialog.animate.isEnabled()
    assert "找不到" in dialog.status.text()


def test_close_waits_for_cancelled_worker(qtbot, dialog):
    started = Event()

    def work(job):
        started.set()
        job.cancel.wait(5)
        raise ProcessingCancelled("已取消")

    dialog.show()
    dialog._start_job(work, lambda result: pytest.fail("cancelled work cannot succeed"))
    qtbot.waitUntil(started.is_set)
    dialog.reject()
    qtbot.waitUntil(lambda: dialog._job is None)
    assert not dialog.isVisible()


def test_worker_completion_runs_on_gui_thread(qtbot, dialog):
    observed = []
    dialog._start_job(
        lambda job: QtCore.QThread.currentThread(),
        lambda worker_thread: observed.append((worker_thread, QtCore.QThread.currentThread())),
    )
    qtbot.waitUntil(lambda: bool(observed))
    worker, completion = observed[0]
    assert worker != completion
    assert completion == QtWidgets.QApplication.instance().thread()


def test_import_failures_are_visible(dialog):
    dialog._add_result("result.webp")
    dialog.target.setCurrentIndex(1)
    dialog.service.add_gif.return_value = False
    dialog._import_selected()
    assert "失敗" in dialog.status.text()


@pytest.mark.parametrize(
    "failure",
    [
        False,
        ConfigSaveError("states.json", "disk full"),
        GifStorageError("locked"),
        OSError("locked"),
        ValueError("invalid"),
    ],
)
def test_partial_import_retries_only_failed_animation(dialog, failure):
    for name in ("first.gif", "failed.webp", "last.apng", "still.png"):
        dialog._add_result(name)
    dialog.target.setCurrentIndex(1)
    dialog.service.add_gif.side_effect = [True, failure, True]
    dialog._import_selected()
    assert dialog.service.add_gif.call_count == 3
    assert [item.text() for item in dialog.results.selectedItems()] == ["failed.webp", "still.png"]
    assert "2/3" in dialog.status.text()
    assert "failed.webp" in dialog.status.text()
    assert "重試" in dialog.status.text()
    assert "失敗" in dialog.results.item(1).toolTip()
    assert "已匯入" in dialog.results.item(0).toolTip()
    dialog.service.add_gif.reset_mock(side_effect=True)
    dialog.service.add_gif.return_value = True
    dialog._import_selected()
    dialog.service.add_gif.assert_called_once_with("idle", Path("failed.webp"))
    assert [item.text() for item in dialog.results.selectedItems()] == ["still.png"]
    assert "已匯入" in dialog.results.item(1).toolTip()
    dialog._import_selected()
    assert dialog.service.add_gif.call_count == 1


def test_import_retry_preserves_real_pool_without_duplicates(
    dialog, real_state_service, temp_state_file, tmp_path, monkeypatch
):
    service = real_state_service
    service.initialize()
    service.add_state("pose", "Pose")
    dialog.service = service
    dialog.target.addItem("Pose", "pose")
    dialog.target.setCurrentIndex(dialog.target.count() - 1)
    for index in range(3):
        path = tmp_path / f"animation{index}.gif"
        path.write_bytes(f"animation {index}".encode())
        dialog._add_result(str(path))
    save = StateRepository.save_all
    calls = 0

    def fail_second(repo, *args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ConfigSaveError(str(temp_state_file), "disk full")
        return save(repo, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(StateRepository, "save_all", fail_second)
        dialog._import_selected()
    assert {p.read_bytes() for p in service.list_gif_paths("pose")} == {
        b"animation 0",
        b"animation 2",
    }
    assert "無法儲存設定檔" in dialog.status.text()
    assert "2/3" in dialog.status.text()
    dialog._import_selected()
    assert len(service.list_gif_paths("pose")) == 3
    assert {p.read_bytes() for p in service.list_gif_paths("pose")} == {
        b"animation 0",
        b"animation 1",
        b"animation 2",
    }
    assert StateRepository(temp_state_file).load_all()["pose"] == service.get_state("pose")
    assert dialog.results.selectedItems() == []
    dialog._import_selected()
    assert len(service.list_gif_paths("pose")) == 3


def test_successful_output_can_be_selected_for_another_pose(dialog):
    dialog._add_result("result.webp")
    dialog.target.setCurrentIndex(1)
    dialog._import_selected()
    assert dialog.results.selectedItems() == []
    dialog.target.addItem("Rest", "rest")
    dialog.target.setCurrentIndex(dialog.target.count() - 1)
    dialog.results.item(0).setSelected(True)
    dialog._import_selected()
    assert dialog.service.add_gif.call_count == 2
    dialog.service.add_gif.assert_called_with("rest", Path("result.webp"))
    assert "rest" in dialog.results.item(0).toolTip()


@pytest.mark.parametrize("partial", [False, True])
def test_new_pose_result_carries_pending_imports_back_to_factory(
    dialog, real_state_service, tmp_path, monkeypatch, partial
):
    from doro_app.ui.dialogs.state.add_dialog import AddStateDialog

    service = real_state_service
    service.initialize()
    dialog.service = service
    paths = []
    for index in range(2):
        path = tmp_path / f"new{index}.gif"
        path.write_bytes(f"animation {index}".encode())
        paths.append(path)
        dialog._add_result(str(path))
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *_: None)
    original = service.add_gif

    def fail_second(key, path):
        return False if path == paths[1] else original(key, path)

    def create(widget):
        widget.key_edit.setText("NewPose")
        with monkeypatch.context() as patch:
            if partial:
                patch.setattr(service, "add_gif", fail_second)
            widget._on_accept()
        # Finish with the saved state even if the user defers the remaining file.
        widget.reject()
        return widget.result()

    monkeypatch.setattr(AddStateDialog, "exec", create)
    dialog._import_selected()
    assert dialog.target.currentData() == "newpose"
    assert [item.text() for item in dialog.results.selectedItems()] == (
        [str(paths[1])] if partial else []
    )
    assert len(service.list_gif_paths("newpose")) == (1 if partial else 2)
    dialog._import_selected()
    assert len(service.list_gif_paths("newpose")) == 2
    assert dialog.results.selectedItems() == []


def test_missing_optional_dependencies_show_install_help(qtbot, monkeypatch):
    import builtins

    from doro_app.ui.controllers.dialog_manager import DialogManager

    original = builtins.__import__

    def guarded(name, *args, **kwargs):
        if "asset_factory_dialog" in name:
            raise ImportError("No module named cv2")
        return original(name, *args, **kwargs)

    message = Mock()
    monkeypatch.setattr(builtins, "__import__", guarded)
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", message)
    DialogManager(None, Mock()).show_asset_factory()
    assert ".[factory]" in message.call_args.args[2]

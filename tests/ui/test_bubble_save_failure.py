"""The bubble setting must agree with saved data, including after a failed edit."""

from types import SimpleNamespace

import pytest
from PySide6 import QtWidgets

from doro_app.app import DoroApp
from doro_app.core.exceptions import ConfigSaveError
from doro_app.core.state import StateRepository
from doro_app.ui.components.bubble_controller import BubbleController
from doro_app.ui.controllers.state_controller import StateController
from doro_app.ui.viewmodels.doro_viewmodel import DoroViewModel
from doro_app.utils.config_manager import ConfigManager


@pytest.mark.parametrize("visible", [True, False])
def test_bubble_toggle_failure_preserves_display_and_can_retry(
    qtbot, real_state_service, temp_state_file, tmp_path, monkeypatch, visible
):
    service = real_state_service
    service.add_state("pose", "Pose")
    assert service.update_visual_config("pose", bubble_visible=visible)
    assert service.set_state("pose")
    controller = StateController(service, DoroViewModel())
    bubble = BubbleController(ConfigManager(tmp_path / "settings.ini"))
    bubble.set_visible(visible)
    window = QtWidgets.QWidget()
    qtbot.addWidget(window)
    app = SimpleNamespace(window=window, _state_controller=controller, _bubble_controller=bubble)
    original_file = temp_state_file.read_bytes()
    warnings = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *args: warnings.append(args))

    def fail_save(*args, **kwargs):
        raise ConfigSaveError(str(temp_state_file), "disk full")

    with monkeypatch.context() as patch:
        patch.setattr(service._state_repo, "save_all", fail_save)
        DoroApp._on_bubble_toggle_requested(app, "pose", not visible)

    assert bubble.visible is visible
    assert service.get_state("pose").visual.bubble_visible is visible
    assert temp_state_file.read_bytes() == original_file
    assert len(warnings) == 1
    assert warnings[0][0] is window
    assert "重試" in warnings[0][2]

    DoroApp._on_bubble_toggle_requested(app, "pose", not visible)
    assert bubble.visible is not visible
    assert StateRepository(temp_state_file).load_all()["pose"].visual.bubble_visible is not visible
    assert len(warnings) == 1

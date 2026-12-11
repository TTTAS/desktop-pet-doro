"""Deletion failures must be visible and leave cards available for retry."""

from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QMessageBox

from doro_app.core.state.models import Transition
from doro_app.ui.dialogs.move_state.manager_dialog import MoveStateManagerDialog


@pytest.mark.parametrize("kind", ["movement", "transition"])
@pytest.mark.parametrize("outcome", ["exception", "false", "cancel"])
def test_removal_failure_and_retry(qtbot, real_state_service, monkeypatch, kind, outcome):
    service = real_state_service
    service.add_state("idle", "Idle")
    if kind == "movement":
        service.add_move_state("target", "idle")
        method = "remove_move_state"
    else:
        service.add_transition(Transition("target", "idle", "idle"))
        method = "remove_transition"
    dialog = MoveStateManagerDialog(service)
    qtbot.addWidget(dialog)
    original_remove = getattr(service, method)
    remove = (
        Mock(side_effect=OSError("config is locked"))
        if outcome == "exception"
        else Mock(return_value=False)
    )
    monkeypatch.setattr(service, method, remove)
    question = Mock(
        return_value=(
            QMessageBox.StandardButton.No if outcome == "cancel" else QMessageBox.StandardButton.Yes
        )
    )
    monkeypatch.setattr(QMessageBox, "question", question)
    warning = Mock()
    monkeypatch.setattr(QMessageBox, "warning", warning)
    populate = Mock(wraps=dialog._populate)
    monkeypatch.setattr(dialog, "_populate", populate)

    dialog._on_remove(kind, "target")

    assert any(card._key == "target" for card in dialog._cards)
    if outcome == "cancel":
        remove.assert_not_called()
        populate.assert_not_called()
        warning.assert_not_called()
    else:
        remove.assert_called_once_with("target")
        populate.assert_called_once_with()
        warning.assert_called_once()
        if outcome == "exception":
            assert "config is locked" in warning.call_args.args[2]

    monkeypatch.setattr(service, method, original_remove)
    question.return_value = QMessageBox.StandardButton.Yes
    warning.reset_mock()
    dialog._on_remove(kind, "target")
    assert not any(card._key == "target" for card in dialog._cards)
    warning.assert_not_called()

"""Persona dialog: tabs per file, restore only fills the editor, save writes all."""

from doro_app.core.persona.book import IDLE, SOUL, VOICE, PersonaBook
from doro_app.ui.dialogs.persona_dialog import PersonaDialog


def test_edit_restore_and_save(qtbot, tmp_path):
    book = PersonaBook(tmp_path / "persona")
    book.write(SOUL, "原本的她")
    saved = []
    dialog = PersonaDialog(book, on_saved=lambda: saved.append(True))
    qtbot.addWidget(dialog)
    assert dialog.tabs.count() == 4
    assert dialog.editors[SOUL.key].toPlainText() == "原本的她"
    dialog.editors[VOICE.key].setPlainText("句尾加喵")
    dialog.editors[IDLE.key].setPlainText("喵～\n睏了")
    dialog._restore(SOUL)
    assert book.read(SOUL) == "原本的她"  # nothing written before 儲存
    dialog.accept()
    assert book.read(SOUL) == book.default(SOUL)
    assert book.read(VOICE) == "句尾加喵"
    assert book.idle_lines() == ["喵～", "睏了"]
    assert saved == [True]

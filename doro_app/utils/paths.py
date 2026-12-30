"""Common filesystem locations used by the Doro application."""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path


def _prepare_sandbox(resources: Path) -> Path | None:
    if os.environ.get("DORO_SANDBOX") != "1":
        return None

    root = Path(tempfile.mkdtemp(prefix="doro-sandbox-")).resolve()
    # Register first so log handles close before removal, including on Windows.
    if os.environ.get("DORO_SANDBOX_KEEP") != "1":
        atexit.register(shutil.rmtree, root)
    shutil.copytree(resources, root / "res")
    return root


PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent
SANDBOX_DIR = _prepare_sandbox(PROJECT_ROOT / "res")
DORO_DIR = (SANDBOX_DIR or Path.home()) / ".doro"
RESOURCES_DIR = (SANDBOX_DIR or PROJECT_ROOT) / "res"
DRAG_DIR = RESOURCES_DIR / "drag"
ACTION_DIR = RESOURCES_DIR / "ACTION"
ACTION_MOVE_DIR = ACTION_DIR / "MOVE"
ACTION_TRANSITION_DIR = ACTION_DIR / "TRANSITION"
STATE_DIR = RESOURCES_DIR / "state"
MOVE_DIR = ACTION_MOVE_DIR
CORE_DIR = PROJECT_ROOT / "core"
CHAT_DIR = CORE_DIR / "chat"
PROMPT_PATH = CHAT_DIR / "dia_prompt.txt"
MOVEMENT_INSTRUCTION_PATH = CHAT_DIR / "movement_instruction.txt"
NETWORK_FAIL_MESSAGES_PATH = CHAT_DIR / "network_fail_doro.txt"
CLICK_ACTIONS_PATH = RESOURCES_DIR / "click.txt"
ACTIONS_JSON_PATH = RESOURCES_DIR / "state" / "actions.json"
COMPANION_PROMPTS_PATH = RESOURCES_DIR / "companion.txt"

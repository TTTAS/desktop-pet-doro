"""Exercise startup in fresh interpreters, before any module caches Doro paths."""

import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest


def _run(tmp_path, script, *args, **options):
    home = tmp_path / "home"
    home.mkdir()
    env = os.environ.copy()
    env.pop("DORO_SANDBOX", None)
    env.pop("DORO_SANDBOX_KEEP", None)
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        XDG_CONFIG_HOME=str(home / "config"),
        TMPDIR=str(tmp_path),
        TEMP=str(tmp_path),
        TMP=str(tmp_path),
        PYTHONIOENCODING="utf-8",
        **options,
    )
    result = subprocess.run(
        [sys.executable, "-c", dedent(script), *args],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        check=False,
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize("keep", [False, True])
def test_sandbox_isolates_writes_and_controls_cleanup(tmp_path, keep):
    # Use the CLI's short-lived chat entry point without contacting a server.
    args = [] if keep else ["--sandbox"]
    options = {"DORO_SANDBOX": "1", "DORO_SANDBOX_KEEP": "1"} if keep else {}
    output = _run(
        tmp_path,
        """
        from pathlib import Path
        from doro_app import cli

        def probe(message):
            from doro_app.bootstrap import bootstrap_environment
            from doro_app.core.a11y.service import _AUDIT_PATH
            from doro_app.core.chat.orchestrator import ChatOrchestrator
            from doro_app.utils import paths
            from doro_app.utils.config_manager import ConfigManager
            from doro_app.utils.exit_diagnostics import DEFAULT_LOG_PATH

            root = paths.SANDBOX_DIR
            assert root is not None
            assert paths.RESOURCES_DIR == root / "res"
            assert paths.DORO_DIR == root / ".doro"
            assert DEFAULT_LOG_PATH == paths.DORO_DIR / "exit_diagnostics.log"
            assert _AUDIT_PATH == paths.DORO_DIR / "share_audit.log"
            assert ChatOrchestrator._default_web_profile_dir().is_relative_to(root)
            original = paths.PROJECT_ROOT / "res" / "state" / "state_list.txt"
            copy = paths.STATE_DIR / "state_list.txt"
            assert copy.read_bytes() == original.read_bytes()
            assert not copy.samefile(original)
            assert paths.ACTIONS_JSON_PATH.is_relative_to(root)
            assert paths.ACTION_MOVE_DIR.is_relative_to(root)
            deps = bootstrap_environment()
            manager = deps.config_manager
            assert Path(manager._settings.fileName()) == root / "doro.ini"
            manager.update_ui(quiet_companion=True)
            manager.save()
            assert ConfigManager().ui.quiet_companion
            deps.state_service.write_state_list()
            assert (paths.DORO_DIR / "doro.log").is_file()
            return 0

        cli.run_chat_test = probe
        cli.main()
        """,
        "--test-chat",
        *args,
        **options,
    )
    root = Path(output.splitlines()[0].removeprefix("Doro sandbox: "))
    assert root.parent == tmp_path.resolve()
    assert root.exists() == keep
    if keep:
        assert (root / "doro.ini").is_file()
        assert (root / "res/state/state_list.txt").is_file()
    assert not (tmp_path / "home/.doro").exists()


def test_normal_paths_are_unchanged(tmp_path):
    _run(
        tmp_path,
        """
        from pathlib import Path
        from unittest.mock import patch
        from PySide6 import QtCore
        from doro_app.utils import paths
        from doro_app.utils.config_manager import ConfigManager
        from doro_app.utils.exit_diagnostics import DEFAULT_LOG_PATH

        assert paths.SANDBOX_DIR is None
        assert paths.RESOURCES_DIR == paths.PROJECT_ROOT / "res"
        assert DEFAULT_LOG_PATH == Path.home() / ".doro" / "exit_diagnostics.log"
        with patch.object(QtCore, "QSettings") as settings, patch.object(ConfigManager, "load"):
            ConfigManager()
            settings.assert_called_once_with("doro-pet", "doro")
        """,
        DORO_SANDBOX_KEEP="1",
    )

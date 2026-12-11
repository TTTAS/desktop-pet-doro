"""Shared atomic persistence for application-owned text files."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from .logger import get_logger

logger = get_logger(__name__)


def write_text_atomically(path: Path, content: str) -> None:
    """Replace a UTF-8 text file only after its complete contents are written.

    The caller must create the parent directory. OSError propagates so each
    repository can retain its existing failure contract. This is a single-file
    replacement, not a multi-file transaction or a guarantee against power loss.
    """
    temporary_path = None
    try:
        # Same directory keeps the replacement on one filesystem. Close the
        # temporary file before replacing so this also works on Windows.
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(content)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError as error:
                # Cleanup must not hide the original save error.
                logger.warning("Failed to remove temporary config %s: %s", temporary_path, error)

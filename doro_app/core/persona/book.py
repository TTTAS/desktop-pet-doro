"""Doro's persona split into small files and assembled the same way every turn.

OpenClaw keeps an agent consistent with ``SOUL.md`` / ``TOOLS.md`` /
``MEMORY.md``. Doro's equivalent (ADR 0008):

- ``~/.doro/persona/soul.md``      她是誰：身分、性格
- ``~/.doro/persona/voice.md``     說話方式：語氣、口頭禪、範例句、節奏
- ``~/.doro/persona/feelings.md``  情緒與狀態：什麼情緒挑哪種姿勢
- ``~/.doro/persona/idle_lines.txt`` 她自己閒聊時的預寫台詞（一行一句）

What she can do is generated from the live settings (``capabilities.py``) and
what she remembers lives in ``~/.doro/memory`` (ADR 0006), so neither is
hand-written here.

The folder lives in the user's home so app updates never overwrite it. On first
use it is filled by splitting the old single-file persona (``dia_prompt.txt``)
at its 【…】 headings; defaults ship in ``doro_app/res/persona``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ...utils.logger import get_logger
from ...utils.paths import RESOURCES_DIR

logger = get_logger(__name__)

DEFAULT_PERSONA_DIR = Path.home() / ".doro" / "persona"
BUNDLED_PERSONA_DIR = RESOURCES_DIR / "persona"
MAX_IDLE_LINES = 200


@dataclass(frozen=True)
class PersonaPart:
    key: str
    filename: str
    title: str  # heading used when assembling the prompt / dialog tab


SOUL = PersonaPart("soul", "soul.md", "她是誰")
VOICE = PersonaPart("voice", "voice.md", "說話方式")
FEELINGS = PersonaPart("feelings", "feelings.md", "情緒與狀態")
IDLE = PersonaPart("idle", "idle_lines.txt", "自己閒聊的台詞")

# Prompt order is fixed: identity first, then how she talks, then reactions.
PROMPT_PARTS = (SOUL, VOICE, FEELINGS)
ALL_PARTS = PROMPT_PARTS + (IDLE,)

# Old dia_prompt.txt headings → file. Anything unknown goes to soul.md.
_LEGACY_SECTIONS = {
    "人設": SOUL,
    "語氣與性格補充": SOUL,
    "語氣模組": VOICE,
    "對話節奏": VOICE,
    "特殊語感參考": VOICE,
    "感情反應指引": FEELINGS,
}
_HEADING_RE = re.compile(r"(?m)^【([^】]+)】[ \t]*$")


def split_legacy_prompt(text: str) -> dict[str, str]:
    """Split a one-file persona at its 【…】 headings into soul/voice/feelings."""
    text = (text or "").strip()
    out: dict[str, list[str]] = {p.key: [] for p in PROMPT_PARTS}
    pieces = _HEADING_RE.split(text)
    lead = pieces[0].strip()
    if lead:
        out[SOUL.key].append(lead)
    for i in range(1, len(pieces), 2):
        heading, body = pieces[i].strip(), pieces[i + 1].strip()
        part = _LEGACY_SECTIONS.get(heading, SOUL)
        out[part.key].append(f"【{heading}】\n{body}" if body else f"【{heading}】")
    return {key: "\n\n".join(chunks) for key, chunks in out.items()}


class PersonaBook:
    """Read, write, migrate and assemble the persona files."""

    def __init__(
        self,
        root: Path = DEFAULT_PERSONA_DIR,
        *,
        bundled: Path = BUNDLED_PERSONA_DIR,
        legacy_prompt: Path | None = None,
    ) -> None:
        self._root = Path(root)
        self._bundled = Path(bundled)
        self._legacy = Path(legacy_prompt) if legacy_prompt else None
        try:
            self._ensure()
        except OSError as exc:
            logger.warning(f"Persona folder unavailable, using bundled defaults: {exc}")

    @property
    def root(self) -> Path:
        return self._root

    def path(self, part: PersonaPart) -> Path:
        return self._root / part.filename

    # ------------------------------------------------------------------ setup
    def _ensure(self) -> None:
        """Create missing files: from the legacy prompt once, else from defaults."""
        missing = [p for p in ALL_PARTS if not self.path(p).exists()]
        if not missing:
            return
        self._root.mkdir(parents=True, exist_ok=True)
        fresh = len(missing) == len(ALL_PARTS)
        legacy = {}
        if fresh and self._legacy is not None and self._legacy.is_file():
            legacy = split_legacy_prompt(self._legacy.read_text(encoding="utf-8"))
            logger.info(f"Persona migrated from {self._legacy.name} into {self._root}")
        for part in missing:
            if legacy and part in PROMPT_PARTS:
                # May be empty on purpose: a legacy prompt without voice/feelings
                # headings had everything in one place, which now sits in soul.md.
                text = legacy[part.key]
            else:
                text = self.default(part)
            self.path(part).write_text(text.strip() + "\n", encoding="utf-8")

    def default(self, part: PersonaPart) -> str:
        try:
            return (self._bundled / part.filename).read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    # ------------------------------------------------------------------ read/write
    def read(self, part: PersonaPart) -> str:
        try:
            return self.path(part).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return self.default(part)
        except OSError as exc:
            logger.warning(f"Cannot read persona {part.filename}: {exc}")
            return self.default(part)

    def write(self, part: PersonaPart, text: str) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
        self.path(part).write_text((text or "").strip() + "\n", encoding="utf-8")

    def restore_default(self, part: PersonaPart) -> str:
        text = self.default(part)
        self.write(part, text)
        return text

    # ------------------------------------------------------------------ assembly
    def compose(self) -> str:
        """The persona layer of every prompt, in a fixed order (ADR 0005 / 0008)."""
        sections = []
        for part in PROMPT_PARTS:
            body = self.read(part)
            if body:
                sections.append(f"《{part.title}》\n{body}")
        return "\n\n".join(sections)

    def idle_lines(self) -> list[str]:
        lines = [ln.strip() for ln in self.read(IDLE).splitlines()]
        return list(dict.fromkeys(ln for ln in lines if ln and not ln.startswith("#")))[
            :MAX_IDLE_LINES
        ]

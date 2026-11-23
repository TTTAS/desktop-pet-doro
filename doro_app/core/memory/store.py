"""Doro's long-term memory: plain local Markdown files, nothing leaves the machine.

Layout under ``~/.doro/memory`` (OpenClaw-style, but owned by Doro's own code):

- ``about_you.md`` — short facts Doro remembers about the user, one ``- `` bullet
  each. The user can read and edit it (also from the 「記憶…」 dialog).
- ``log/YYYY-MM-DD.md`` — what was said each day (``HH:MM 你：…`` / ``HH:MM Doro：…``),
  kept for ``LOG_KEEP_DAYS`` days so the next start can pick the thread back up.

Only direct user chat writes here (see ``ChatController``): page answers,
presence comments and Doro's own idle lines never do, so web content cannot
plant "memories".
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from pathlib import Path

from ...utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_MEMORY_DIR = Path.home() / ".doro" / "memory"
FACTS_FILE = "about_you.md"
LOG_DIR = "log"

MAX_FACTS = 60
MAX_FACT_CHARS = 80
LOG_KEEP_DAYS = 30
RECENT_LINES = 6
MAX_LOG_LINE_CHARS = 200

_FACTS_HEADER = "# Doro 記得的事\n\n<!-- 一行一件事；可以直接編輯或刪除。 -->\n\n"
_LOG_LINE_RE = re.compile(r"^\d{2}:\d{2} (你|Doro)：")


def _clean(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text[:limit].rstrip()


def _key(fact: str) -> str:
    """Comparison key: ignore spacing and trailing punctuation."""
    return re.sub(r"[\s。．.!！?？，,、]+", "", fact).casefold()


class MemoryStore:
    """Read/write Doro's memory files. Safe to call when disabled (no-ops)."""

    def __init__(
        self,
        root: Path = DEFAULT_MEMORY_DIR,
        *,
        enabled: Callable[[], bool] = lambda: True,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._root = Path(root)
        self._enabled = enabled
        self._now = now
        # Lines from earlier sessions, frozen at start-up: this session's turns
        # are already in the chat history, so repeating them would be noise.
        self._earlier: list[str] = []
        self._earlier_day: date | None = None
        try:
            self._prune_old_logs()
            self._earlier_day, self._earlier = self._latest_log_tail()
        except OSError as exc:
            logger.warning(f"Memory unavailable: {exc}")

    # ------------------------------------------------------------------ paths
    @property
    def root(self) -> Path:
        return self._root

    @property
    def facts_path(self) -> Path:
        return self._root / FACTS_FILE

    @property
    def enabled(self) -> bool:
        try:
            return bool(self._enabled())
        except Exception:
            return False

    def _log_path(self, day: date) -> Path:
        return self._root / LOG_DIR / f"{day.isoformat()}.md"

    # ------------------------------------------------------------------ facts
    def facts(self) -> list[str]:
        try:
            text = self.facts_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except OSError as exc:
            logger.warning(f"Cannot read memory facts: {exc}")
            return []
        out = []
        for line in text.splitlines():
            line = line.strip()
            if line.startswith(("- ", "* ")):
                fact = _clean(line[2:], MAX_FACT_CHARS)
                if fact:
                    out.append(fact)
        return out

    def set_facts(self, facts: Iterable[str]) -> list[str]:
        """Replace every fact (used by the memory dialog). Returns what was kept."""
        kept: list[str] = []
        seen: set[str] = set()
        for fact in facts:
            fact = _clean(fact.lstrip("-*• ").strip(), MAX_FACT_CHARS)
            key = _key(fact)
            if fact and key not in seen:
                seen.add(key)
                kept.append(fact)
        kept = kept[-MAX_FACTS:]
        self._root.mkdir(parents=True, exist_ok=True)
        body = "".join(f"- {fact}\n" for fact in kept)
        self.facts_path.write_text(_FACTS_HEADER + body, encoding="utf-8")
        return kept

    def remember(self, new: Iterable[str], forget: Iterable[str] = ()) -> bool:
        """Add facts and drop forgotten ones. Returns True when anything changed."""
        if not self.enabled:
            return False
        new = [f for f in (_clean(x, MAX_FACT_CHARS) for x in new or ()) if f]
        forget_keys = [k for k in (_key(_clean(x, MAX_FACT_CHARS)) for x in forget or ()) if k]
        if not new and not forget_keys:
            return False
        current = self.facts()

        def forgotten(fact: str) -> bool:
            key = _key(fact)
            return any(k == key or (len(k) >= 2 and k in key) for k in forget_keys)

        updated = [f for f in current if not forgotten(f)]
        keys = {_key(f) for f in updated}
        for fact in new:
            if _key(fact) not in keys:
                keys.add(_key(fact))
                updated.append(fact)
        if updated == current:
            return False
        try:
            self.set_facts(updated)
        except OSError as exc:
            logger.warning(f"Cannot save memory facts: {exc}")
            return False
        logger.info(f"Memory updated: {len(current)} -> {len(updated)} facts")
        return True

    # ------------------------------------------------------------------ daily log
    def log_exchange(self, user_text: str, doro_line: str) -> None:
        if not self.enabled:
            return
        now = self._now()
        stamp = now.strftime("%H:%M")
        lines = []
        user_text = _clean(user_text, MAX_LOG_LINE_CHARS)
        doro_line = _clean(doro_line, MAX_LOG_LINE_CHARS)
        if user_text:
            lines.append(f"{stamp} 你：{user_text}\n")
        if doro_line:
            lines.append(f"{stamp} Doro：{doro_line}\n")
        if not lines:
            return
        path = self._log_path(now.date())
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            new_file = not path.exists()
            with path.open("a", encoding="utf-8") as fh:
                if new_file:
                    fh.write(f"# {now.date().isoformat()}\n\n")
                fh.writelines(lines)
        except OSError as exc:
            logger.warning(f"Cannot write memory log: {exc}")

    def _log_days(self) -> list[date]:
        folder = self._root / LOG_DIR
        if not folder.is_dir():
            return []
        days = []
        for path in folder.glob("*.md"):
            try:
                days.append(date.fromisoformat(path.stem))
            except ValueError:
                continue
        return sorted(days)

    def _latest_log_tail(self) -> tuple[date | None, list[str]]:
        days = self._log_days()
        if not days:
            return None, []
        day = days[-1]
        text = self._log_path(day).read_text(encoding="utf-8")
        lines = [ln.strip() for ln in text.splitlines() if _LOG_LINE_RE.match(ln.strip())]
        return day, lines[-RECENT_LINES:]

    def _prune_old_logs(self) -> None:
        cutoff = self._now().date() - timedelta(days=LOG_KEEP_DAYS)
        for day in self._log_days():
            if day < cutoff:
                self._log_path(day).unlink(missing_ok=True)

    # ------------------------------------------------------------------ prompt
    def prompt_block(self) -> str:
        """Text injected into the chat prompt; empty when disabled or nothing known."""
        if not self.enabled:
            return ""
        parts = []
        facts = self.facts()
        if facts:
            parts.append(
                "[Doro 記得的事（關於使用者，之前聊天記下的；自然地用，不要逐條背出來）]\n"
                + "\n".join(f"- {f}" for f in facts)
            )
        if self._earlier:
            today = self._now().date()
            when = "今天稍早" if self._earlier_day == today else str(self._earlier_day)
            parts.append(f"[上次聊天的最後幾句（{when}）]\n" + "\n".join(self._earlier))
        return "\n\n".join(parts)

    # ------------------------------------------------------------------ reset
    def clear_all(self) -> None:
        """Forget everything: facts and every daily log."""
        self.facts_path.unlink(missing_ok=True)
        for day in self._log_days():
            self._log_path(day).unlink(missing_ok=True)
        self._earlier = []
        self._earlier_day = None

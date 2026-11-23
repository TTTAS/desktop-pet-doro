"""MemoryStore: plain local files, deduped facts, daily logs, prompt block."""

from datetime import datetime, timedelta, timezone

from doro_app.core.memory.store import LOG_KEEP_DAYS, MAX_FACTS, RECENT_LINES, MemoryStore

NOW = datetime(2026, 11, 23, 21, 5, tzinfo=timezone.utc)


def make(tmp_path, *, enabled=True, now=NOW):
    return MemoryStore(tmp_path / "memory", enabled=lambda: enabled, now=lambda: now)


def test_remember_dedupes_and_survives_restart(tmp_path):
    store = make(tmp_path)
    assert store.remember(["使用者叫小安", "使用者怕辣。"])
    assert not store.remember(["使用者叫小安。", " 使用者  怕辣 "])  # same facts
    assert make(tmp_path).facts() == ["使用者叫小安", "使用者怕辣。"]
    text = store.facts_path.read_text(encoding="utf-8")
    assert "- 使用者叫小安\n" in text  # human-editable Markdown bullets


def test_forget_removes_matching_fact_and_keeps_others(tmp_path):
    store = make(tmp_path)
    store.remember(["使用者叫小安", "使用者在準備期末考"])
    assert store.remember(["使用者考完試了"], forget=["使用者在準備期末考"])
    assert store.facts() == ["使用者叫小安", "使用者考完試了"]


def test_fact_count_and_length_are_capped(tmp_path):
    store = make(tmp_path)
    store.remember([f"事情{i}" for i in range(MAX_FACTS + 10)])
    facts = store.facts()
    assert len(facts) == MAX_FACTS
    assert facts[-1] == f"事情{MAX_FACTS + 9}"  # oldest dropped first
    store.remember(["長" * 500])
    assert len(store.facts()[-1]) == 80


def test_disabled_store_neither_writes_nor_prompts(tmp_path):
    store = make(tmp_path, enabled=False)
    assert not store.remember(["使用者叫小安"])
    store.log_exchange("嗨", "嗨嗨")
    assert not (tmp_path / "memory").exists()
    assert store.prompt_block() == ""


def test_prompt_block_has_facts_and_last_session_tail(tmp_path):
    yesterday = NOW - timedelta(days=1)
    earlier = make(tmp_path, now=yesterday)
    for i in range(RECENT_LINES):
        earlier.log_exchange(f"第{i}句", f"回{i}")
    earlier.remember(["使用者叫小安"])

    store = make(tmp_path)  # next day's start-up
    block = store.prompt_block()
    assert "- 使用者叫小安" in block
    assert "2026-11-22" in block
    assert f"Doro：回{RECENT_LINES - 1}" in block
    assert "第0句" not in block  # only the last few lines
    store.log_exchange("今天的話", "今天的回答")
    assert "今天的話" not in store.prompt_block()  # this session is in chat history already


def test_old_logs_are_pruned_and_clear_all_wipes_everything(tmp_path):
    old = make(tmp_path, now=NOW - timedelta(days=LOG_KEEP_DAYS + 2))
    old.log_exchange("很久以前", "嗯")
    recent = make(tmp_path, now=NOW - timedelta(days=1))
    recent.log_exchange("昨天", "嗯")
    recent.remember(["使用者叫小安"])
    store = make(tmp_path)
    logs = sorted(p.name for p in (tmp_path / "memory" / "log").iterdir())
    assert logs == ["2026-11-22.md"]
    store.clear_all()
    assert store.facts() == []
    assert list((tmp_path / "memory" / "log").iterdir()) == []
    assert store.prompt_block() == ""


def test_set_facts_from_dialog_text(tmp_path):
    store = make(tmp_path)
    kept = store.set_facts(["- 使用者叫小安", "", "• 使用者喜歡貓", "使用者叫小安"])
    assert kept == ["使用者叫小安", "使用者喜歡貓"]
    assert store.facts() == kept

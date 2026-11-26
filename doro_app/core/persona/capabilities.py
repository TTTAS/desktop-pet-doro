"""「Doro 現在會的事」: generated from live settings, never hand-written.

OpenClaw's ``TOOLS.md`` tells the agent what it can do. For Doro that depends
on switches the user flips at runtime (screen reading, mouse, web operation,
memory, check-ins), so the list is rebuilt every turn. It keeps her from
offering what is switched off and lets her answer 「你會做什麼？」 truthfully.
How each tool is used stays in the chat task text (ADR 0005).
"""

from __future__ import annotations


def describe_capabilities(config) -> str:
    """One short block for the chat prompt, from a ``ConfigManager``-like object."""
    automation = config.automation
    chat = config.chat
    ui = config.ui
    on: list[str] = [
        "聊天、換表情姿勢、在桌面上走來走去",
        "讀使用者給的網址、上網搜尋查資料（唯讀）",
        "使用者交代時間時設提醒，時間到會說",
    ]
    off: list[str] = []
    (on if chat.memory_enabled else off).append("記得使用者說過的事（跨天）")
    (on if automation.a11y_enabled else off).append("看使用者目前視窗的畫面元件")
    (on if automation.mouse_enabled else off).append("走過去幫忙點一下滑鼠")
    (on if automation.web_operation_enabled else off).append(
        "在網站上實際操作（加購物車、填表；送出前會先問）"
    )
    if ui.heartbeat_minutes > 0 and not ui.quiet_companion:
        on.append(f"大約每 {ui.heartbeat_minutes} 分鐘看看要不要主動關心一句")
    lines = ["[Doro 現在會的事]"] + [f"- {item}" for item in on]
    if off:
        lines.append("[目前關著的（使用者要的話，請他從右鍵選單打開；不要假裝做得到）]")
        lines += [f"- {item}" for item in off]
    return "\n".join(lines)

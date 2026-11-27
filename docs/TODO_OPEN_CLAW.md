# TODO：把 OpenClaw 讓 agent「活」的機制內化進 Doro

> 決策背景：評估過「把 OpenClaw（Node.js agent gateway）接進 Doro」，
> 否決了當依賴的做法（語言隔閡、雙大腦、要多養一個常駐服務、權限風險）。
> 改採：**把它那幾個讓 agent 活起來的機制，用 Python 內化進 Doro**，
> 保留既有安全閘與測試。相關評估：`docs/`（OpenClaw 可行性分析那次對話）。
>
> 狀態：② 持久記憶（2026-11-23，[ADR 0006](adr/0006-local-memory.md)）、③ 自主心跳（2026-11-24，[ADR 0007](adr/0007-heartbeat.md)）、④ 人格分檔（2026-11-26，[ADR 0008](adr/0008-persona-files.md)）與 ① 多步迴圈的唯讀版（2026-11-27，[ADR 0009](adr/0009-research-loop.md)）已完成第一版。

## 四根柱子（依「活靈活現 / 投入」CP 值）

### ② 持久記憶（檔案式）— ✅ 第一版完成
- 已做：`core/memory/store.py`、聊天 `remember`／`forget` 欄位、右鍵「記憶…」對話框；細節見 ADR 0006。
- 之後可加：心跳（③）要用的「交代的事／目標」清單，可放同一資料夾的另一個檔案。
- OpenClaw：`MEMORY.md` + 每日 log，純 Markdown/YAML，跨 session 記得使用者。
- Doro 現況：關掉重開基本不記得你。
- 要做：一個本機記憶層（她認識的你、今天發生的事）。純本機檔案、零資安面。
- 為什麼先做：體感升級最大、風險最低，而且 ① 和 ③ 都要靠它當地基
  （迴圈要記中間結果、心跳要記目標）。

### ① 真正的 agent 迴圈（多步）— ✅ 唯讀版完成
- 已做：聊天工具 `research` → 每步 read／search／answer 的工具決策迴圈，網址來源與內網檢查、5 步上限、只收「停」、提示詞不含私人資料。細節見 ADR 0009。
- 刻意沒做：迴圈裡的網站操作或桌面點擊（仍走 operate／click 的確認流程）；之後若要讓迴圈推進「交代的事」，先另寫 ADR。
- OpenClaw：模型 → 執行工具 → 結果餵回 → 重複到任務完成。
- Doro 現況：基本單輪；`_auto_read_used` 一輪只自動讀一次。
- 要做：在 Python 裡寫受控的多步迴圈，跑在**既有執行器 + 安全閘**之上
  （web operator / pynput / 狀態 / 移動）。
- ⚠️ 代價：能讀網頁 / 點擊的多步迴圈一樣會被 prompt injection 打到。
  **安全閘要跟迴圈一起長，不能事後補。** 守門的是自家 code，改得動、測得到。

### ③ 自主心跳 — ✅ 第一版完成
- 已做：聊天設提醒（`remind`／`cancel_remind`）、到點不呼叫模型直接說、安靜也提醒；每 `heartbeat_minutes` 依記憶與提醒做開口判斷的主動關心。細節見 ADR 0007。
- 之後可加：「交代的事」清單（不只定時提醒），閒下來時主動推進；需要先有 ① 的迴圈與安全閘。
- OpenClaw：heartbeat 讀 `HEARTBEAT.md` 清單，決定要不要主動找你；也吃 cron/webhook。
- Doro 現況：**已有 `idle_behavior_manager`** 這個雛形（閒置會自己講話 / 走動）。
- 要做：把「隨機閒置行為」升級成「有目標 / 清單」的行為——閒下來能推進交代的事、
  或依時間主動做點什麼。先決定「只在前景 / 有人時跑」還是要處理無人情境。

### ④ 結構化人格 + 上下文組裝 — ✅ 第一版完成
- 已做：`~/.doro/persona/` 的 soul／voice／feelings／idle_lines，首次從 dia_prompt.txt 拆分；每輪固定順序組裝；「Doro 現在會的事」依設定自動產生；分頁編輯對話框。細節見 ADR 0008。
- OpenClaw：每輪把 `SOUL.md`（她是誰）/ `TOOLS.md`（她會什麼）/ `MEMORY.md`（她記得什麼）
  組進上下文。
- Doro 現況：`dia_prompt.txt` / `companion.txt` 比較散。
- 要做：人格 / 能力 / 記憶分檔、每輪穩定組裝進提示詞 → 人格一致。

## 建議起手順序
② 記憶（地基）→ ③ 心跳（借用 idle_behavior_manager）→ ① agent 迴圈（含安全閘）→ ④ 人格組裝。

## 備忘
- 之前也提過「讓 Doro 自己當 MCP server，把能力開給別的 AI（如 Claude 桌面）用」——更後面的項目。
- 開工前先開 grill / 設計討論，把該柱子的規格釘死再寫（跟 VERIFY 那次同一套流程）。

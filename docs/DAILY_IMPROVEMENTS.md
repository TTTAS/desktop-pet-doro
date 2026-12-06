# Doro 自動改進紀錄

此檔記錄已完成的改進及接續入口；目前行為仍以原始碼與測試為準。

## 2026-11-25（台北時間）：避免設定保存失敗破壞舊資料

- 工作位置：`/workspace/desktop-pet-doro`，起始版本 `ea535a3`。本次開始時工作樹乾淨；同環境的 `doro-exp-` 也是相同版本，本次只修改此專案。
- 問題：`StateRepository`、`MoveStateRepository` 與 `TransitionRepository` 直接覆寫 JSON。寫入中途失敗時，原本的自訂姿勢、移動或轉場定義可能變成截斷的檔案。
- 改進：在目標目錄建立獨立暫存檔，完成 UTF-8 寫入、flush、fsync 並關閉檔案後，再以 `os.replace` 替換目標。失敗仍透過既有 `ConfigSaveError` 回報，並清除暫存檔。保留空集合刪檔與既有 JSON 格式。
- 參考：[Qt QSaveFile](https://doc.qt.io/qt-6/qsavefile.html) 的先暫存再提交方式，以及 [python-atomicwrites](https://github.com/untitaker/python-atomicwrites) 的同檔案系統替換與寫入同步。採 Python 標準函式庫，避免讓資料層新增 Qt 相依。
- 驗證：新增 21 個案例，涵蓋三種 repository 的中文資料往返、替換、空集合，以及首次／覆寫保存遇到部分寫入、fsync、replace 失敗時的資料保護、暫存清理與恢復重試。狀態管理與狀態生命週期整合測試共 **251 passed**。
- 檢查：Black 26.3.1、Ruff 0.16.8 與 `scripts/repo_map.py --check` 通過。未新增公開介面，repo 地圖無需變動。
- 邊界：本次驗證在 Linux 執行，未實機驗證 Windows。此改動保護單一檔案的提交，不提供多檔交易或多程序寫入協調；未同步父目錄，因此不宣稱涵蓋所有斷電情況。程序遭強制終止時可能留下隱藏暫存檔。

### 驗證重跑

環境套件位於 `/workspace/.doro-test-venv`。以下 runner 將 log 寫入工作區，避免改動使用者設定：

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/state tests/integration/test_state_lifecycle.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/repository.py tests/core/state/test_atomic_persistence.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/repository.py tests/core/state/test_atomic_persistence.py
python scripts/repo_map.py --check
```

### 下一次候選

1. 檢查 `doro_app/core/action/repository.py` 的動作設定保存；仍有直接覆寫 JSON 的入口。若擴大使用，考慮將原子保存抽成共用工具並同步 repo 地圖。
2. 檢查使用者編輯姿勢後遇到保存失敗時，介面是否清楚顯示失敗並允許重試。
3. 在 Windows 驗證檔案被占用時的失敗回報與重試流程。

## 2026-11-25（台北時間，第二輪）：動作設定保存與失敗回復

- 起始版本：`068dfb0`，工作樹乾淨；接續上一輪的動作設定保存候選。
- 問題：`ActionRepository.save()` 仍直接覆寫 `actions.json`；`update_gif_id()` 即使回報失敗，記憶體內仍保留新綁定，之後儲存其他動作也會連帶寫入先前失敗的修改。
- 改進：將上一輪原子保存抽為 `doro_app/utils/atomic_file.py` 的 `write_text_atomically()`，原本三種 state repository 與動作設定共用。動作綁定保存失敗時回復原 entry，保留既有 `False` 回傳契約；成功時才保留新值。
- 研究：重新查閱 [Qt QSaveFile](https://doc.qt.io/qt-6/qsavefile.html) 的提交／失敗捨棄流程與 [python-atomicwrites](https://github.com/untitaker/python-atomicwrites) 的標準函式庫建議，沿用同目錄暫存與成功替換，未新增套件。
- 驗證：新增 12 個測試案例，修改前全部失敗，修改後通過；涵蓋兩種 click 綁定更新／清除失敗的回復、後續其他設定保存不洩漏失敗修改，以及首次保存／覆寫時建立暫存檔、部分寫入、fsync、replace 失敗後的保護與重試。相關狀態、動作、狀態生命週期與被點擊動畫測試共 **325 passed**。
- 檢查：Black 26.3.1、Ruff 0.16.8、`git diff --check` 與 repo 地圖檢查通過；新增共用模組的入口、測試與生成地圖已同步。
- 邊界：只保護 JSON 與 repository 記憶體的綁定值；GIF 素材複製／刪除與多個設定檔之間仍非交易，Windows 實機驗證仍待完成。

### 第二輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/action tests/core/state tests/integration/test_state_lifecycle.py tests/ui/components/test_pet_click_animation.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/utils/atomic_file.py doro_app/core/state/repository.py doro_app/core/action/repository.py tests/core/action/test_repository.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/utils/atomic_file.py doro_app/core/state/repository.py doro_app/core/action/repository.py tests/core/action/test_repository.py
python scripts/repo_map.py --check
```

### 更新後的下一次候選

1. 檢查 `ActionService` 的素材新增／移除與設定保存的先後次序，避免設定失敗後素材已被替換或刪除；需以故障測試界定可回復範圍。
2. 檢查姿勢編輯介面的保存失敗提示與重試流程。
3. 在 Windows 實機驗證檔案占用時的失敗回報與重試。

## 2026-11-26（台北時間）：素材匯入失敗不留下破損動畫

- 起始版本：`b584cd4`，工作樹乾淨。從動作素材保存流程追查到共用的 `GifRepository.add_gif()`。
- 問題：原流程先遷移單檔素材再直接複製新動畫；複製失敗會留下可被隨機播放選中的半成品，舊綁定路徑也可能失效。選取目前的單檔素材作為匯入來源時，來源會被提早搬走而造成必然失敗。
- 改進：先將來源完整複製至同目錄 `.tmp` 檔，關閉暫存檔後才遷移原素材、以 rename 替換新檔。複製失敗清理暫存；新檔發布失敗嘗試還原原路徑。若還原亦被鎖定，保留遷移後的原始素材並在 `GifStorageError` 提供位置。建立目錄失敗也納入既有錯誤契約。
- 參考：[rsync 官方手冊](https://download.samba.org/pub/rsync/rsync.1.html) 的暫存後移入目的位置策略；採用同檔案系統暫存，避免讓未完成的檔案進入播放素材池。
- 驗證：新增 11 個案例，包括 GIF／APNG／WebP 原檔作為匯入來源、空／單檔／多檔圖庫的部分複製失敗、遷移與發布失敗、還原再次失敗的原檔保留，以及兩種 click 動作在失敗後的播放、設定重載與重試。最先新增的 8 個回歸案例在修改前全數失敗；修正後共 **354 passed**。
- 檢查：Black 26.3.1、Ruff 0.16.8、`git diff --check` 與 repo 地圖檢查通過；公開介面與功能入口未變。
- 邊界：本次處理素材複製／遷移的 I/O 失敗；成功匯入後才發生 JSON 保存失敗、刪除素材的回復及多檔交易仍待後續處理。未提供程序強制中止／斷電的交易保證，也未完成 Windows 實機驗證。清理失敗的 `.tmp` 會記錄警告且不會被選作動畫。

### 本輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/state tests/core/action tests/integration/test_state_lifecycle.py tests/ui/components/test_pet_click_animation.py tests/ui/dialogs/test_action_galleries.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/repository.py tests/core/state/test_multi_gif.py tests/ui/dialogs/test_action_galleries.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/repository.py tests/core/state/test_multi_gif.py tests/ui/dialogs/test_action_galleries.py
python scripts/repo_map.py --check
```

### 接續候選

1. `ActionService.remove_action_gif()` 目前先刪素材再同步設定；設計先暫存待刪素材、保存成功再清除的流程，並驗證失敗回復。
2. `ActionService.add_action_gif()` 成功複製後若設定保存失敗，應檢查如何回復素材池與狀態綁定的一致性。
3. Windows 檔案占用與圖庫錯誤提示的實機驗證。

## 2026-11-26（台北時間，第二輪）：動作刪除失敗保留原始素材

- 起始版本：`a5e4d5f`，工作樹乾淨；接續上一輪的動作素材刪除候選。
- 問題：`remove_action_gif()` 先刪檔再保存綁定，設定失敗會讓舊綁定指向已消失的動畫。另發現 `StateService.update_state()` 忽略保存結果，即使寫入失敗仍回報成功並發出更新事件。
- 改進：從已列出的素材選取精確檔名，先將自有素材移至同目錄 `.pending-delete` 檔，所有綁定保存成功後才清除。保存失敗則回復原檔；共用素材僅解除綁定。同步 click 顯示狀態失敗時補償先前更新的動作／顯示綁定。`update_state()` 保存失敗時還原記憶體、回傳 False，且不發出成功事件。
- 參考：[SQLite Atomic Commit](https://www.sqlite.org/atomiccommit.html) 的保留原始資料供回復、成功後再清理的設計原則；此處只借用回復流程，未引入 SQLite，也不宣稱具備其斷電恢復保證。
- 驗證：新增 15 個案例，涵蓋兩種 click 動作的單檔／最後一張／多檔／共享素材、兩個顯示狀態保存失敗、失敗狀態更新不發成功事件、暫存／還原／清理遭鎖定、拒絕未列出的相對路徑。最初 11 個案例中有 9 個在修正前失敗；修正後相關狀態、動作、圖庫與整合測試共 **369 passed**。
- 檢查：Black 26.3.1、Ruff 0.16.8、`git diff --check` 與 repo 地圖檢查通過；功能說明與生成地圖同步更新。
- 失敗邊界：若還原檔案亦失敗，原始資料留在暫存位置並透過 `GifStorageError` 回報位置；成功提交後清理失敗則只保留不會播放的暫存檔並記錄警告。連續故障可能使綁定補償保存也失敗，此時會記錄錯誤；原始素材仍會嘗試還原。此流程不是跨檔原子交易，尚未提供啟動時恢復、整批刪除交易或 Windows 實機驗證。

### 本輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/state tests/core/action tests/integration/test_state_lifecycle.py tests/ui/components/test_pet_click_animation.py tests/ui/dialogs/test_action_galleries.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/action/service.py doro_app/core/state/service.py tests/core/state/test_service.py tests/ui/dialogs/test_action_galleries.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/action/service.py doro_app/core/state/service.py tests/core/state/test_service.py tests/ui/dialogs/test_action_galleries.py
python scripts/repo_map.py --check
```

### 接續候選（第四輪）

1. 素材新增完成但設定保存失敗時，回復新素材與舊單檔遷移；目前只補償綁定，素材池仍可能保留新增項目。
2. `StateService.update_visual_config()` 仍忽略保存結果；檢查姿勢設定介面的保存失敗提示與重試。
3. Windows 檔案占用實測與殘留 `.pending-delete` 素材的復原機制。

## 2026-11-26（台北時間，第五輪）：訊息面板保存失敗可辨識、可重試

- 起始版本：`9afec82`，工作樹乾淨。本輪開始時環境一度回報 unavailable，隨後恢復；Cloud Environment 狀態確認為同一實例 running／connected，既有本機提交與測試環境完整保留。
- 選題：接續第四輪候選中的視覺設定錯誤回報。`update_visual_config()` 仍忽略保存失敗，導致訊息面板開關在寫入失敗時照樣切換；另一個 `update_state_visual()` 雖拋出保存錯誤，卻留下未保存的記憶體變更。
- 改進：布林介面共用已有回復邏輯的 `update_state()`；舊版回傳 State 的介面在保存錯誤時還原原值並維持拋出 `ConfigSaveError` 的契約。失敗時不發成功事件。應用層保留訊息面板原顯示方式，提示使用者檢查儲存空間、寫入權限並從選單重試，成功操作不新增提示。
- 參考：[KDE HIG：Communicating status changes](https://develop.kde.org/hig/components/assistance/message/) 建議避免無聲失敗，使用一般語言說明問題與可採取的下一步；沿用專案的 Qt 錯誤提示元件。
- 驗證：新增 4 個案例，修正前全數失敗；涵蓋兩個視覺更新入口的回復與事件抑制，以及顯示／隱藏兩種方向的應用層保存失敗、磁碟原值、提示與成功重試。相關狀態、動作、圖庫、生命週期及完整應用接線測試共 **374 passed**。
- 檢查：Black 26.3.1、Ruff 0.16.8、`git diff --check` 及 repo 地圖檢查通過。未改公開簽名與來源模組，不需重建地圖。
- 邊界：UI 測試在 Linux offscreen 執行，錯誤提示使用攔截方式驗證文字與父視窗，未做 Windows 實機視覺驗證。本次處理保存失敗，不變更內建／受保護狀態的持久化規則。

### 第五輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/state tests/core/action tests/integration/test_state_lifecycle.py tests/ui/components/test_pet_click_animation.py tests/ui/dialogs/test_action_galleries.py tests/ui/test_bubble_save_failure.py tests/ui/test_companion_app.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/service.py doro_app/app.py tests/core/state/test_service.py tests/ui/test_bubble_save_failure.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/service.py doro_app/app.py tests/core/state/test_service.py tests/ui/test_bubble_save_failure.py
python scripts/repo_map.py --check
```

### 接續候選（第五輪）

1. 完成素材新增成功但 JSON 保存失敗時的新素材清理、舊單檔遷移回復；此項仍未完成。
2. 驗證內建姿勢的視覺偏好是否應跨啟動保留；目前保存自訂姿勢時會排除受保護狀態。
3. Windows 檔案占用實測與殘留 `.pending-delete` 素材的復原機制。

## 2026-11-27（台北時間，第六輪）：新增素材後保存失敗可回復

- 起始版本：`636b745`，工作樹乾淨。環境從 unavailable 恢復後，已確認相同實例 running／connected。
- 問題：動作素材新增或由單檔遷移到圖庫後，若 `actions.json` 或 click 顯示狀態保存失敗，程式仍保留新增素材、舊單檔也不會移回原路徑；先複製共用素材再匯入新檔時，第二次複製失敗也會留下第一份複本。
- 改進：新增 `GifRepository.stage_gif_import()` context manager，記錄本次發布與遷移的檔案；呼叫端確認保存成功才 commit，否則清理本次新增檔案並還原舊單檔。既有 `add_gif()` 包裝此入口並自動確認，維持原 API。`ActionService.add_action_gif()` 以 `ExitStack` 管理一至兩次匯入，失敗時依相反順序回復，共用素材原檔不動。
- 參考：[Python contextlib 的 ExitStack 與清理註冊範例](https://docs.python.org/3/library/contextlib.html#replacing-any-use-of-try-finally-and-flag-variables)，採用 context manager 控制成功確認與失敗清理，未增加相依套件。
- 驗證：新增 16 個案例，最初 12 個整合回歸案例在修改前全數失敗。覆蓋兩種 click 動作的空／單檔／多檔／共用素材、兩個顯示狀態保存失敗、第二次複製失敗、呼叫端例外，以及刪除新檔／還原舊檔失敗時仍嘗試另一個回復步驟。相關測試共 **387 passed**。
- 檢查：Black 26.3.1、Ruff 0.16.8、`git diff --check` 與 repo 地圖檢查通過；新介面與職責已同步更新地圖及 `areas.json`。
- 邊界：回復是同一程序內同步執行，非跨檔原子交易、斷電恢復或多程序協調。若新檔刪除遭鎖定，完整的新動畫仍可能留在素材池；舊檔還原仍會繼續嘗試，錯誤記錄包含殘留位置。若綁定補償寫入也持續失敗，仍可能需人工修復設定。本次不擴及 `bind_click_gif()` 的舊式單檔覆寫與其他 StateService 素材入口，Windows 實機驗證仍待完成。

### 第六輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/state tests/core/action tests/integration/test_state_lifecycle.py tests/ui/dialogs/test_action_galleries.py tests/ui/components/test_pet_click_animation.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/repository.py doro_app/core/action/service.py tests/core/state/test_multi_gif.py tests/ui/dialogs/test_action_galleries.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/repository.py doro_app/core/action/service.py tests/core/state/test_multi_gif.py tests/ui/dialogs/test_action_galleries.py
python scripts/repo_map.py --check
```

### 接續候選（第六輪）

1. 檢查內建姿勢的視覺偏好跨啟動保存，尤其訊息面板開關；目前受保護狀態會被排除保存。
2. 將相同的可回復匯入入口用於 StateService 素材新增，並檢查舊式單檔覆寫是否需要備份。
3. Windows 檔案占用實測與殘留暫存素材的可見復原流程。

## 2026-11-27（台北時間 20:00 排程，第七輪）：內建姿勢保留視覺偏好

- 起始版本：`0f6c019`，工作樹乾淨。接續第六輪第一項：待機、走路、點擊等受保護姿勢在修改視覺偏好時雖回報成功，卻被設定儲存邏輯排除，重開後訊息面板開關及透明度等偏好遺失。
- 改進：沿用 `states.json` 的原子保存，在各內建姿勢項目以 `_builtin_visual: true` 標記並只保存不同於預設值的視覺欄位；不保存其名稱、GIF 綁定或保護／隱藏身分。啟動時先建立內建姿勢，再套用偏好；動作系統稍後建立的隱藏姿勢也會取得偏好。自訂姿勢維持原格式。
- 延後註冊的動作偏好由 repository 保留，避免啟動途中其他保存操作將其清掉。恢復預設值會移除該覆寫；刪除最後一個自訂姿勢不會刪掉內建偏好。保存失敗時不更新 repository 快取，沿用服務層原有的記憶體回復。
- 參考：[VS Code 的 Settings precedence](https://code.visualstudio.com/docs/configure/settings#settings-precedence)：使用者設定覆寫預設設定。本輪採用同樣的分層概念，讓內建身分繼續由程式建立、只持久化使用者視覺差異。
- 驗證：新增 10 個案例，最初 7 個案例中 6 個在修改前失敗、舊格式相容案例通過。涵蓋四種內建姿勢跨啟動、自訂姿勢刪除與重設、保存／刪檔失敗後回復及重試、延後動作註冊、預設 GIF、由 movements.json 建立的移動姿勢及保護／隱藏屬性。相關狀態、動作、圖庫、生命週期及完整應用接線測試共 **400 passed**。
- 檢查：Black 26.3.1、Ruff 0.16.8、`git diff --check` 與 repo 地圖檢查通過；新增的 `get_builtin_visuals()` 公開介面及職責已同步地圖。
- 邊界：此輪保存的是視覺設定，不擴及內建姿勢的名稱與 GIF 持久化規則；既有遺失的偏好需重新設定一次。新格式可讀取舊自訂姿勢檔，但未實作降版遷移；舊版程式不認得覆寫標記。測試在 Linux offscreen 執行，Windows 實機驗證仍待完成。

### 第七輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/state tests/core/action tests/integration/test_state_lifecycle.py tests/ui/dialogs/test_action_galleries.py tests/ui/components/test_pet_click_animation.py tests/ui/test_bubble_save_failure.py tests/ui/test_companion_app.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/repository.py doro_app/core/state/service.py tests/conftest.py tests/core/state/test_builtin_visual_persistence.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/repository.py doro_app/core/state/service.py tests/conftest.py tests/core/state/test_builtin_visual_persistence.py
python scripts/repo_map.py --check
```

### 接續候選（第七輪）

1. 將可回復匯入用於 StateService 素材新增；檢查舊式單檔覆寫是否需要備份。
2. Windows 檔案占用實測與殘留暫存素材的可見復原流程。
3. 檢查視覺設定其他操作入口，是否仍有錯誤未回報或取消後殘留變更的流程。

## 2026-11-28（台北時間，第八輪）：姿勢素材匯入失敗可回復並提示

- 起始版本：`4fd42dd`，工作樹乾淨，前次本機提交完整保留。接續第七輪第一項：`StateService.add_gif()` 匯入後若設定保存失敗，新動畫與錯誤綁定仍留在記憶體／素材池，舊單檔也已移走；複製共用或走路素材後第二次匯入失敗，則留下第一次複本。
- 改進：沿用 `GifRepository.stage_gif_import()` 與 `ExitStack`，將既有共用動畫複製及新動畫匯入視為同一次可回復操作。綁定保存成功才確認所有匯入；保存失敗先恢復原 State，再依相反順序清除新增檔、還原舊單檔。共用原檔保持完整。沿用既有錯誤契約：素材錯誤回傳 False，設定錯誤拋出 `ConfigSaveError`。
- 使用者流程：姿勢管理視窗原先忽略 False、也未攔截設定錯誤；現在接上既有 `apply_gallery_changes()`，列出未成功的檔案，重新載入卡片預覽，允許重試，並保留取消時的預覽清理。
- 參考：[Django #31201：交易回復後上傳檔案仍殘留](https://code.djangoproject.com/ticket/31201)、[Django #6456：回復交易後檔案遭刪除造成資料遺失](https://code.djangoproject.com/ticket/6456)。這些案例顯示設定／資料交易不會自動保護外部檔案；Doro 採用已知本次匯入清單做同步回復，避免廣泛刪除共用素材。
- 驗證：新增 11 個服務層案例（修改前 8 個失敗、3 個既有複製回復案例通過）及 2 個 Qt 圖庫錯誤提示／預覽／重試案例（接線前皆失敗）。覆蓋空／單檔／多檔／共用／走路素材池、設定保存失敗、部分複製失敗、選原單檔作為來源，以及成功重試。以真實檔案驗證取代一個僅檢查舊委派方法的測試，並調整另一個儲存錯誤 mock 的入口。相關測試共 **412 passed**。
- 檢查：Black、Ruff、`git diff --check` 與 repo 地圖檢查通過；功能職責與地圖已同步。
- 邊界：回復限定單次 `add_gif()`，不是整個圖庫多項增刪的原子交易，也不處理程序中止／斷電。Windows 鎖檔仍可能阻止清理或還原，此時既有 repository 會記錄殘留位置並回報錯誤；尚未做 Windows 實機驗證。`set_gif()` 的單檔覆寫、素材工廠及新增姿勢對話框的完整錯誤提示仍待處理。

### 第八輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/state tests/core/action tests/integration/test_state_lifecycle.py tests/ui/dialogs/test_action_galleries.py tests/ui/components/test_pet_click_animation.py tests/ui/test_bubble_save_failure.py tests/ui/test_companion_app.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/service.py doro_app/ui/dialogs/state/manager_dialog.py tests/core/state/test_gif_import_rollback.py tests/core/state/test_gif_operations.py tests/core/state/test_multi_gif.py tests/ui/dialogs/test_action_galleries.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/service.py doro_app/ui/dialogs/state/manager_dialog.py tests/core/state/test_gif_import_rollback.py tests/core/state/test_gif_operations.py tests/core/state/test_multi_gif.py tests/ui/dialogs/test_action_galleries.py
python scripts/repo_map.py --check
```

### 接續候選（第八輪）

1. `set_gif()` 與 `store_gif()` 舊式單檔覆寫需備份／暫存；設定失敗時原檔目前無法還原。
2. 素材工廠 `_import_selected()` 只捕捉 OSError／ValueError，未處理 ConfigSaveError；新增姿勢多檔匯入也忽略 False。補上可辨識的部分成功與重試流程。
3. Windows 檔案占用實測與殘留暫存素材的可見復原流程。

## 2026-11-28（台北時間，第九輪）：單張動畫替換保護原檔

- 起始版本：`592ced3`，工作樹乾淨。接續第八輪第一項：`GifRepository.store_gif()` 直接複製到正式檔，部分複製失敗會破壞原動畫；`StateService.set_gif()` 在設定保存失敗時也留下已替換的素材與記憶體綁定。
- 改進：新增 `stage_gif_replacement()`，先在相同目錄完整複製新動畫，再備份現有原檔，最後以 replace 發布。呼叫端未確認或拋出例外時，還原備份；原本沒有檔案則移除新增檔。若還原被鎖定阻擋，保留備份並記錄完整位置。確認成功後的備份清理若失敗則記錄警告，不把已保存操作誤報成失敗。
- `store_gif()` 包裝新入口並立即確認，維持原 API、檔名及相同來源／目的路徑的行為。`set_gif()` 保留回復能力直到設定寫入完成；保存錯誤時先還原 State，並且不發成功事件。素材錯誤維持 False、設定錯誤維持拋出 `ConfigSaveError`。
- 參考：[Qt QSaveFile](https://doc.qt.io/qt-6/qsavefile.html) 的同目錄暫存與提交後替換設計。採用同樣的完整檔案發布原則，額外保留舊檔直到 Doro 的設定保存完成；核心儲存層仍使用標準函式庫，沒有新增 Qt 相依。
- 驗證：新增 15 個真實檔案案例，最初 8 個中 7 個在修改前失敗；涵蓋有／無原檔、部分複製、發布失敗、備份失敗、四種原綁定（空、原檔、共用檔、來源等於原檔）、保存失敗後事件抑制及成功重試、未確認／例外回復、還原失敗保留備份、成功後清理失敗不影響結果。移除一個被真實檔案案例取代的舊委派 mock 測試；相關測試共 **426 passed**。
- 檢查：Black、Ruff、`git diff --check` 與 repo 地圖檢查通過；新公開介面與功能職責已同步地圖。
- 邊界：這是同步失敗回復，非跨檔案原子交易、斷電復原或多程序協調。複製與備份需要額外磁碟空間；備份／發布失敗時保留原檔。直接呼叫 `store_gif()` 的其他業務流程仍需自行管理後續設定交易，例如 ActionService 舊式綁定。既有多檔素材池優先順序與單檔命名規則未改。Windows 鎖檔僅以故障注入驗證，尚未實機測試。

### 第九輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/state tests/core/action tests/integration/test_state_lifecycle.py tests/ui/dialogs/test_action_galleries.py tests/ui/components/test_pet_click_animation.py tests/ui/test_bubble_save_failure.py tests/ui/test_companion_app.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/repository.py doro_app/core/state/service.py tests/core/state/test_gif_replacement.py tests/core/state/test_gif_operations.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/repository.py doro_app/core/state/service.py tests/core/state/test_gif_replacement.py tests/core/state/test_gif_operations.py
python scripts/repo_map.py --check
```

### 接續候選（第九輪）

1. 素材工廠及新增姿勢對話框的部分匯入失敗提示、保存錯誤處理與重試流程，接續前輪已定位的入口。
2. 檢查 ActionService 舊式單檔綁定能否沿用可回復替換，避免後續綁定設定失敗時素材先被確認。
3. Windows 檔案占用實測，以及 `.replacement-backup`／其他殘留暫存檔的可見復原流程。

## 2026-11-28（台北時間，第十輪）：素材工廠部分匯入失敗可直接重試

- 起始版本：`82140e2`，工作樹乾淨。比較前輪候選後，選擇先完成素材工廠「匯入既有姿勢」的使用者流程：原本未捕捉 ConfigSaveError，會中斷整批匯入；False／OSError 後雖提示失敗，但已成功的輸出仍被選取，再按匯入會產生重複素材。
- 改進：逐檔處理 Doro 領域錯誤、讀寫錯誤與無效輸入，繼續處理後續項目；顯示成功數／總數、失敗檔名及可理解的原因。成功項目取消選取，失敗項目保留選取，直接再按匯入只處理失敗動畫。結果列表保留輸出路徑，tooltip 顯示上次匯入結果；使用者仍可重新選取並匯入其他姿勢。PNG 維持單張輸出的行為。
- 參考：[FileZilla 的 Transfer Queue](https://filezillapro.com/docs/v3/getting-started/what-is-the-transfer-queue/) 與 [Repeat File Transfers](https://filezillapro.com/docs/v3/advanced/repeat-file-transfers/)，借鏡將成功／失敗結果分開、可選取失敗檔案重試的流程；Doro 沿用現有列表，不新增佇列視窗。
- 驗證：新增 7 個案例；第一批 6 個在修改前全數失敗。涵蓋 False、ConfigSaveError、GifStorageError、OSError、ValueError、PNG 過濾、錯誤提示／tooltip、後續檔案繼續匯入、重試不重複及重新選取其他目標。真實檔案案例讓三個動畫中的第二個保存失敗，驗證第一／第三個已保存，重試後素材池恰好三份、設定與記憶體綁定一致。
- 測試環境：原 venv 缺 OpenCV，已在既有測試 venv 安裝 opencv-python-headless 4.14.0.94 與 numpy 2.5.5，未修改專案相依設定。第一輪素材工廠對話框測試 **18 passed**；新增跨姿勢案例後擴大到素材處理、狀態、動作與 UI，結果 **539 passed、3 failed**。三個失敗均為實際 AI 去背測試缺少 rembg（`test_ai_makes_background_transparent`、`test_ai_keeps_subject_opaque`、`test_alpha_matting_produces_soft_edges`），未下載 AI 模型；本輪匯入與全部 19 個素材工廠對話框案例通過。
- 檢查：Black、Ruff、`git diff --check` 與 repo 地圖檢查通過；素材工廠功能職責已同步地圖。
- 邊界：本輪只改「既有姿勢」分支；建立新姿勢仍委派 AddStateDialog，其保存失敗與部分成功流程另待處理。以選取狀態支援本次視窗內重試，非跨重啟去重；明確重新選取成功項目仍可再次匯入。每份素材沿用 StateService 已有回復機制，整批不是原子交易。Windows 實機與實際 AI 去背仍待驗證。

### 第十輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/gif_factory tests/ui/dialogs/test_asset_factory_dialog.py tests/core/state tests/core/action tests/integration/test_state_lifecycle.py tests/ui/dialogs/test_action_galleries.py tests/ui/components/test_pet_click_animation.py tests/ui/test_bubble_save_failure.py tests/ui/test_companion_app.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/ui/dialogs/asset_factory_dialog.py tests/ui/dialogs/test_asset_factory_dialog.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/ui/dialogs/asset_factory_dialog.py tests/ui/dialogs/test_asset_factory_dialog.py
python scripts/repo_map.py --check
```

### 接續候選（第十輪）

1. 新增姿勢對話框在建立／匯入失敗時的結果與重試；StateService.add_state() 保存失敗仍留下記憶體姿勢，需一併處理，避免重試被誤判為重複名稱。
2. ActionService 舊式單檔綁定的可回復替換；Windows 鎖檔與殘留備份復原。
3. 補齊 AI 去背測試依賴與模型後驗證上述三個案例；此項不屬於本輪 UI 匯入修改。

## 2026-11-28（台北時間，第十一輪）：新增姿勢失敗後可接續完成

- 起始版本：`3c2032e`，工作樹乾淨。接續第十輪第一項：新增姿勢保存失敗會留下記憶體項目，重試遭重複名稱擋住；單檔匯入失敗直接關閉對話框，多檔則忽略 False，設定例外也未處理。
- 改進：`StateService.add_state()` 先保存包含新姿勢的候選資料，再加入即時集合及發出通知，避免失敗後出現未保存的姿勢。對話框保留建立失敗時的名稱與選檔，顯示可重試的錯誤。
- 姿勢成功建立後記住正式 key，鎖定名稱與選檔，逐檔保存成功／待重試結果。只有失敗檔案留待下次匯入；整批原先使用多檔素材池時，即使最後只剩一個失敗檔案，也繼續使用新增模式，避免覆寫既有動畫。按鈕改成「重試未完成動畫」與「完成並保留成果」；關閉也會回報已建立的姿勢，訊息明示成功成果會保留。建立前取消則維持取消語意。
- 素材工廠接收 `imported_gif_paths` 與剩餘 `selected_gif_paths`，切換到正式新姿勢並取消已成功輸出的選取；使用者先完成部分成果後，可直接在素材工廠繼續匯入剩餘項目。
- 參考：[PatternFly File Upload 設計](https://pf3.patternfly.org/v3/pattern-library/forms-and-controls/file-upload/) 的逐檔成功／失敗結果與 Retry 操作；沿用 Doro 對話框及標準按鈕，不新增相依套件。
- 驗證：以 10 個實際 Qt／檔案案例取代原本的空白測試，另加 2 個素材工廠回傳結果案例；最初 8 個對話框案例中 6 個在修改前失敗。涵蓋建立保存失敗、輸入保留與重試、單／多檔 False／ConfigSaveError、成功項目不重複、剩一檔仍用素材池、完成／關閉／取消、無動畫建立、重複名稱保護及新姿勢接續匯入。相關狀態、動作、圖庫、素材工廠、陪伴設定與應用接線共 **477 passed**。
- 檢查：Black、Ruff、`git diff --check` 與 repo 地圖檢查通過；公開 reject 覆寫及 UI／素材工廠責任已同步地圖。
- 邊界：此流程保留已成功成果，並非整批原子交易；關閉後剩餘匯入不會自動背景執行。對話框重試期間鎖定原始選檔；若需換檔，可完成後從圖庫重新選擇。建立前原有孤立素材清理行為未交易化。Linux offscreen 驗證通過，Windows 實機仍待驗證；本輪未觸及 AI 去背，也未重跑前輪因缺 rembg 而失敗的實際模型測試。

### 第十一輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/state tests/core/action tests/integration/test_state_lifecycle.py tests/ui/dialogs/state tests/ui/dialogs/test_asset_factory_dialog.py tests/ui/dialogs/test_action_galleries.py tests/ui/components/test_pet_click_animation.py tests/ui/test_bubble_save_failure.py tests/ui/test_companion_app.py tests/ui/test_companion_preferences.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/service.py doro_app/ui/dialogs/state/add_dialog.py doro_app/ui/dialogs/asset_factory_dialog.py tests/ui/dialogs/state/test_add_dialog.py tests/ui/dialogs/test_asset_factory_dialog.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/service.py doro_app/ui/dialogs/state/add_dialog.py doro_app/ui/dialogs/asset_factory_dialog.py tests/ui/dialogs/state/test_add_dialog.py tests/ui/dialogs/test_asset_factory_dialog.py
python scripts/repo_map.py --check
```

### 接續候選（第十一輪）

1. ActionService 舊式單檔綁定改用可回復替換，避免素材先確認、設定隨後失敗。
2. Windows 檔案占用與殘留備份的復原流程；檢查建立姿勢前孤立素材清理的失敗邊界。
3. 補齊 rembg／模型後執行實際 AI 去背驗證；另檢查目前長期未涵蓋的使用者功能，避免持續改進只集中在匯入保存。

## 2026-11-29（台北時間，第十二輪）：舊式點擊動畫綁定可回復

- 起始版本：`d43b590`，工作樹乾淨。接續前輪第一項：`bind_click_gif()`／`bind_pet_click_gif()` 的單檔分支先透過 store_gif 確認素材，再保存 actions.json；保存失敗時雖回傳 False，原動畫已被換掉。桌面點擊另忽略顯示狀態 update_state 的 False，可能錯誤回報成功。
- 改進：兩個舊式單檔入口共用 `_bind_single_action_gif()`，以已有 `stage_gif_replacement()` 保留舊動畫，等動作設定與顯示狀態都成功才 commit。既有 `_sync_action_pool()` 的保存／補償邏輯抽成 `_sync_action_binding()`，讓單檔與多檔入口共用；失敗時還原動作綁定及已變更的顯示狀態。pet_click 維持不修改桌面點擊顯示狀態。
- 桌面點擊的共享失敗動畫會隨舊綁定一起更新；使用者另外指定的 click_failed 素材則保留。共用原始檔、空綁定及來源等於目標原檔的情況都沿用可回復替換處理。
- 參考：[Django transactions 文件](https://docs.djangoproject.com/en/5.2/topics/db/transactions/) 說明交易回復不會自動復原應用程式中的物件欄位。本輪採用顯式快照與補償，讓檔案、持久設定與即時狀態共同回復；未引入 Django 或資料庫交易。
- 驗證：新增 17 個實際檔案案例；第一批 14 個在修正前為 8 failed、6 passed。涵蓋兩種動作、空／自有／共用舊素材、動作設定失敗、複製失敗、兩個顯示狀態的任一保存失敗、重試、重新讀取 actions.json、自訂失敗素材保護，以及選擇原素材本身重新綁定。以這些案例取代 2 個針對舊 store_gif 委派的測試。相關狀態、動作、圖庫、素材工廠及應用接線共 **492 passed**。
- 檢查：Black、Ruff、`git diff --check` 與 repo 地圖檢查通過，功能職責已同步。
- 邊界：同步補償非跨檔案原子交易，也不是斷電復原；若補償寫入本身持續失敗，會記錄錯誤，仍可能需人工修復。此輪只改既有單檔分支，多檔池的整批替換仍逐項新增／移除，`unbind_click_gif()` 的舊式解除綁定也尚未共用補償流程。Windows 實機及先前缺 rembg 的實際 AI 去背測試仍待完成。

### 第十二輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/state tests/core/action tests/integration/test_state_lifecycle.py tests/ui/dialogs/state tests/ui/dialogs/test_asset_factory_dialog.py tests/ui/dialogs/test_action_galleries.py tests/ui/components/test_pet_click_animation.py tests/ui/test_bubble_save_failure.py tests/ui/test_companion_app.py tests/ui/test_companion_preferences.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/action/service.py tests/core/action/test_service.py tests/core/action/test_legacy_binding_rollback.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/action/service.py tests/core/action/test_service.py tests/core/action/test_legacy_binding_rollback.py
python scripts/repo_map.py --check
```

### 接續候選（第十二輪）

1. 檢查另一條主要使用流程（聊天、分頁陪伴或取消操作），選擇可驗證的使用者體驗／可靠性改進，擴大持續改進涵蓋面。
2. 舊式解除綁定與整個多檔素材池替換的部分失敗語意；Windows 鎖檔及備份復原。
3. 補齊 rembg／模型後驗證實際 AI 去背；目前已知三個測試缺少相依套件。

## 2026-11-29（台北時間，第十三輪）：清除聊天不再被晚到回覆補回

- 起始版本：`1840a40`，工作樹乾淨。本輪轉向主要聊天流程，確認 clear_history 原本只清空歷史，沒有使尚在等待的模型請求失效；晚到回覆會重新寫入 assistant 歷史、發出成功訊號並繼續角色表現，而使用者仍被 inflight 擋住無法立即送出新問題。
- 改進：清除歷史後呼叫既有 cancel_inflight，令原請求 ID 失效，沿用回呼中的過期結果檢查。先清空歷史再發取消通知，確保同步監聽取消的程式看到的是已清除的狀態。舊結果、例外與 finished 都不會改掉新請求。
- 同時修正取消識別碼累積：finished 回呼先釋放該 ID 的取消紀錄，再檢查是否過期；先前因 reset 已清掉 current ID，會永遠在清理前返回。
- UI：一般聊天清除後解除等待游標、清除 Thinking 泡泡與本輪答覆旗標；若瀏覽器工作仍在進行，或取消通知已同步啟動新聊天，保留那些工作的顯示狀態。原有確認文案明示會取消正在等待的聊天回覆。
- 參考：[React：Synchronizing with Effects / Fetching data](https://react.dev/learn/synchronizing-with-effects#fetching-data) 建議對不再相關的非同步工作取消請求或忽略結果，避免舊請求更新新狀態。此輪沿用 Doro 的 request ID，未新增框架或網路層。
- 驗證：新增 9 個案例並擴充既有 clear_history 案例；初次針對性執行為 7 failed、1 passed。涵蓋已進 Qt 佇列的舊 result／error／finished、立即啟動新請求、沒有新請求時保持空歷史、取消通知順序、連續取消後識別碼清理、游標／泡泡與其他工作的保護。聊天、模型、分頁陪伴及相關 UI 首輪 **171 passed、1 skipped**；跳過的 bridge 模組缺 websockets，已在既有 venv 補裝符合專案範圍的 websockets 15.0.1，單獨補驗 **5 passed**，合計 **176 個相關測試通過**。
- 檢查：Black、Ruff、`git diff --check` 與 repo 地圖檢查通過，聊天職責已同步地圖。
- 邊界：QRunnable 的底層網路呼叫仍會等待完成／逾時，本輪保證過期結果不再作用，不是硬中止傳輸。清除目前的聊天模型請求，不取消另行執行中的瀏覽器閱讀／查證／操作或分頁陪伴；這些工作晚到結果的清除語意仍待另外設計。未連線實際 LLM，測試以受控 worker 與 Qt 事件佇列驗證；Windows 實機仍待完成。

### 第十三輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/chat tests/core/llm tests/core/presence tests/ui/test_floating_chat.py tests/ui/dialogs/test_chat_settings_dialog.py tests/ui/test_companion_app.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/chat/controller.py doro_app/core/chat/orchestrator.py doro_app/ui/helpers/chat_ui_helper.py tests/core/chat/test_controller.py tests/core/chat/test_orchestrator.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/chat/controller.py doro_app/core/chat/orchestrator.py doro_app/ui/helpers/chat_ui_helper.py tests/core/chat/test_controller.py tests/core/chat/test_orchestrator.py
python scripts/repo_map.py --check
```

### 接續候選（第十三輪）

1. 清除紀錄時瀏覽器閱讀／查證／分頁陪伴的過期結果邊界；避免晚到頁面答案重新進入已清除的聊天。
2. 控制已取消但尚未結束的背景模型工作資源占用；先確認傳輸層能否合作取消，避免不安全地終止執行緒。
3. 延續 Windows 實機、素材整批替換及缺 rembg 的 AI 去背驗證項目。

## 2026-11-29（台北時間，第十四輪）：清除對話後隔離晚到的網頁回覆

- 起始版本：`5a4162a`，工作樹乾淨。接續上一輪，確認讀頁完成仍可能在清除後呼叫 start_request，查證進度更沒有 request ID，會覆蓋新的對話泡泡。
- 候選評估：先修讀頁／查證的過期回覆，因為可以直接重現，且已有請求 ID 可沿用；底層網路合作取消涉及搜尋、瀏覽器與模型多層生命週期，另列後續；分頁陪伴及已排入走路動作的延後台詞也另列後續，避免把不同工作生命週期混在一起。
- 改進：清除時先使當前網頁 request ID 失效、清空待答問題並解除讀頁鎖，再清除聊天。晚到的讀頁成功／錯誤、開站通知與查證結果均由既有 ID 檢查擋掉。查證進度新增 request ID，透過 Qt queued signal 傳回主執行緒後也先比對，防止舊進度或完成後進度覆蓋畫面。
- 保留新工作：先重置舊狀態，再發聊天取消通知，避免同步取消監聽者剛啟動的新讀頁被清掉；仍保留新聊天／網頁工作的忙碌顯示。網站操作維持原有明確取消流程。確認文案補上讀頁與查證回覆。
- 參考：[React：Fetching data](https://react.dev/learn/synchronizing-with-effects#fetching-data) 的忽略過期結果模式，以及 [TanStack Query：Query Cancellation](https://tanstack.com/query/latest/docs/framework/react/guides/query-cancellation) 將取消訊號交給非同步工作消費的設計。本輪採適合現有 Qt 架構的請求 ID 檢查；傳輸中止需由各層合作，未硬殺執行緒或引入新框架。
- 驗證：新增 21 個案例，針對性首次為 **20 failed、1 passed**；修正後連同 orchestrator 測試 **62 passed**。涵蓋已進 Qt 佇列的讀頁成功／錯誤、開站成功／錯誤、查證進度／答案，在沒有新工作、開始新聊天、開始新查證三種狀態下皆不干擾畫面或啟動舊答案；另驗證新查證正常完成、同步取消監聽者開始讀頁、runtime 的進度與結果 ID 契約。聊天、上網、模型、分頁陪伴及相關 UI 合計 **292 passed**。
- 檢查：Black、Ruff、`git diff --check` 與 repo 地圖檢查通過；聊天與上網職責及地圖已更新。
- 邊界：失效的是待回覆的接收資格；舊瀏覽器／搜尋／模型工作仍可能執行到完成或逾時，新網頁工作可能在專屬執行緒佇列等待。未取消網站操作、分頁陪伴或已開始角色動作。測試使用真 Qt 訊號及受控依賴，未連線真實瀏覽器／搜尋／LLM，Windows 實機驗證仍待完成。

### 第十四輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/chat tests/core/web tests/core/llm tests/core/presence tests/ui/test_floating_chat.py tests/ui/dialogs/test_chat_settings_dialog.py tests/ui/test_companion_app.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/chat/orchestrator.py doro_app/core/web/runtime.py doro_app/ui/helpers/chat_ui_helper.py tests/core/chat/test_orchestrator.py tests/core/chat/test_web_history.py tests/core/web/test_runtime.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/chat/orchestrator.py doro_app/core/web/runtime.py doro_app/ui/helpers/chat_ui_helper.py tests/core/chat/test_orchestrator.py tests/core/chat/test_web_history.py tests/core/web/test_runtime.py
python scripts/repo_map.py --check
```

### 接續候選（第十四輪）

1. 清除對話時中斷分頁陪伴舊反應，並評估已開始走路、尚未顯示的角色台詞是否也應隨對話世代失效；保留使用者啟用分享的設定。
2. 搜尋／讀頁／模型工作合作取消與待執行佇列去除過期工作，降低清除後的等待與資源占用。
3. 延續 Windows 實機、素材整批替換及缺 rembg 的 AI 去背驗證項目。

## 2026-11-29（台北時間，第十五輪）：清除後不再補說分頁陪伴與延後台詞

- 起始版本：`43db293`，工作樹乾淨。接續上一輪的兩個明確缺口：clear_history 沒有通知 PresenceController，舊分頁反應可能在清除後才完成；已接受的頁面答案即使尚在走路，仍會於動作結束時開口。
- 候選評估：優先修正可直接重現的舊台詞與陪伴工作生命週期；取消底層搜尋／模型傳輸及過期瀏覽器佇列留待後續，避免把回覆顯示與工作資源中止混在一起。沿用既有角色表現入口和 ActionDispatcher，沒有取消整條動作佇列。
- 改進：新增對話回覆世代，清除時先遞增，角色延後台詞在真正顯示前比對；舊台詞及 on_present 記憶回呼一起失效。清除通知同步啟動的新回覆取得新世代，仍正常執行。走路及其他已授權動作維持原流程。
- 分頁陪伴：新增 clear_reactions，沿用 interrupt 淘汰執行中／已完成的舊反應，清空上次台詞，消耗目前分頁的待處理事件並記錄去重，防止清除前已排入 Qt 佇列的同頁事件立即重啟舊反應。保留分享設定、連線與目前分頁；新頁面仍可正常回覆，明確詢問目前頁面的入口維持可用。確認文案同步涵蓋尚未顯示的分頁陪伴回覆。
- 參考：[AndroidX AsyncListDiffer](https://android.googlesource.com/platform/frameworks/support/+/androidx-main/recyclerview/recyclerview/src/main/java/androidx/recyclerview/widget/AsyncListDiffer.java) 在排程時計錄 generation，回主執行緒套用前再次比對，過期工作不再更新畫面。此處採相同的世代檢查概念，但僅在清除對話時切換世代，讓正常連續回覆照常顯示。
- 驗證：新增 **9 個案例**，修正前 **7 failed、2 passed**，修正後全數通過。使用真 Qt 訊號、PresenceController 及 ActionDispatcher，受控 worker／走路完成事件；涵蓋 Qt 排隊事件、待處理分頁、未完成模型、已完成但等待中的答案、走路中及動作佇列中的台詞，並驗證新頁面恢復、上次台詞清空、分享設定與連線保留、取消監聽者同步開始的新回覆不受影響。聊天、上網、模型、分頁陪伴、動作與相關 UI 合計 **382 passed**。
- 檢查：Black、Ruff、`git diff --check` 與 repo 地圖檢查通過；聊天／陪伴職責及地圖已更新。
- 邊界：底層模型／瀏覽器工作仍可執行到完成或逾時；本輪不停止走路、桌面點擊或網站操作。分頁去重紀錄仍保留，清除不會自動重播目前分頁；要繼續談目前頁面可明確發問。未連線真實 LLM／瀏覽器，Windows 實機驗證仍待完成。

### 第十五輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/chat tests/core/web tests/core/llm tests/core/presence tests/core/action tests/ui/test_floating_chat.py tests/ui/dialogs/test_chat_settings_dialog.py tests/ui/test_companion_app.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/chat/orchestrator.py doro_app/core/presence/controller.py doro_app/ui/helpers/chat_ui_helper.py tests/core/chat/test_clear_presentations.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/chat/orchestrator.py doro_app/core/presence/controller.py doro_app/ui/helpers/chat_ui_helper.py tests/core/chat/test_clear_presentations.py
python scripts/repo_map.py --check
```

### 接續候選（第十五輪）

1. 搜尋／讀頁／模型工作合作取消，以及過期瀏覽器待執行工作的淘汰，降低清除後的等待與資源占用。
2. 分頁陪伴設定儲存目前仍自行以固定 `.tmp` 寫入；評估是否沿用共用原子保存機制並補齊連線／設定失敗回復測試。
3. 延續 Windows 實機、素材整批替換及缺 rembg 的 AI 去背驗證項目。

## 2026-11-29（台北時間，第十六輪）：清除時淘汰尚未開始的瀏覽器工作

- 起始版本：`f15bcf5`，工作樹乾淨。確認前幾輪僅讓舊回覆失效，WebRuntime 佇列中的舊 callable 仍會開頁、搜尋及呼叫模型；使用者連續清除再問，會讓新請求排在這些已無用的工作後面。
- 候選評估：優先淘汰尚未開始的讀網址、讀目前分頁、開站登入及查證工作，因為能在既有專屬執行緒入口建立明確取消邊界。執行中搜尋／模型／Playwright 呼叫的合作取消涉及各層檢查點，留待後續；不以強制關閉瀏覽器或終止執行緒取代取消。
- 改進：新增 cancel_pending_request；以鎖保護待執行登記，工作執行緒取走登記與 GUI 取消互斥。清除對話先保存舊 request ID 並使回覆失效，再取消該 ID 的排隊工作，最後發聊天取消通知，保留監聽者同步建立的新工作。網站操作仍沿用原有佇列及取消流程。
- 資源與順序：佇列只保留輕量識別資料，取消會釋放真正 callable 及捕捉的模型請求／搜尋 provider，不必等前方工作完成。每次提交有獨立 token，避免重用已取消的 ID 後，新工作被舊佇列位置提早執行。登記在開始前移除，正常完成或拋出例外都不會留下過期登記。
- 參考：[Python concurrent.futures 的取消語意](https://docs.python.org/3/library/concurrent.futures.html#concurrent.futures.Future.cancel) 與 [開始執行前的取消判定](https://docs.python.org/3/library/concurrent.futures.html#concurrent.futures.Future.set_running_or_notify_cancel)：尚未執行的工作可取消，已執行的不強制中斷。Doro 採相同邊界，用既有單一瀏覽器執行緒與待執行登記完成，沒有引入另一個 executor 或更動 Playwright 執行緒歸屬。
- 驗證：新增 **12 個案例**，針對性初次為 **12 failed、21 passed**，修正後 **33 passed**。涵蓋四種工作的取消與新工作接續、重複取消、同步取消監聽者建立新工作、同 ID 重用時的 FIFO 順序、例外後繼續處理、取消後請求閉包可回收。另以真背景執行緒和 Event 控制正在執行的工作，確認取消不影響它或網站操作，工作與 session 清理仍在該執行緒。聊天、上網、模型、分頁陪伴、動作及相關 UI 合計 **394 passed**。
- 檢查：Black、Ruff、`git diff --check` 及 repo 地圖檢查通過，上網職責及地圖已更新。
- 邊界：已被工作執行緒取走的工作仍可能執行至完成或逾時，其晚到回覆由先前的 ID 檢查忽略；新請求仍需等這個執行中工作。取消的輕量佇列項目會在輪到時快速跳過，沒有直接修改 Queue 的內部資料。未連線實際瀏覽器／搜尋／LLM，Windows 實機仍待驗證。

### 第十六輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/chat tests/core/web tests/core/llm tests/core/presence tests/core/action tests/ui/test_floating_chat.py tests/ui/dialogs/test_chat_settings_dialog.py tests/ui/test_companion_app.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/chat/orchestrator.py doro_app/core/web/runtime.py tests/core/chat/test_web_history.py tests/core/web/test_runtime.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/chat/orchestrator.py doro_app/core/web/runtime.py tests/core/chat/test_web_history.py tests/core/web/test_runtime.py
python scripts/repo_map.py --check
```

### 接續候選（第十六輪）

1. 執行中查證在搜尋、開來源頁與模型整理等階段之間合作取消，優先避免清除後繼續進入下一個耗時階段。
2. 分頁陪伴設定改用共用原子保存機制，並補齊連線／設定儲存失敗回復測試。
3. 延續 Windows 實機、素材整批替換及缺 rembg 的 AI 去背驗證項目。

## 2026-11-30（台北時間，第十七輪）：執行中查證在階段之間合作取消

- 起始版本：`9fc4a8c`，工作樹乾淨。本輪執行時間為 2026-11-29 19 時 UTC／台北 11-30 凌晨。接續上一輪，確認排隊取消無法阻止已開始的查證繼續讀多個來源與呼叫模型。
- 候選評估：優先替查證的搜尋、開頁、讀取與模型整理加入取消檢查，因為它跨多個耗時階段，能避免已無用途的後續工作。直接中斷傳輸及一般讀頁／開站的合作取消仍留待後續；分頁設定原子保存列為下一個獨立改進方向。
- 改進：每次查證建立獨立 Event，工作執行緒取走待執行登記時，同一把鎖內註冊執行中取消訊號，避免排隊轉執行的空窗。clear_history 改呼叫 cancel_request：排隊工作直接淘汰，執行中查證只設定該筆取消訊號。既有 cancel_pending_request 保留僅取消排隊工作的契約；網站操作的取消旗標與查證彼此獨立。
- 查證流程：開始、搜尋返回（含失敗）、取得／開啟 session、每個來源導航與 snapshot 之間，以及模型整理前後都檢查取消；已取消就返回，不繼續下一個來源或生成備援台詞。runtime 抑制取消工作的完成回覆，並在原瀏覽器執行緒清理 session；工作正常完成或例外都會移除取消登記。未取消的成功查證維持既有留頁行為。
- 參考：[AnyIO：Reacting to cancellation in worker threads](https://anyio.readthedocs.io/en/stable/threads.html#reacting-to-cancellation-in-worker-threads) 讓同步工作主動檢查取消狀態；Python 無法安全強制中止執行中的執行緒。本輪採相同的合作檢查概念，以現有 threading.Event 與 Qt／WebRuntime 架構實作，沒有新增套件或改用另一個執行緒池。
- 驗證：新增 **15 個案例**。第一批 14 個新案例在修正前均失敗（加上既有案例為 **14 failed、9 passed**）；修正後相關查證／runtime／清除回歸 **64 passed**，再補一個查證例外清理案例。涵蓋各階段取消、搜尋／模型失敗時取消、不發舊答案、正常流程不受影響、例外後取消登記移除。以真背景執行緒及 Event 控制搜尋／snapshot／模型暫停，再透過真 ChatOrchestrator.clear_history 取消，驗證 session 清理在 worker、新查證能接續、網站操作不會重設舊查證取消訊號。聊天、上網、模型、分頁陪伴、動作及相關 UI 合計 **409 passed**。
- 檢查：Black、Ruff、`git diff --check` 與 repo 地圖檢查通過；上網職責及地圖已更新。
- 邊界：目前所在階段的阻塞呼叫仍須完成或逾時，搜尋 provider 的內部備援及模型結構驗證重試尚未逐步接收取消訊號；這次保證不再進入後續查證階段。一般讀頁／開站仍只有排隊取消及舊結果隔離。未連線真實瀏覽器／搜尋／LLM，Windows 實機驗證仍待完成。

### 第十七輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/chat tests/core/web tests/core/llm tests/core/presence tests/core/action tests/ui/test_floating_chat.py tests/ui/dialogs/test_chat_settings_dialog.py tests/ui/test_companion_app.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/chat/orchestrator.py doro_app/core/web/runtime.py doro_app/core/web/verify.py tests/core/web/test_runtime.py tests/core/web/test_verify_cancellation.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/chat/orchestrator.py doro_app/core/web/runtime.py doro_app/core/web/verify.py tests/core/web/test_runtime.py tests/core/web/test_verify_cancellation.py
python scripts/repo_map.py --check
```

### 接續候選（第十七輪）

1. 分頁陪伴設定改用共用原子保存機制，並補齊連線／設定儲存失敗回復測試。
2. 評估一般讀頁／開站及查證內部搜尋備援、模型重試的取消檢查；同時處理關閉程式時的取消生命週期。
3. 延續 Windows 實機、素材整批替換及缺 rembg 的 AI 去背驗證項目。

## 2026-11-30（台北時間，第十八輪）：分頁陪伴設定保存與失敗回復

- 起始版本：`e7d6fd3`，工作樹乾淨。接續前次候選，確認 PresenceController 自行使用固定 `presence.tmp` 寫入，替換失敗會殘留暫存檔，也會覆蓋同名既有檔案；設定視窗把所有 OSError 一律提示成 web 依賴／埠號問題。
- 候選評估：本輪優先統一分頁設定的保存機制並補齊回復測試，範圍可完整驗證，能減少設定損壞與難以判讀的儲存失敗。讀頁／開站合作取消、關閉程式時的工作生命週期仍保留後續。
- 改進：沿用 write_text_atomically，在同目錄使用獨立暫存檔，完整寫入、flush／fsync 並關閉後才替換正式檔；失敗清理本次暫存檔，不覆寫或刪除既有的同名 `presence.tmp`。保存失敗仍依既有流程停止候選接收器、恢復記憶體中的原設定及原連線。
- 失敗狀態：明確區分原設定已保留、原連線已重新啟動，以及原設定保留但連線無法恢復。修正已停止接收器的 Qt 排隊斷線事件：沒有活躍 bridge 時不再用「沒有分頁」覆蓋停用或回復失敗狀態。設定視窗立即同步狀態，提示也納入設定檔寫入權限；錯誤時保留欄位供重試，成功後才關閉。
- 參考：[Qt QSaveFile](https://doc.qt.io/qt-6/qsavefile.html) 的完整寫入暫存檔、成功才 commit、失敗丟棄暫存檔設計。Doro 使用已有的 Python 共用原子保存工具，避免再維護另一套儲存邏輯。
- 驗證：新增 **11 個案例**，初次 **10 failed、1 passed**；修正後分頁陪伴、設定介面及既有原子保存案例 **56 passed**。涵蓋部分寫入／fsync／replace 失敗、啟用及停用保存失敗、首次保存、原檔逐位元保留、暫存清理與既有暫存檔保護、原配對資訊及連線恢復、新埠啟動失敗、恢復舊連線失敗、失敗後重試及 UI 保留修改。另擴充恢復失敗案例重現排隊斷線通知覆蓋狀態，再修正並重跑。聊天、模型、分頁陪伴、原子保存及相關 UI 最終 **218 passed**。
- 檢查：Black、Ruff、`git diff --check` 及 repo 地圖檢查通過，分頁陪伴職責已同步。
- 邊界：這是單一設定檔的原子替換，不保證斷電耐久性或磁碟設定與網路服務跨資源交易；舊連線若因埠被占用而無法恢復，會保留舊設定並顯示需重試。故障注入使用受控 bridge 與真暫存檔，未測試真實瀏覽器擴充的重新配對或 Windows 實機。

### 第十八輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/core/chat tests/core/presence tests/core/llm tests/core/state/test_atomic_persistence.py tests/ui/dialogs/test_presence_dialog.py tests/ui/test_companion_app.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/presence/controller.py doro_app/ui/dialogs/presence_dialog.py tests/core/presence/test_settings.py tests/ui/dialogs/test_presence_dialog.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/presence/controller.py doro_app/ui/dialogs/presence_dialog.py tests/core/presence/test_settings.py tests/ui/dialogs/test_presence_dialog.py
python scripts/repo_map.py --check
```

### 接續候選（第十八輪）

1. WebRuntime 關閉時的排隊／執行中工作取消與拒收新工作，避免退出後仍啟動瀏覽器或搜尋。
2. 一般讀頁／開站，以及查證內部搜尋備援、模型重試的取消檢查。
3. 延續 Windows 實機、瀏覽器擴充重新連線、素材整批替換及缺 rembg 的 AI 去背驗證項目。

## 使用者回報追蹤（第十九輪）：播放中的素材不再占用原檔

- 起始版本：`865a252`，工作樹乾淨。使用者補充：過去新增／刪除動作或 state，偶爾出現資源被占用、不能刪除，不確定是否已修。依此把優先順序從 WebRuntime 關閉改回素材生命週期；期間收到的自動化觸發接續同一問題，未重複啟動另一套工作。
- 查核：既有修正已涵蓋圖庫／管理卡片預覽釋放、切換姿勢後舊 QMovie 回收，以及整個 state 刪除失敗後的重試。但正在播放的 QMovie(filename) 仍持有來源 QFile；以實際 stand.gif 播放並檢查 `/proc/self/fd` 確認來源仍開啟，CacheAll 也不會釋放它。這是 Windows 編輯／刪除當前素材時仍可能被 Doro 自己阻擋的一條路徑。
- 改進：GifPlayer 先讀取來源 bytes 並關檔，改以 QBuffer 提供可 seek 的記憶體快照給 QMovie。buffer 由 movie 擁有，播放與循環不再讀來源檔；停止／清除時立即關閉並清空 encoded buffer，再交 Qt 延後銷毀 movie。來源不存在、不可讀或格式無效仍回傳失敗，不留下登記。主畫面、動作覆蓋動畫、轉場、圖庫皆沿用此入口；陪伴設定原本自行建立 QMovie，也改接共用播放器。
- 相容：buffered movie 不再提供檔案型 fileName，故以來源 metadata 和 movie_source_path 保留素材識別，腳底校正仍沿用原路徑；保留舊檔案型 movie 及沒有來源資訊的 renderer 替身相容。新增或移除素材後，已在播放的快照可完成顯示，下一次載入才反映新檔案。
- 參考：[Qt QMovie](https://doc.qt.io/qt-6/qmovie.html) 支援從已開啟、可讀的 QIODevice 解碼動畫；此輪使用 QBuffer，讓播放器與可編輯檔案的生命週期分開，避免每個編輯入口都必須猜測還有哪些視窗在播放相同檔案。
- 驗證：將原本僅 mock QMovie 的播放器測試改為 8 個真 Qt／雙影格測試，初次 **5 failed、3 passed**。涵蓋 CacheNone／CacheAll、來源檔描述符釋放、播放中改名／替換／刪除、來源消失後讀取後續影格與回到首格、垃圾回收後 device 存活、縮放、無效／不存在／不可讀素材，以及停止時 buffer 回收。另新增 6 個主畫面播放期間 pose／click／pet_click 增刪整合案例，及 1 個腳底來源識別／陪伴預覽案例；針對性 **79 passed**。完整 UI、state、action 與狀態生命週期首輪發現一個無來源 renderer 替身相容問題，修正後 **660 passed**。
- 檢查：Black、Ruff、`git diff --check` 與 repo 地圖檢查通過；GIF 與來源識別職責及舊預覽註解已同步。
- 邊界：Linux 下實測來源檔已關閉，並做真檔案增刪及 Qt 播放驗證；尚未在 Windows 實機重現／驗證使用者當時的完整操作，不能宣稱所有占用問題都已消失。外部程式仍可能鎖檔。代價是每個活躍 movie 多保留一份壓縮動畫 bytes，停止時即釋放；不新增永久快取。既有 state 延後刪除重試保留。

### 第十九輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/ui tests/core/state tests/core/action tests/integration/test_state_lifecycle.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/ui/components/gif_player.py doro_app/ui/window.py doro_app/ui/controllers/sprite_controller.py doro_app/ui/dialogs/companion_dialog.py doro_app/ui/dialogs/state/manager_dialog.py doro_app/ui/dialogs/state/gif_gallery_dialog.py tests/ui/components/test_gif_player.py tests/ui/dialogs/test_action_galleries.py tests/ui/test_companion_preferences.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/ui/components/gif_player.py doro_app/ui/window.py doro_app/ui/controllers/sprite_controller.py doro_app/ui/dialogs/companion_dialog.py doro_app/ui/dialogs/state/manager_dialog.py doro_app/ui/dialogs/state/gif_gallery_dialog.py tests/ui/components/test_gif_player.py tests/ui/dialogs/test_action_galleries.py tests/ui/test_companion_preferences.py
python scripts/repo_map.py --check
```

### 接續候選（第十九輪）

1. Windows 實機驗證播放中素材增刪；若再出現占用，記錄具體檔案與步驟，區分外部程式鎖檔及其他未釋放讀取者。
2. 動作管理刪除 movement／transition 的例外路徑目前將 exception 視為成功；另行修正錯誤回報與狀態持久化失敗的回復，避免畫面誤報刪除成功。
3. 接續 WebRuntime 關閉生命週期與一般讀頁／開站取消；保留缺 rembg 的 AI 去背實測項目。

## 使用者回報追蹤（第二十輪）：刪除保存失敗保留原項目

- 起始版本：`a5e60d8`，工作樹乾淨。接續動作／state 增刪占用回報：上一輪釋放播放器的原檔，本輪處理設定檔仍被占用或無權限寫入時的資料一致性與錯誤提示。
- 候選評估：Windows 實機重現需要對應環境；新增 movement／transition 的保存失敗、WebRuntime 關閉生命週期也值得處理。本輪優先修正可重現的刪除缺陷：state 先切換及移除記憶體資料才保存，movement 吞掉保存例外並回報成功，transition 保存失敗也已移除索引，動作管理視窗更將例外視為成功。
- 改進：三種刪除皆先保存不含目標的候選資料，成功才變更執行中集合、索引、目前姿勢及素材；保存失敗傳遞 ConfigSaveError，原項目、設定、摘要、素材與事件保持不變，可直接重試。維持不存在／受保護項目的 False 語意，並統一正規化刪除鍵值。
- 介面：動作管理視窗顯示實際錯誤；無論成功、False 或例外都重建卡片，讓失敗後仍能操作原項目。取消確認不觸碰資料或卡片。
- 參考：[Django 交易文件](https://docs.djangoproject.com/en/4.1/topics/db/transactions/) 說明儲存回滾不會自動還原記憶體物件，並建議將副作用延後至提交成功。Doro 沿用現有 JSON repository，先保存候選集合，避免失敗後重建姿勢與移動／轉場索引。
- 驗證：新增 6 個真 repository 檔案故障案例（state／movement／transition × 最後一筆 unlink 失敗／仍有其他項目的 replace 失敗），檢查原設定 bytes、素材、摘要、目前姿勢、索引、事件，以及解除故障後重試。以 6 個 Qt 案例取代動作視窗 placeholder，涵蓋例外、False、取消及重試。初次 **10 failed、2 passed**，修正後 **12 passed**；完整 UI、state、action 與狀態生命週期 **671 passed**。Black、Ruff、repo 地圖及 diff 檢查通過。
- 邊界：這次保證設定保存失敗時不提前變更執行中資料；不是跨設定檔、摘要、回呼和素材的完整交易。保存成功後仍沿用既有素材清理與 state 延後刪除機制。Windows 實機及外部程式鎖檔尚待驗證。

### 第二十輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/ui tests/core/state tests/core/action tests/integration/test_state_lifecycle.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/service.py doro_app/ui/dialogs/move_state/manager_dialog.py tests/core/state/test_remove_persistence.py tests/ui/dialogs/move_state/test_manager_dialog.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/service.py doro_app/ui/dialogs/move_state/manager_dialog.py tests/core/state/test_remove_persistence.py tests/ui/dialogs/move_state/test_manager_dialog.py
python scripts/repo_map.py --check
```

### 接續候選（第二十輪）

1. 檢查 add_move_state／add_transition 的保存失敗：目前仍先改記憶體，再吞例外或回傳 False；應連同新增／編輯視窗一起驗證回復與重試。
2. Windows 實機驗證播放中素材增刪，記錄仍占用的檔案與操作步驟；檢查轉場素材清理失敗後的重試機制。
3. 接續 WebRuntime 關閉生命週期與一般讀頁／開站取消；保留缺 rembg 的 AI 去背實測項目。

## 使用者回報追蹤（第二十一輪）：新增／編輯動作的保存與重試

- 起始版本：`fd1f77e`，工作樹乾淨。延續新增／刪除 action 或 state 的占用回報，選擇上一輪留下的 movement／transition 新增與編輯保存路徑。其他候選為 Windows 實機重現、轉場清理重試與 WebRuntime 關閉生命週期；本輪優先修正已可重現的設定與記憶體不一致。
- 問題：add_move_state／add_transition 在保存前已修改集合與索引，失敗時吞例外或只回傳 False；移動視窗因此直接關閉，轉場重試會碰到重複名稱。兩個視窗也都先匯入 GIF，可能在設定保存失敗後留下素材，轉場重試還會再次匯入。
- 改進：以正規化的候選資料保存，成功才更新集合、摘要與索引；ConfigSaveError 傳給視窗顯示真正原因。修正 movement 改綁姿勢後舊姿勢仍被保留為移動專用的問題，同時保留其他動作仍使用的姿勢標記。
- 介面：先保存設定再匯入動畫。設定失敗保留欄位與所選動畫，且完全不碰素材；設定成功、動畫失敗時保留動作並進入編輯狀態，鎖定名稱與類型、保留選檔供重試，明示取消仍會保留已保存設定。動畫成功才清除待匯入檔案並關閉。轉場多圖沿用以 key 尋找素材，保留既有 legacy GIF 備援綁定；編輯器也統一 key 大小寫與空白，確保素材可被正式名稱找到。
- 參考：[Django 6.0 交易文件](https://docs.djangoproject.com/en/6.0/topics/db/transactions/) 建議把快取與副作用延後到提交成功，並明確說明後續副作用失敗不等於原設定回滾。本輪採用相同邊界，保留現有 JSON repository，不引入資料庫或完整跨檔案交易。
- 驗證：新增 **19 個案例**。最初 17 個案例 **16 failed、1 passed**；修正後通過，再加上 2 個部分成功後取消案例。涵蓋新增／覆寫的真 repository replace 故障、磁碟與記憶體一致、索引不提前變更、共用姿勢標記、GIF False／例外、重試不重複素材、保留 legacy 綁定、大小寫名稱及取消結果。完整 UI、state、action、movement 與狀態生命週期 **724 passed**。Black、Ruff、repo 地圖及 diff 檢查通過。
- 邊界：設定與動畫採部分成功、可重試流程，非全有全無交易；關閉失敗視窗後可從動作管理的 GIFs 入口接續。Windows 實機占用、外部程式鎖檔仍未實測；設定保存成功後摘要／回呼的故障不在本輪交易保證內。

### 第二十一輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/ui tests/core/state tests/core/action tests/core/movement tests/integration/test_state_lifecycle.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/service.py doro_app/core/state/models.py doro_app/ui/dialogs/move_state/edit_dialog.py tests/core/state/test_add_persistence.py tests/ui/dialogs/move_state/test_save_retry.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/service.py doro_app/core/state/models.py doro_app/ui/dialogs/move_state/edit_dialog.py tests/core/state/test_add_persistence.py tests/ui/dialogs/move_state/test_save_retry.py
python scripts/repo_map.py --check
```

### 接續候選（第二十一輪）

1. 檢查同一 from/to 配對有多個 transition 時，編輯或刪除其中之一是否誤清除另一筆的查找索引；確認規則與載入順序一致。
2. Windows 實機驗證播放中素材增刪，記錄仍占用的檔案與操作步驟；檢查轉場素材清理失敗後的重試機制。
3. 接續 WebRuntime 關閉生命週期與一般讀頁／開站取消；保留缺 rembg 的 AI 去背實測項目。

## 使用者回報追蹤（第二十二輪）：轉場重複配對的索引與優先順序

- 起始版本：`0176c8a`，工作樹乾淨。接續前輪候選，檢查同一 from/to 有多個 transition 的情況。相較 Windows 實機重現、轉場素材清理重試與 WebRuntime 關閉生命週期，此問題已能透過服務操作與真設定檔重現，因此本輪先修復。
- 問題：TransitionCollection 刪除／改綁任一筆時直接清掉整組起訖索引，其他仍存在的轉場會失效或錯誤退到萬用轉場。修改較早項目的 GIF 綁定也會暫時搶走優先權，但 JSON 項目順序未變，重啟後又改選另一筆。
- 改進：集合增刪後從正式項目順序重建索引，維持原本載入時「同起訖、設定順序最後一筆優先」的選擇方式。編輯不改 key 順序；移走／刪除優先項目會恢復同組剩餘項目，最後一筆刪除才退到較低優先的萬用轉場。刪除再新增排到最後。精確、指定起點萬用終點、萬用起點指定終點、全萬用的既有層級保持一致。
- 參考：[pytransitions/transitions](https://github.com/pytransitions/transitions) 對重疊轉場採明確定義順序，只執行第一個匹配者。本輪借鑑「順序必須穩定且可說明」原則，但保留 Doro 已有載入行為的最後一筆優先，避免反轉既有設定；不引入新狀態機依賴。
- 驗證：新增 **27 個真 repository／服務案例**，初次 **23 failed、4 passed**，修正後 **27 passed**。涵蓋四種起訖型態、優先／非優先項目的刪除／改綁／GIF 綁定編輯、大小寫正規化、重載一致、保存失敗維持原選擇及解除故障後重試、刪除後重加、最後一筆移除後的備援。完整 UI、state、action、movement 與狀態生命週期 **751 passed**。Black、Ruff、repo 地圖及 diff 檢查通過。
- 邊界：集合修改會 O(n) 重建小型轉場索引，播放查找仍為 O(1)；沒有新增隨機挑選同起訖轉場或優先排序介面。Windows 檔案占用的實機驗證仍待處理。

### 第二十二輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/ui tests/core/state tests/core/action tests/core/movement tests/integration/test_state_lifecycle.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/models.py tests/core/state/test_duplicate_transitions.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/models.py tests/core/state/test_duplicate_transitions.py
python scripts/repo_map.py --check
```

### 接續候選（第二十二輪）

1. 檢查轉場素材清理失敗後的重試／提示；目前設定刪除已保存，外部鎖檔可能留下素材，再建立同名轉場時須避免誤用。
2. Windows 實機驗證播放中素材增刪，記錄仍占用的檔案與操作步驟。
3. 接續 WebRuntime 關閉生命週期與一般讀頁／開站取消；保留缺 rembg 的 AI 去背實測項目。

## 使用者回報追蹤（第二十三輪）：轉場鎖檔清理與同名重建保護

- 起始版本：`08e1758`，工作樹乾淨。接續轉場刪除素材失敗的候選，確認設定刪除成功後，檔案錯誤僅寫日誌，沒有重試紀錄或使用者提示；同名重建可直接沿用未刪掉的動畫。Windows 實機與 WebRuntime 關閉生命週期保留後續，本輪先修可模擬的鎖檔流程。
- 改進：新增獨立的轉場待清理集合，避免與同名姿勢互相影響；設定保存成功後才清理素材，GifStorageError 或目錄存取 OSError 會記錄重試。沿用 retry_pending_gif_deletions，涵蓋既有程式關閉入口。仍有活躍轉場時不對該名稱進行延後刪檔。
- 重建保護：本次執行中已知有殘留素材的名稱，在 add_transition 或 add_transition_gif 前先重試清理；失敗拋出具體原因，保留原檔且不發布新設定／匯入新素材。成功後解除限制，後續重試不會誤刪新素材。只處理已知待清理名稱，保留「新增圖庫先匯入、之後保存設定」的合法流程；既有轉場編輯不清理動畫。統一轉場素材 API 的大小寫與空白正規化。
- 介面：刪除成功但素材清理未完會顯示區別提示。close、reject／done、show_move_state_manager 返回或例外的 finally 都先釋放預覽再重試，避免只依賴 closeEvent 而漏掉隱藏視窗的路徑。
- 參考：[Kubernetes Finalizers](https://kubernetes.io/docs/concepts/overview/working-with-objects/finalizers/) 以待完成清理條件追蹤資源生命週期。本輪借鑑明確記錄未完成清理、完成前避免重用身份的原則；Doro 仍先保存邏輯刪除，再於本次執行中重試素材清理，沒有引入 Kubernetes 或其持久化機制。
- 驗證：新增 **10 個整合案例**。初次 9 個案例全失敗，修正後通過，另補目錄存取失敗案例。涵蓋真 GIF 檔模擬 Windows PermissionError、鎖定中反覆重試、解除後清理、同名姿勢隔離、設定／圖庫兩個重建入口阻擋與恢復、新圖庫素材保留、保存失敗不排清理、視窗四種退出路徑。完整 UI、state、action、movement、狀態生命週期與本輪整合測試 **761 passed**。Black、Ruff、repo 地圖及 diff 檢查通過。
- 邊界：待清理集合與既有 state 機制一樣只存在記憶體。若關閉程式時仍無法刪檔，重啟後不會自動續清理，同名重建仍可能取得殘留素材；下一輪優先設計可持久保存的清理紀錄，且須保護尚未保存設定的新圖庫素材。未做 Windows 實機驗證；本輪以 Linux 上的真檔案與注入 PermissionError 驗證。

### 第二十三輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/ui tests/core/state tests/core/action tests/core/movement tests/integration/test_state_lifecycle.py tests/integration/test_transition_cleanup.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/core/state/service.py doro_app/ui/dialogs/move_state/manager_dialog.py tests/integration/test_transition_cleanup.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/core/state/service.py doro_app/ui/dialogs/move_state/manager_dialog.py tests/integration/test_transition_cleanup.py
python scripts/repo_map.py --check
```

### 接續候選（第二十三輪）

1. 持久保存 state／transition 清理紀錄，處理退出時仍占用、重啟後同名重建的情況；同時檢查 state 在舊檔仍鎖定時重建是否需要相同防護。避免以「沒有設定」就刪除未保存新圖庫素材。
2. Windows 實機驗證播放中素材增刪，記錄仍占用的檔案與操作步驟。
3. 接續 WebRuntime 關閉生命週期與一般讀頁／開站取消；保留缺 rembg 的 AI 去背實測項目。

## 使用者回報追蹤（第二十四輪）：清理紀錄持久保存與重啟恢復

- 起始版本：`fe1c14b`，工作樹乾淨。優先完成前輪留下的跨重啟缺口；相較 Windows 實機與 WebRuntime 生命週期，本輪可用真設定檔、素材與中斷注入完整驗證。也確認 state 重建原本未阻止鎖住的舊素材繼續被使用。
- 改進：新增 GifCleanupJournal，由 bootstrap 組裝至 STATE_DIR/pending_gif_deletions.json；state／transition 分開記錄名稱。沿用共用原子寫入，清理意圖成功保存後才刪設定。設定保存失敗時撤銷意圖；撤銷本身失敗仍保留紀錄，下次啟動以原設定存在為依據，只撤銷紀錄、不刪活躍素材。
- 恢復：啟動載入姿勢、移動、轉場及內建身份後，恢復待清理集合。設定已刪除才清理素材；仍被占用就保留紀錄。清完素材但紀錄無法清除時，也維持待清理狀態並阻擋同名重建／轉場匯入，防止重啟重播舊意圖後刪掉新素材。成功清除紀錄才解除限制。紀錄存放身份、不接受外部檔案路徑；格式／版本錯誤明確報錯，不以空紀錄繼續。
- 相容與介面：新增圖庫可在保存轉場設定前先匯入，未記錄清理的圖庫不會被啟動恢復掃掉。state 補上舊素材／紀錄清除失敗時的同名重建阻擋。姿勢與動作管理提示更新為可能占用或權限問題，並說明下次啟動會重試。
- 參考：[SQLite Atomic Commit](https://www.sqlite.org/atomiccommit.html) 在正式資料變動前先保存 journal，以便中斷後判讀。本輪採用「先保存意圖，再變更資料，依目前設定恢復」的順序；不是 SQLite rollback journal 的實作，也不聲稱跨多檔案的資料庫交易保證。
- 驗證：新增 **22 個恢復案例**，前 18 個初次全失敗，修正後通過，再補未保存圖庫保護及同名姿勢／轉場隔離。涵蓋兩種類型的鎖檔重啟、同名重建與新動畫保留、寫意圖後中斷、刪設定後中斷、journal 寫入失敗、清除紀錄失敗、設定失敗且紀錄撤銷也失敗、無效 JSON／未知版本／錯誤型別。相關 UI、state、action、movement、整合與 smoke 初輪 **795 passed**；加入額外案例與更新提示後只出現一個舊文案斷言，調整後最終 **799 passed**。Black、Ruff、repo 地圖與 diff 檢查通過。
- 邊界：以單一 Doro 程序使用設定檔為前提，未新增跨程序鎖；共用原子替換不保證硬體斷電時多個檔案的持久順序。舊版本已留下、卻從未記錄清理意圖的素材不會自動掃除，避免誤刪未保存圖庫。損壞／不支援版本的 journal 會阻止啟動並指出檔案，需保留檔案後修復，不能直接忽略。Windows 實機仍待驗證。

### 第二十四輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/ui tests/core/state tests/core/action tests/core/movement tests/integration/test_state_lifecycle.py tests/integration/test_transition_cleanup.py tests/integration/test_cleanup_recovery.py tests/test_smoke.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/bootstrap.py doro_app/core/state/cleanup_journal.py doro_app/core/state/service.py doro_app/ui/dialogs/state/manager_dialog.py doro_app/ui/dialogs/move_state/manager_dialog.py tests/integration/test_cleanup_recovery.py tests/ui/dialogs/state/test_manager_dialog.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/bootstrap.py doro_app/core/state/cleanup_journal.py doro_app/core/state/service.py doro_app/ui/dialogs/state/manager_dialog.py doro_app/ui/dialogs/move_state/manager_dialog.py tests/integration/test_cleanup_recovery.py tests/ui/dialogs/state/test_manager_dialog.py
python scripts/repo_map.py --check
```

### 接續候選（第二十四輪）

1. 檢查圖庫匯入取消後的未綁定素材如何清楚呈現／讓使用者處理，避免用自動掃描推定所有未綁定檔案可刪。
2. Windows 實機驗證播放中素材增刪與重啟清理，記錄仍占用的檔案與操作步驟。
3. 接續 WebRuntime 關閉生命週期與一般讀頁／開站取消；保留缺 rembg 的 AI 去背實測項目。

## 2026-12-04（台北時間，第二十五輪）：新增轉場圖庫延後匯入與取消

- 起始版本：`ce1f11f`，工作樹乾淨；已確認 FETCH_HEAD 與本機一致。前 24 輪已由使用者要求推上 GitHub，接續同一分支與 PR #73；今後每輪完成也推送並更新 PR，不只保留本機成果。
- 候選評估：優先檢查前輪留下的未綁定圖庫素材，確認新增轉場在圖庫按 OK 時立即匯入，外層取消或設定保存失敗仍留下無設定的動畫；如果名稱撞到既有轉場，甚至在重複名稱驗證前就改了其素材。Windows 實機與 WebRuntime 生命週期保留後續。
- 改進：新轉場的多檔圖庫先保存於編輯器的待匯入清單，允許全部移除、重新開啟編輯與取消圖庫修改；外層 OK 驗證及保存設定成功後才真正匯入。取消新轉場不寫入素材；改名以最後確認名稱保存，切到 Movement 不會意外匯入轉場清單。
- 重試：逐張處理，成功項目從清單移除；False／例外保留失敗項目與錯誤原因。設定及成功動畫明示已保存，圖庫可調整剩餘清單，重試只處理未完成部分；取消保留已成功部分。來源檔案在匯入前仍須存在，沒有額外複製到永久暫存目錄。
- 相容：GifGalleryDialog 新增可選的 pending_paths，複製清單而不共用可變內容；其餘呼叫者行為不變。既有轉場與移動共用姿勢圖庫仍立即保存，介面明示外層取消不復原圖庫修改。歷史未綁定素材仍不自動掃除。
- 參考：[Qt QDataWidgetMapper 的 ManualSubmit](https://doc.qt.io/qt-6/qdatawidgetmapper.html) 將修改延後到明確提交，適用可取消的對話框。本輪採同樣互動原則，使用既有圖庫與編輯器清單，不引入新的模型層。
- 驗證：新增 **9 個 Qt／真 repository 案例**，最初 7 個全失敗，修正後通過，再補既有轉場立即保存與類型切換案例。涵蓋取消無素材殘留、圖庫取消保留草稿、移除全部、設定保存失敗、部分匯入 False／例外及重試／取消、名稱衝突與改名、舊編輯行為。首輪相關測試 **806 passed**，最後 **808 passed**；Black、Ruff、repo 地圖與 diff 檢查通過。
- 邊界：取消只能丟棄尚未提交的選擇，部分保存後不回滾已成功資料。Windows 實機、AI 去背模型仍未實測。PR 已由 GitHub 端轉為非 draft，保留該狀態，本輪只更新內容及分支。

### 第二十五輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/ui tests/core/state tests/core/action tests/core/movement tests/integration/test_state_lifecycle.py tests/integration/test_transition_cleanup.py tests/integration/test_cleanup_recovery.py tests/test_smoke.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/ui/dialogs/move_state/edit_dialog.py doro_app/ui/dialogs/state/gif_gallery_dialog.py tests/ui/dialogs/move_state/test_transition_draft.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/ui/dialogs/move_state/edit_dialog.py doro_app/ui/dialogs/state/gif_gallery_dialog.py tests/ui/dialogs/move_state/test_transition_draft.py
python scripts/repo_map.py --check
```

### 接續候選（第二十五輪）

1. 圖庫以檔名識別移除項目，同時選取不同資料夾的同名檔案時可能刪到另一項；應檢查來源身份與縮圖刪除的對應。
2. Windows 實機驗證播放中素材增刪、重啟清理及新轉場取消流程。
3. 接續 WebRuntime 關閉生命週期與一般讀頁／開站取消；保留缺 rembg 的 AI 去背實測項目。

## 2026-12-04（台北時間，第二十六輪）：圖庫同名項目定位，執行環境阻塞

- 檢查基準：GitHub PR #73 的 `2c33e5b8a2ce744707492d42e4ca67fcd6b2bfa1`。本輪無法讀取本機工作樹，故不宣稱工作樹乾淨；透過 GitHub 讀取 AGENTS.md、repo 地圖、圖庫實作、前次紀錄與新轉場草稿測試。
- 實際阻礙：選定環境 `ccarenv_b64_Y2NhcmVudl80NDFmMTdmMTdlOWM4MTkxOWY3MjVkZWQ5MDM4YjllNw` 啟動回報 `runtime_settings_apply_failed`，其後使用者環境事件顯示 failed／無法查詢 executor configuration capabilities。管理狀態 API 仍回傳 running/connected，但實際 `pwd` 執行也回報 Selected environment is unavailable；以命令無法執行為準，不能執行 Qt／pytest／repo-map。未任意變更環境設定來猜測修復。
- 靜態定位：`gif_gallery_dialog.py:67` 的刪除訊號只傳 `self.gif_path.name`；`_on_remove_gif`（241–248 行）先遍歷待新增清單，找到第一個相同 basename 就移除。若待新增清單依序為 A/walk.gif、B/walk.gif，點 B 的縮圖也會移除 A 的選擇。若已有素材與待新增檔案同名，點已有素材也可能先移除待新增項目。這是原始碼判讀，本輪沒有執行 UI 重現。
- 修正方向：縮圖事件需保留項目身份及來源類型（已有素材／待新增），以對應項目定位操作；顯示名稱繼續可用 basename，tooltip 可加來源路徑。不得只把 basename 改為字串路徑就忽略同一路徑被重複選取的情況。保留 repository 使用既有素材檔名刪除的契約，以及不允許刪除最後一張素材的規則。
- 必要回歸案例：實際點擊第二張同名縮圖，只移除第二個待新增項目；已有素材與待新增檔案同名時，各自的刪除正確；相同來源重複選取有明確規則；重新排版後事件仍對應正確；取消圖庫保留外層草稿；最後一張限制與 allow_empty 正常。既有草稿測試直接呼叫 `_on_remove_gif(filename)`，需補縮圖按鈕點擊，才能驗證訊號傳遞也正確。
- 參考：[Qt QAbstractItemModel](https://doc.qt.io/qt-6/qabstractitemmodel.html) 以唯一索引識別項目，顯示角色與身份分開。這裡可採同一原則修正現有 widget 圖庫，不必為此整套改用 model/view。
- 本輪成果：僅將診斷與接續步驟保存到本文件，透過 GitHub API 提交並讀回確認；沒有修改應用程式碼，也沒有新增或執行測試。前輪的 **808 passed** 仍只對應 `2c33e5b` 的既有程式驗證，不是本輪的結果。
- 接續：恢復可執行的 Cloud 環境後，先 fetch GitHub 分支（本輪文件提交只在遠端），保留本機使用者修改；完成上述回歸案例、修正、相關 UI／state／action 測試及必要地圖更新後再推送。Windows 實機與 WebRuntime 生命週期候選維持待辦。

## 2026-12-05（第二十七輪）：修正圖庫同名項目刪除

- 環境已恢復，起始工作樹乾淨；先由 `2c33e5b` fast-forward 至遠端文件提交 `b09f1c2`。沿用 `codex/doro-atomic-settings-20261125` 與 PR #73，不合併 master。
- 候選選擇：優先完成前輪已定位的同名縮圖問題，因為點錯刪除對象會改變最後保存的素材；Windows 實機與 WebRuntime 生命週期仍保留後續。
- 重現：新增 6 個 Qt 按鈕點擊案例，修正前 **5 failed、1 passed**。不同資料夾的 `walk.gif`、既有素材與待新增同名檔、相同路徑重複選取，以及重排前的舊事件，都可造成錯誤選擇移除。
- 修正：縮圖發出移除意圖，由目前縮圖身份與待新增清單位置決定對象。待新增項目每次選取各自獨立；已有素材仍以 repository 所需檔名提交。重排或刪除後，舊縮圖的事件直接忽略。檔名標籤保留簡短顯示，tooltip 顯示來源路徑方便辨識。
- 相容：不更動圖庫提交時機、原檔內容或素材 repository 契約；沿用 allow_empty 與既有素材最後一張的刪除檢查。三份既有圖庫測試改成點擊真正縮圖按鈕，涵蓋取消、草稿重開、最後一張限制及刪除失敗提示。
- 參考：[Qt QAbstractItemModel](https://doc.qt.io/qt-6/qabstractitemmodel.html) 將項目唯一索引與顯示資料分開。本輪沿用這項原則，以現有 widget 身份和選取位置定位，不引入整套 model/view。
- 驗證：圖庫、動作、拖曳與新增轉場草稿測試 **88 passed**；相關 UI、state、action、movement、清理恢復整合及 smoke **814 passed**。Black、Ruff、repo 地圖及 diff 檢查通過。這是 Linux／Qt offscreen 結果，不代表完整專案或 Windows 實機驗證。

### 第二十七輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/ui tests/core/state tests/core/action tests/core/movement tests/integration/test_state_lifecycle.py tests/integration/test_transition_cleanup.py tests/integration/test_cleanup_recovery.py tests/test_smoke.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/ui/dialogs/state/gif_gallery_dialog.py tests/ui/dialogs/state/test_gallery_identity.py tests/ui/components/test_drag_animation.py tests/ui/dialogs/test_action_galleries.py tests/ui/dialogs/move_state/test_transition_draft.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/ui/dialogs/state/gif_gallery_dialog.py tests/ui/dialogs/state/test_gallery_identity.py tests/ui/components/test_drag_animation.py tests/ui/dialogs/test_action_galleries.py tests/ui/dialogs/move_state/test_transition_draft.py
python scripts/repo_map.py --check
```

### 接續候選（第二十七輪）

1. 檢查圖庫混合已有素材與待新增選擇時，最後一張限制是否在連續移除及確認階段一致。
2. Windows 實機驗證播放中素材增刪、同名來源、重啟清理及新轉場取消；AI 去背模型仍待實測。
3. 接續 WebRuntime 關閉生命週期與一般讀頁／開站取消。

## 2026-12-05（第二十八輪）：圖庫空清單與替換失敗路徑定位，環境阻塞

- 檢查基準：GitHub PR #73 的 `c3f7f1cafc6a6ca7911ece4d1b8f747ebbdb1a87`，仍為 open、非 draft。透過 GitHub 讀取 AGENTS.md、repo 地圖、前輪紀錄、圖庫及姿勢管理呼叫者、StateService／GifRepository 與既有最後一張測試；無法讀取本機工作樹，未宣稱本機乾淨。
- 實際阻礙：`wait_for_environment` 回報 `managed environment was suspended before becoming ready`，隨後環境事件為 failed／無法查詢 executor configuration capabilities；實際 `pwd` 也回報 Selected environment is unavailable。無法執行 Python、Qt、pytest 或 repo-map。GitHub 測試 workflow 僅支援手動觸發，現有工具未提供 dispatch，故本輪沒有替代測試結果。
- 候選評估：前輪的最後一張限制最貼近素材增刪可靠性，靜態追蹤後發現兩條缺口，優先於新增功能；Windows 實機與 WebRuntime 生命週期維持待辦。
- 缺口一（靜態判讀，未執行重現）：圖庫原有 A、allow_empty=False → 加入待匯入 B → 移除 A（因 B 被計入剩餘張數而允許）→ 移除 B。待新增分支直接 pop，不檢查最後一張，留下 removed=[A]、added=[]；OK 連到繼承的 accept，沒有最終清單驗證。StateService.remove_gif／GifRepository.remove_gif 也不阻止最後一張刪除，因此不能只依賴目前針對「直接刪唯一原圖」的測試。
- 缺口二（靜態判讀，未注入失敗）：保留待匯入 B、移除 A 後確認，apply_gallery_changes 先處理全部刪除才新增；B 若已遺失、不可讀或匯入失敗，只彙整警告，已刪的 A 不會恢復。清單裡有一個來源路徑不等於已有一張成功保存的替代素材。
- 修正方向：統一已有／待新增項目的剩餘張數判斷，在接受對話框時再驗證最終選擇；allow_empty=True 的拖曳／轉場等用途維持可清空，Cancel／Esc／關閉必須仍可退出。需檢查原本已無素材時的取消與修復流程，避免無法離開。
- 提交邊界方向：對需要保留素材的替換流程，先確認替代素材確實成功保存，再執行會移除最後舊素材的刪除；新增失敗時保留原圖並說明哪些操作未完成。不能只把兩個迴圈交換就宣稱完成：應確認匯入命名不會讓待刪名稱誤指新圖，保留前輪同名來源隔離，並處理部分新增成功／部分失敗與刪除失敗。是否需要 service 層交易應以現有 repository 行為和測試決定，不額外承諾多檔案原子性。
- 參考：[Qt QDialog 的 Return Value 與 accept／done](https://doc.qt.io/qt-6/qdialog.html#return-value-modal-dialogs) 說明自訂關閉行為可覆寫 accept、reject 或 done；本輪據此建議把最終驗證放在接受邊界，覆蓋 OK／Enter／程式接受，不能只在 closeEvent 檢查。這是修正設計參考，尚未實作。
- 必要測試：真縮圖按鈕操作「加 B、刪 A、刪 B」；allow_empty True／False；OK／Enter／accept／done(Accepted) 的選定契約；取消可退出且原檔不變；新來源遺失、add_gif 回 False／拋例外時保留最後原圖；部分匯入成功、刪除失敗、同名來源及連續重試。用真暫存素材與 repository 驗證磁碟內容，不只檢查呼叫次數。
- 本輪成果與驗證：只更新診斷紀錄及 PR 說明，沒有修改應用程式、沒有新增或執行測試。`c3f7f1c` 的 **814 passed** 仍是前輪相關測試結果，未涵蓋本輪新定位路徑，也不是完整專案測試。
- 接續：環境恢復後先 fetch 同一分支（本輪文件只提交遠端），檢查本機修改，再寫失敗案例、選定可完成修正範圍、跑相關 UI／state／action 與整合測試，更新地圖後推送 PR #73。本輪兩項缺口尚未修復，應優先處理。

## 第二十九輪：確認替換順序涉及舊素材遷移，執行環境仍不可用

- 遠端基準 `05393a4`，PR #73 仍開啟且非 draft。依 Cloud runtime 指引查詢狀態：管理 API 回報 running／connected，但前後兩次 `pwd` 都回報 Selected environment is unavailable；以實際執行結果為準。未取得本機工作樹、未更動環境設定來猜測修復。
- 接續第二十八輪而非重新列候選，讀取 AGENTS.md、repo 地圖、前次紀錄及匯入實作。新增發現（靜態判讀）：`GifRepository.stage_gif_import` 在成功複製新來源後，會把舊的 `key.gif` 移到 `key/key_1.gif`，再發布新圖；後續刪除若仍使用圖庫開啟時的 `key.gif` 名稱，會找不到已遷移的舊圖。因此單純將 apply_gallery_changes 改成先新增再刪除，會在舊式單檔來源上留下不正確的刪除結果。
- `StateService.add_gif` 也會將非素材池的既有綁定／移動素材複製入池，並把 state.gif_id 綁到本次新圖；它只回傳 bool，沒有提供「舊素材遷移前後」對照。後續修正須明確保存或回傳舊素材的身份映射，避免 UI 猜測序號或靠隨機 get_gif_path 選擇刪除對象。既有素材池匯入會避開已存在的檔名；舊單檔及綁定來源須另外覆蓋。
- 補充必要案例：原本只有 `key.gif`、舊 gif_id 指向其他路徑、移動素材 fallback、既有多圖池四種起始狀態；分別測試替換成功只移除指定舊圖、複製或設定保存失敗原圖不變、新來源就是原圖本身、部分成功後重試不刪新圖。先處理空清單邊界可以是較小獨立修正，但不可宣稱已解決匯入失敗時的資料保留。
- 參考：[Qt QSaveFile](https://doc.qt.io/qt-6/qsavefile.html) 先寫暫存資料、成功提交才替換正式檔案；採用的是「成功之前保留舊資料」原則，不代表直接套用 QSaveFile 就能提供整個圖庫的多檔案交易。
- 本輪僅補充可審查的診斷文件並更新 PR；未修改應用程式、未執行測試，前輪 814 passed 不能驗證上述路徑。環境恢復後先同步本輪遠端文件，接續第二十八輪的回歸案例並加入遷移身份測試；兩項圖庫缺口仍未修復。

## 2026-12-06（第三十輪）：阻止圖庫刪空與空清單確認

- 環境恢復 ready，本機工作樹乾淨；先從 `c3f7f1c` fast-forward 至遠端 `4585e66`，保留前兩輪診斷。沿用 `codex/doro-atomic-settings-20261125` 與 PR #73，保持非 draft、不合併 master。
- 範圍選擇：先完整修正第二十八輪的空清單缺口，讓每輪有可驗證的獨立成果。匯入失敗保留舊圖牽涉第二十九輪的遷移身份問題，保留為下一個獨立修正，不以變更迴圈順序代替驗證。
- 重現：新增 14 個 Qt 案例，修正前 **6 failed、8 passed**。涵蓋原圖 A 加入待匯入 B、刪 A 後再刪 B，以及純待新增清單刪最後一張；空清單原先能經由 OK、Enter、accept() 或 done(Accepted) 被確認。
- 改進：已有素材與待新增項目在移除前統一計算剩餘張數，allow_empty=False 時阻擋刪除最後一張。done(Accepted) 再檢查有效清單，若空白就提示並維持視窗開啟，讓使用者補圖後重新確認；此檢查發生在預覽清理及接受訊號之前。
- 相容：allow_empty=True 仍可刪空並確認；Cancel、Esc、關閉視窗都可離開空白圖庫。保留前輪同名來源與重複選取身份；取消不改原檔，正常確認或取消仍釋放預覽。新增來源路徑尚未匯入，不把路徑存在於清單當作磁碟保存成功。
- 參考：[Qt QDialog 的 Return Value 與 accept／done](https://doc.qt.io/qt-6/qdialog.html#return-value-modal-dialogs) 允許在對話框完成入口自訂行為。本輪把驗證放進既有 done，並用實際按鈕／鍵盤／方法測試四條接受路徑，不依賴 closeEvent 代替確認驗證。
- 驗證：針對圖庫、動作、拖曳與新轉場草稿 **102 passed**；相關 UI、state、action、movement、清理恢復整合與 smoke **828 passed**。Black、Ruff、repo-map 與 git diff --check 通過。以上為 Linux／Qt offscreen，未新增 Windows 實機或 AI 去背模型驗證。

### 第三十輪驗證重跑

```sh
cd /workspace/desktop-pet-doro
PYTHONPATH=. QT_QPA_PLATFORM=offscreen /workspace/.doro-test-venv/bin/python /workspace/.doro-cloud/run_tests.py tests/ui tests/core/state tests/core/action tests/core/movement tests/integration/test_state_lifecycle.py tests/integration/test_transition_cleanup.py tests/integration/test_cleanup_recovery.py tests/test_smoke.py -o addopts= -q
/workspace/.doro-test-venv/bin/python -m black --check doro_app/ui/dialogs/state/gif_gallery_dialog.py tests/ui/dialogs/state/test_gallery_minimum.py
/workspace/.doro-test-venv/bin/python -m ruff check doro_app/ui/dialogs/state/gif_gallery_dialog.py tests/ui/dialogs/state/test_gallery_minimum.py
python scripts/repo_map.py --check
```

### 接續候選（第三十輪）

1. 優先修正圖庫替換失敗時保留舊圖：目前 apply_gallery_changes 仍先刪再加，新圖匯入失敗仍可能讓素材池空白。依第二十九輪矩陣驗證單檔遷移、既有 gif_id／移動 fallback 與多圖池，保存遷移前後的素材身份。
2. Windows 實機驗證播放中增刪、重啟清理、空白圖庫取消與同名來源。
3. WebRuntime 關閉生命週期及讀頁／開站取消；AI 去背模型仍待實測。

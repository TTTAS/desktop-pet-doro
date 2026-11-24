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

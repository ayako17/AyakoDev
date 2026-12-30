# Day 1 路径与基线

## 路径

| 项目 | 当前路径或状态 |
| --- | --- |
| AyakoDev 仓库 | `E:\AyakoDev`（Git 根目录） |
| `$DevPy` | `D:\AI-Workspace\Tools\Python\cpython-3.12.16-windows-x86_64-none\python.exe` |
| AyakoCat 主目录 | `D:\AI-Workspace\Projects\AyakoCat` |
| `$CatPy` | `D:\AI-Workspace\Projects\AyakoCat\.venv\Scripts\python.exe` |
| `$CatTests` | `D:\AI-Workspace\Projects\AyakoCat\tests` |
| `$CatSmokeTest` | `D:\AI-Workspace\Projects\AyakoCat\tests\test_initialization.py` |
| `$ToolkitRoot` | `$null`；本地未找到 `agent-service-toolkit` 克隆目录 |

AyakoDev 目前没有项目专属虚拟环境；`$DevPy` 指向本机现有 Python 3.12.16。`$CatPy` 指向 AyakoCat 自己的虚拟环境。两个解释器均已运行 `-B -c` 验证，版本均为 3.12.16，且绝对路径不同：`$DevPy -ne $CatPy` 为 `True`。

## 现有启动与测试命令

AyakoDev 仓库目前只有 `.gitignore` 被 Git 跟踪，尚无项目启动命令或测试配置。AyakoCat 的 `README.md` 和 `start.bat` 给出以下命令（在 AyakoCat 主目录执行）：

```powershell
.\start.bat
.\start.bat --smoke
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

选定的最小单元测试是 `tests.test_initialization.InitializationTests.test_core_tick_is_new_snapshot`，位于 `$CatSmokeTest`。其单项运行命令（在 AyakoCat 主目录执行）：

```powershell
.\.venv\Scripts\python.exe -B -m unittest tests.test_initialization.InitializationTests.test_core_tick_is_new_snapshot
```

`.gitignore` 已包含 `.day1/`，`git check-ignore -v .day1/paths.ps1` 匹配该规则。

## 已验证

从 `E:\AyakoDev` 载入 `.day1\paths.ps1` 后，四个已填写的文件或目录路径均存在，`$DevPy -ne $CatPy` 为 `True`。从仓库根目录设置 `PYTHONPATH` 为 AyakoCat 主目录，再用 `$CatPy -B -m unittest tests.test_initialization.InitializationTests.test_core_tick_is_new_snapshot` 运行单项测试：`Ran 1 test`，`OK`，退出码 0。

## 尚待验证

`agent-service-toolkit` 在已检查的本地目录中尚未找到；`$ToolkitRoot` 待克隆后填写。AyakoCat 的图形启动命令和完整测试套件尚未运行。

## Task 2：AyakoCat 测试门禁

门禁状态：**stub branch**。以下命令均从 `E:\AyakoDev` 载入 `.day1\paths.ps1` 后执行，设置了 `PYTHONDONTWRITEBYTECODE=1`。

| 命令 | 测试数及 ID | 退出码 | 耗时 | 结果 |
| --- | --- | ---: | ---: | --- |
| `& $CatPy -m pytest --collect-only -q $CatTests` | 0；ID：无 | 1 | 0.139 秒 | `No module named pytest`；收集未开始 |
| `& $CatPy -m pytest -q $CatSmokeTest` | 0；ID：无 | 1 | 0.139 秒 | `No module named pytest`；测试未开始 |

因此，pytest 收集结果无法给出 AyakoCat 测试套件的实际测试总数及 ID。`tests/fixtures/gesture_stub.py` 使用固定字段输出单行 JSON：`{"kind":"gesture","name":"palm","at":0.0,"confidence":1.0,"target_id":"stub"}`。`tests/test_cat_asset_gate.py` 用标准库验证桩输出。

附加验证也从仓库根目录运行，均使用 `$CatPy`：

| 命令 | 测试数及 ID | 退出码 | 耗时 |
| --- | --- | ---: | ---: |
| `& $CatPy -B tests/fixtures/gesture_stub.py` | 输出 1 条固定 JSON；非测试命令 | 0 | 0.172 秒 |
| `& $CatPy -B -m unittest discover -s tests -p test_cat_asset_gate.py -v` | 1：`test_cat_asset_gate.CatAssetGateTests.test_gesture_stub_emits_fixed_json` | 0 | 0.540 秒 |
| 设置 `PYTHONPATH` 为 AyakoCat 主目录后，`& $CatPy -B -m unittest discover -s $CatTests -p test_initialization.py -v` | 2：`test_initialization.InitializationTests.test_config_defaults_and_validation`、`test_initialization.InitializationTests.test_core_tick_is_new_snapshot` | 0 | 0.416 秒 |

## Task 3：最小骨架统一入口

Task 3 已切换至最小骨架分支：`agent-service-toolkit` 的 `ag-ui-langgraph` 上游依赖在 `exclude-newer` 约束下解析失败。`ayakodev.bootstrap.build_app()` 创建 FastAPI 应用，`GET /health` 返回 `{"status":"ok"}`。上游边界见 `UPSTREAM.md`。

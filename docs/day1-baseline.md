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

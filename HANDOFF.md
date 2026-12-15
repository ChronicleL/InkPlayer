# 交接文档
> 生成时间：2026-12-15 18:04　工作目录：d:\py_project\Inkplayer　仓库：https://github.com/ChronicleL/InkPlayer（public，分支 main，最新提交 d6a3851）

## 1. 目标
做一个 Windows 本地音视频播放器 InkPlayer：以 libmpv 为播放内核，Python + PySide6 做界面，集成五项 AI 功能：语音识别生成字幕、字幕翻译、美颜、AI 插帧、去马赛克（成人视频打码区域修复）。
"完成"的判定：在一台 NVIDIA 显卡电脑上，[docs/PROGRESS.md](docs/PROGRESS.md) 中"未验证 / 待核实"清单全部勾选，且 README 中标"估算"的性能数字替换为实测值。

已和用户确定、**不要擅自改动**的方向：
- 目标硬件以 NVIDIA 独显为主（假设最低 RTX 3060 8GB），无 N 卡时降级而不是不可用。
- 技术栈 Python + PySide6 + libmpv（python-mpv 嵌入），**不 fork mpv 的 C 源码**。
- 翻译以离线（NLLB-200）为主，在线 OpenAI 兼容接口为可选。
- 去马赛克采用 lada，**离线处理、以子进程调用**，不做实时。

## 2. 当前状态
- 已完成：
  - 全部框架代码（P1–P5 的接入层都已写全），见第 3 节。
  - README（参考 ashare-workstation 格式，环境与核心库放在最前）、[docs/PROGRESS.md](docs/PROGRESS.md)。
  - 两次提交已推送：`2c1fd95` 初始框架，`d6a3851` README 重排。
- 已验证（开发机 i5-13500H + Intel Iris Xe 核显，无 NVIDIA、无 libmpv、未装任何 AI 库；用 Anaconda Python 3.13.9 自带的 pytest 和 PySide6）：
  - `pytest` 46 项全部通过（运行方式：`PYTHONPATH=. QT_QPA_PLATFORM=offscreen python -m pytest tests -q`）。
  - UI 冒烟：在 `inkplayer.ui.main_window` 模块里把 `MpvWidget` 替换为假 QWidget，离屏模式构建主窗口；菜单、轨道菜单、全屏切换、美颜/插帧开关、设置对话框往返、后台任务的成功和失败路径都正常。该冒烟脚本是临时的，**没有存进仓库**。
  - README 线上页面：9 个徽章正常显示，9 个导航锚点都能跳转。
- 未验证 / 被跳过（**全部真实运行路径都没跑过**）：
  - 依赖从未安装：没有执行 `uv sync`，**没有 `uv.lock`**；Python 3.13 与 VapourSynth / faster-whisper / ctranslate2 的兼容性未知。
  - `player/mpv_widget.py` 从未加载过真实 libmpv，所有 mpv 选项名、事件回调写法都是按文档写的，未实测。
  - 模型仓库名未核实（见第 5 节），`ModelSpec.revision` 全部为 None。
  - `beauty.glsl` 从未被 mpv 编译过。
  - `rife.vpy` 中 vs-mlrt 的 API 名、mpv 注入的变量名未核实。
  - lada-cli 的命令行参数和进度输出格式未核实，默认命令是猜的。
  - README 和计划里的性能数字全部是估算。
  - 用户个人电脑的具体显卡型号未知（待确认）。

## 3. 关键文件
- [inkplayer/app.py:25](inkplayer/app.py#L25) — 入口。`locale.setlocale(LC_NUMERIC, "C")` 必须在创建 QApplication 之后（第 30 行，libmpv 要求）；第 41 行捕获 libmpv 缺失的 OSError 并弹窗提示。
- [inkplayer/core/config.py:87](inkplayer/core/config.py#L87) — `AppConfig` 及各子配置 dataclass。配置为 JSON，存于 `%APPDATA%\Inkplayer\config.json`。`_from_dict`（第 108 行）负责缺省补齐、未知字段告警、类型错误抛 `ConfigError`。**新增配置项只需在 dataclass 里加带默认值的字段**。
- [inkplayer/core/cancellation.py:18](inkplayer/core/cancellation.py#L18) — `TaskContext`（`report()` 上报进度、`check_cancelled()` 抛 `TaskCancelled`）。不依赖 Qt，功能模块只依赖它。
- [inkplayer/core/tasks.py:60](inkplayer/core/tasks.py#L60) — `TaskManager.create()` 返回**未启动**的 `TaskHandle`，调用方连接信号后再 `start()`（第 33 行）。
- [inkplayer/core/gpu.py:63](inkplayer/core/gpu.py#L63) — `resolve_device("auto")` 以 ctranslate2 能否看到 CUDA 为准；`detect_nvidia_gpu()` 调 nvidia-smi，用于插帧后端的自动选择。
- [inkplayer/core/model_manager.py:31](inkplayer/core/model_manager.py#L31) — 模型注册表 `_SPECS`；`ensure_model()`（第 66 行）用 `huggingface_hub.snapshot_download` 下载，成功后写 `.complete` 标记。RIFE、lada 模型不在这里管理。
- [inkplayer/player/mpv_widget.py:33](inkplayer/player/mpv_widget.py#L33) — libmpv 嵌入（`wid=winId`），把 mpv 属性变化转成 Qt 信号；`_prepend_libmpv_dir()`（第 26 行）把 `third_party/mpv/` 或环境变量 `INKPLAYER_MPV_DIR` 加进 PATH；续播用 mpv 自带的 watch-later（第 56、86 行）。
- [inkplayer/ui/main_window.py:44](inkplayer/ui/main_window.py#L44) — 主窗口，所有功能在这里编排；`_run_task()`（第 281 行）同一时间只允许一个后台任务。
- [inkplayer/features/subtitles/service.py:47](inkplayer/features/subtitles/service.py#L47) — 字幕流程：模型准备 → 识别 → 写 SRT → 可选翻译 → 写双语 ASS；同语言跳过翻译；`subtitle_output_path()`（第 22 行）优先写视频同目录，不可写时写缓存目录。
- [inkplayer/features/subtitles/translate.py:52](inkplayer/features/subtitles/translate.py#L52) — `NllbTranslator`（按 CTranslate2 官方 NLLB 示例写法）；`OnlineTranslator`（第 94 行）用 `序号|文本` 协议，缺行直接报错（`parse_numbered_lines`，第 81 行），防止字幕错位。
- [inkplayer/features/subtitles/srt_writer.py:64](inkplayer/features/subtitles/srt_writer.py#L64) — 双语 ASS（译文大字在下、原文小字在上），`_escape_ass` 把原文花括号换成全角，防止注入样式标签。
- [inkplayer/features/beauty/beauty.glsl](inkplayer/features/beauty/beauty.glsl) + [controller.py:25](inkplayer/features/beauty/controller.py#L25) — `//!HOOK MAIN` 着色器，参数通过 `set glsl-shader-opts` 实时调整。
- [inkplayer/features/interpolation/rife.vpy](inkplayer/features/interpolation/rife.vpy) + [controller.py:52](inkplayer/features/interpolation/controller.py#L52) — vpy 是 `string.Template` 模板（只有 `$backend`、`$multiplier` 两个占位符）；控制器把渲染结果写到缓存目录，再 `vf add @inkinterp:vapoursynth=...`。
- [inkplayer/features/demosaic/lada_runner.py:69](inkplayer/features/demosaic/lada_runner.py#L69) — 子进程调用 lada，先写 `.partial.mp4`，成功后再改名；有独立监视线程负责取消；输出缓存键 = 源文件路径 + mtime 的哈希。
- [tests/](tests/) — 46 项单元测试，`conftest.py` 把 APPDATA 指向临时目录。
- [docs/PROGRESS.md](docs/PROGRESS.md) — 阶段状态和逐项验证清单，**每完成一项验证都要更新它**。

## 4. 已做决策与原因
- 用 libmpv 嵌入，不 fork mpv — 开发最快，AI 生态直接可用；放弃了 C++/Qt 方案（AI 集成成本高）和改 mpv 源码方案（维护成本最高）。
- lada 用子进程，**不要 `import lada`** — lada 是 AGPL-3.0，独立进程能让许可边界清晰；同时隔离它的 PyTorch 版本。命令由配置 `demosaic.command` 提供（每个参数一项，含 `{input}`/`{output}` 占位符），因为 lada-cli 参数尚未核实。
- 去马赛克离线处理，不做实时 — 检测加视频修复模型太重。"边处理边播"是后续可选功能，不是当前目标。
- 插帧走 mpv 的 vapoursynth 滤镜 — 帧不出 mpv 管线，开销最低。滤镜需要 CPU 内存中的帧，所以开启时把 hwdec 切到 `auto-copy-safe`，关闭时恢复（[controller.py:17](inkplayer/features/interpolation/controller.py#L17)）。
- 美颜第一阶段只做着色器 — 几乎零开销。瘦脸、大眼需要人脸关键点（MediaPipe），放后期。
- 配置用 JSON 而不是计划中的 TOML — 标准库能读也能写，不用加依赖。这是对已批准计划的偏离，已记录在 PROGRESS.md。**如要改成 TOML，先和用户确认**。
- 续播用 mpv 的 watch-later，不自己实现。
- AI 库（faster_whisper、ctranslate2、transformers、huggingface_hub）全部在函数内部延迟导入 — 让不装 AI 依赖时播放器也能启动，测试也不依赖它们。**保持这个约定**。
- 在线翻译只用标准库 `urllib`，不引入 openai SDK 或 httpx。
- 模型默认下载到 `%APPDATA%\Inkplayer\models\`，支持 HF 镜像（设置 → 通用）。
- git：仓库内单独设置了 `user.email = ChronicleL@users.noreply.github.com`（用户选择），全局只有 user.name。提交信息用英文祈使句，主题行 ≤72 字符，末尾带 `Co-Authored-By` 署名行。

## 5. 已知问题与踩过的坑
- 后台任务结果丢失（已修复）— 原先 `submit()` 先启动线程、再由调用方连接信号，任务很快结束时信号在连接前就发出了。现在改为 `create()` → 连接信号 → `start()`，已有回归测试 `tests/test_tasks.py`。**新增后台任务必须沿用这个顺序**。
- GLSL 参数名不能叫 `smooth` — 它是 GLSL 关键字，所以参数统一加了 `beauty_` 前缀。`tests/test_misc.py` 会检查控制器里的参数名和着色器文件是否一致。
- mpv 滤镜参数里的 Windows 路径 — 盘符的 `:` 会被当成分隔符，必须用 `mpv_quote()`（[controller.py:43](inkplayer/features/interpolation/controller.py#L43)）加长度前缀 `%N%`，N 是 **UTF-8 字节数**，不是字符数（中文路径会出错）。
- Windows 控制台是 GBK 编码 — 用 Python 打印含 emoji 或特殊字符的内容会抛 UnicodeEncodeError，需要设置 `PYTHONIOENCODING=utf-8`。
- 没装成包时测试导入失败 — 需要 `PYTHONPATH=.`；执行 `uv sync` 后项目会以可编辑模式安装，就不需要了。
- 字幕轨菜单只在 `file-loaded` 时重建 — 生成或加载外挂字幕后，"字幕轨"菜单里看不到新轨道（字幕本身已挂载显示），待改进。
- 去马赛克完成后播放的是缓存文件，不在播放列表里 — 此时"播完自动下一个"找不到后续项，待改进。
- 设置里修改插帧后端或倍数后，不会自动应用到已开启的插帧，需要关掉再打开，待改进。
- 美颜着色器在源分辨率上做 9×9 双边滤波，开销随分辨率增长；4K 下的开销待实测。
- 待确认的外部名称（都只是按记忆写的，**用之前先核实**）：
  - HF 仓库 `mobiuslabsgmbh/faster-whisper-large-v3-turbo`、`JustFrederik/nllb-200-distilled-600M-ct2-int8`；NLLB 的 ct2 仓库是否自带分词文件（若自带，可删掉 `nllb-200-tokenizer` 条目）。
  - vs-mlrt 的 `RIFEModel.v4_6`、`Backend.TRT(fp16=True)`、`Backend.ORT_CUDA(fp16=True)`；mpv vapoursynth 滤镜注入的 `video_in`、`container_fps`。
  - mpv 选项 `watch_later_dir`（旧名是 `watch-later-directory`）；`hwdec=auto-copy-safe` 在当前版本是否有效。
  - python-mpv 的 `event_callback("file-loaded")` 装饰器写法；`loadfile(path, start=...)` 在 mpv 0.38+ 是否需要 index 参数。
  - lada-cli 的参数和进度格式。
- 嵌入式 mpv 子窗口是否会吞掉键盘快捷键、拖放到视频区域是否被 mpv 自己处理：待确认。

## 6. 下一步
按顺序做；每做完一步就更新 PROGRESS.md，提交一次（一个逻辑变更一个提交）。
1. **装依赖**：执行 `uv sync --extra asr --extra translate`。如果 3.13 下装不上，改用 `uv python pin 3.12`，并把 `pyproject.toml` 里的 `requires-python` 收紧为 `>=3.12,<3.13`。把生成的 `uv.lock` 提交上去。
2. **跑测试**：执行 `uv run pytest`，预期 46 项全部通过。不通过时先修好再继续。
3. **验证播放内核**：下载 shinchiro 的 `mpv-dev-x86_64-*.7z`（需要带 VapourSynth 支持的构建），把 `libmpv-2.dll` 放到 `third_party/mpv/`，运行 `uv run inkplayer`。逐项勾选 PROGRESS.md 的"播放内核"清单：mp4/mkv/avi/flv/webm/mov 和 mp3/flac/aac/opus 都能播；`hwdec-current` 显示硬解生效；关闭后重开能续播；快捷键和拖放能用。
4. **验证字幕**：先核实模型仓库名，再固定 `revision`。先用 `whisper-small` + CPU 跑通一段已知内容的音频，再用 `whisper-large-v3-turbo` + CUDA。然后测离线翻译（NLLB）和在线翻译（真实 API）。双语 ASS 在 mpv 里显示要正常。
5. **验证美颜**：在 mpv 里加载 `beauty.glsl`，确认编译通过、滑杆实时生效；按 `i` 打开统计页，记录 1080p 下的帧耗时。
6. **验证插帧**：安装 VapourSynth（版本与 Python 匹配）、vs-mlrt、MVTools；核实 `rife.vpy` 里的 API 名称；记录 1080p 2x 的 `estimated-vf-fps` 和掉帧数，替换 README 里的估算值。
7. **验证去马赛克**：在独立虚拟环境安装 lada；确认 lada-cli 的参数和进度格式，更新 [config.py:76](inkplayer/core/config.py#L76) 的默认命令和 `_PROGRESS_RE`；用短片端到端测试，检查时长一致、音画同步。
8. 以上都通过后，再做第 5 节里的"待改进"项（字幕轨刷新、缓存文件与播放列表、设置变更即时生效），之后才考虑新功能（边处理边播、瘦脸大眼、模型管理界面、SHA256 校验）。

**给后续 agent 的约束**：
- 不要改技术栈或架构方向（见第 1、4 节），有异议先问用户。
- 不要把没实测的东西写成"已验证"或"实测通过"。README 顶部的状态徽章（"框架阶段 未实测"）和"46 项通过"这类数字，变化时要同步更新。
- 不要把模型、`libmpv-2.dll`、`config.json`（里面有明文 API Key）提交进仓库，也不要把 API Key 写进日志。
- 沟通用中文；用户的全局规则在 `~/.claude/CLAUDE.md`（11 条工程原则：外科手术式修改、先读再写、大声失败等）。

## 7. 新会话启动提示
"先读 HANDOFF.md 和 docs/PROGRESS.md，遵守第 4 节的决策和第 6 节末尾的约束，从第 6 节第 1 步（uv sync 并提交 uv.lock）开始，每完成一步更新 PROGRESS.md 并单独提交。"

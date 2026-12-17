# 交接文档
> 生成时间：2026-12-17 10:34　工作目录：InkPlayer 仓库根目录　仓库：https://github.com/ChronicleL/InkPlayer（public，分支 main，文档基于提交 `6806a3b`）

## 1. 目标
做一个 Windows 本地音视频播放器 InkPlayer：以 libmpv 为播放内核，Python + PySide6 做界面，集成语音识别字幕、字幕翻译、美颜、AI 插帧、去马赛克（成人视频打码区域修复）。

**当前阶段的"完成"判定**：
1. [docs/PROGRESS.md](docs/PROGRESS.md) 中 P6（人物美颜）、P7（智能分段去码）、P8（新界面）的"未验证 / 待核实"项全部勾选，并补上实测数据（尤其是人物美颜在 1080p 下的帧率和 CPU 占用）。
2. PROGRESS.md "已知问题"里的代码问题修掉或由用户明确决定保留。
3. README 里所有标"未测""待核实"的地方换成实测结果或明确结论。

和用户确定过、**不要擅自改动**的方向：
- 目标硬件以 NVIDIA 独显为主，无 N 卡时降级而不是不可用。用户的开发 / 测试机是 Windows 11 + RTX 4070 12GB。
- 技术栈 Python + PySide6 + libmpv（python-mpv 嵌入），**不 fork mpv 源码**，只用 shinchiro 编译好的 `libmpv-2.dll`。
- 翻译以离线 NLLB-200 为主，在线 OpenAI 兼容接口为可选。
- 去马赛克离线处理，lada 本体以子进程调用。

## 2. 当前状态
- 已完成：
  - P0–P5（基础播放、字幕与翻译、GLSL 美颜、插帧、lada 全片去码）已在 RTX 4070 上实测，数据见 PROGRESS.md。
  - P6 人物美颜：五官微调（瘦脸 / 大眼 / V 下巴 / 瘦鼻）、仅美颜人物（人物分割）、轻妆容（腮红 / 唇釉 / 眼妆）、内置预设 + 自定义存档。
  - P7 智能分段去码：抽帧扫描 → 只修复有码区间 → ffmpeg 拼接；独立任务队列窗口；输出写到源视频同目录。
  - P8 界面：PotPlayer 风格无边框窗口、深浅主题、SVG 图标、播放列表持久化、`InkPlayer.bat` 一键启动。
  - 2026-12-17 本次：把 README 和 PROGRESS.md 同步到 `6806a3b` 的代码状态，重写本交接文档。没有改任何代码。
- 已验证：
  - P0–P5 的逐项验证都由之前的会话在 RTX 4070 上完成，结论记录在 PROGRESS.md。本次没有重新验证。
  - 2026-12-17 在另一台开发机（Anaconda Python 3.13.9，无 OpenCV、无 libmpv、无 N 卡）上跑 `pytest`：64 项中 61 项通过，3 项因缺 `cv2` 失败（属于环境问题，不是代码问题）。
  - 2026-12-17 在同一台机器上屏蔽 `numpy` 导入后导入 `inkplayer.ui.main_window`，复现了"只装基础依赖无法启动"的问题（见第 5 节）。
- 未验证 / 被跳过：
  - 在装齐全部可选依赖的环境里，64 项测试是否全部通过：没有记录。
  - P6 人物美颜的性能（逐帧 CPU 处理），以及后加的人物分割、妆容效果：没有记录。
  - P7 智能分段的端到端结果和提速：提交记录显示跑过，但没有记录数据。
  - P8 新界面：没有截图或检查记录。
  - GLSL 着色器改版后的帧耗时：没有重测。
  - 在线翻译：没有用真实 API Key 测过。
  - MediaPipe 模型许可证、lada 检测模型权重在本进程加载的许可影响：没有核实。

## 3. 关键文件
- [inkplayer/ui/main_window.py](inkplayer/ui/main_window.py) — 无边框主窗口，所有功能在这里编排。`_sync_face_shaping`（第 552 行）决定是否挂载人物管线、按需下载 MediaPipe 模型；`_open_demosaic_dialog`（第 634 行）打开去码队列；`_run_task`（第 671 行）主窗口后台任务，同一时间只允许一个。
- [inkplayer/features/video_pipeline.py](inkplayer/features/video_pipeline.py) — `build_pipeline_script`（第 28 行）拼出 VapourSynth 脚本；`VideoPipelineController`（第 142 行）让人物美颜和插帧共用一个 `@inkpipe` 滤镜节点，`_sync`（第 179 行）负责重挂滤镜和切换 / 恢复 hwdec。
- [inkplayer/features/beauty/face_warp.py](inkplayer/features/beauty/face_warp.py) — `FaceBeautyProcessor`（第 386 行）：VapourSynth 里逐帧调用的 CPU 处理器（MediaPipe 关键点 + 人物分割 + 五官微调 + 妆容）。每 `DETECT_INTERVAL=2` 帧检测一次，结果用 EMA 平滑；参数每 80ms 最多从 `cache/beauty_warp.json` 读一次。
- [inkplayer/features/beauty/controller.py](inkplayer/features/beauty/controller.py) — GLSL 着色器参数（`shader_opts`，第 23 行，人物管线就绪时卸掉美白提亮）；`write_warp_params`（第 42 行）把人物层参数写进 JSON 供管线热更新。
- [inkplayer/features/beauty/presets.py](inkplayer/features/beauty/presets.py) — 预设和参数分组；`needs_face_pipeline`（第 176 行）判断是否需要人物管线。
- [inkplayer/features/beauty/beauty.glsl](inkplayer/features/beauty/beauty.glsl) — GPU 层着色器（参数名都带 `beauty_` 前缀）。
- [inkplayer/features/demosaic/smart_runner.py](inkplayer/features/demosaic/smart_runner.py) — `run_smart_demosaic`（第 152 行）三步流程；`resolve_ffmpeg`（第 42 行）查找 ffmpeg。
- [inkplayer/features/demosaic/scanner.py](inkplayer/features/demosaic/scanner.py) — 抽帧 + ONNX 检测；第 11 行顶层 `import numpy`（启动问题的根源）；`create_detector_session`（第 134 行）优先 CUDA，但实际装的是 CPU 版 onnxruntime。
- [inkplayer/features/demosaic/queue.py](inkplayer/features/demosaic/queue.py) — `DemosaicQueue`（第 43 行），独立于主窗口 `TaskManager` 的去码队列。
- [inkplayer/features/demosaic/lada_runner.py](inkplayer/features/demosaic/lada_runner.py) — lada 子进程；`resolve_executable`（第 59 行）从 PATH 和注册表 PATH 找可执行文件；`output_path_for`（第 95 行）生成 `<名>_demosaic.mp4`，重名递增。
- [inkplayer/features/interpolation/controller.py](inkplayer/features/interpolation/controller.py) — `render_script`（第 34 行）仍被管线用来生成"仅插帧"脚本；`InterpolationController`（第 52 行）现在只有测试在用。
- [inkplayer/player/mpv_widget.py](inkplayer/player/mpv_widget.py) — `get_property`（第 176 行）用属性访问读**运行时**属性，`set_property` 用 `_set_property`。不要改回 `mpv[name]`（那样读的是 `options/` 前缀的选项值，已踩过坑）。
- [inkplayer/core/gpu.py](inkplayer/core/gpu.py) — `ensure_cuda_dll_paths`（第 22 行）把虚拟环境里 `nvidia/*/bin` 加进 DLL 搜索路径，CUDA 12 / cuDNN 9 靠它找到。
- [inkplayer/core/model_manager.py](inkplayer/core/model_manager.py) — HF 模型注册表（已固定 revision）；`_ensure_binary_asset`（第 99 行）直链下载 MediaPipe 模型。
- [inkplayer/core/config.py](inkplayer/core/config.py) — `BeautyConfig`（第 64 行，`person_only` 默认 True）、`DemosaicConfig`（第 93 行，`mode` 默认 `smart`）、`AppConfig` 新增 `theme`、`custom_beauty`、`playlist`、`last_played`。
- [docs/PROGRESS.md](docs/PROGRESS.md) — 验证清单、已知问题、决策记录。**每做完一项验证或修复就更新它**。

## 4. 已做决策与原因
- 用 libmpv 嵌入，不 fork mpv — 开发最快，AI 生态直接可用。
- **美颜分两层**（P6 时从"只做着色器"扩展而来）— GLSL 着色器做全画面、零开销的磨皮锐化；需要人脸位置的五官微调、人物分割、妆容只能在 CPU 上逐帧算，放进 VapourSynth 管线。代价是性能未知，这是当前最大的风险。
- **人物美颜和插帧共用一个 VapourSynth 滤镜节点**（`VideoPipelineController`）— 按 `video_pipeline.py` 开头的说明，是为了共用同一个 mpv vf 节点与 hwdec 状态（hwdec 只切换、恢复一次）。没有记录过"两个滤镜串联"方案的对比测试。
- **去码改为独立队列、输出到源视频旁边** — 不阻塞播放器；结果文件用户能直接找到。放弃了 P5 时"缓存目录 + 自动切换播放"的方案。
- **智能分段为默认模式** — 只修有码区间，理论上比全片快；有码比例高时自动退回全片。
- VapourSynth 锁 R74–R79、PyAV 锁 `<17` — 分别为兼容 vs-mlrt 的 API 3 插件和 faster-whisper 的参数，**不要随意升级**。
- AI 库在函数内部延迟导入 — 原约定，目的是不装 AI 依赖时播放器也能启动。**`scanner.py` 违反了这个约定（顶层 import numpy），且会被主窗口间接导入**，见第 5 节。`face_warp.py` 也是顶层导入，但它只在 VapourSynth 脚本里加载，不影响主程序启动（已验证）。
- 配置用 JSON 不用 TOML（标准库能读写）；续播用 mpv watch-later；字幕写视频同目录。
- git：仓库内 `user.email = ChronicleL@users.noreply.github.com`。提交信息用英文祈使句，主题行 ≤72 字符，末尾带 `Co-Authored-By` 署名行。

## 5. 已知问题与踩过的坑
- **只执行 `uv sync`（不带可选依赖）无法启动** — `main_window` → `demosaic/queue` → `smart_runner` → `scanner` 顶层 `import numpy`，而 numpy 不在基础依赖。已复现。修法：把 numpy 加进基础依赖，或把导入挪进函数。修之前 README 已写明必须带可选依赖安装。
- **插帧有两份 RIFE 代码** — `rife.vpy`（仅插帧时）和 `video_pipeline.py` 内联字符串（与人物美颜同开时）。改一处必须同步另一处，建议合并。`InterpolationController` 类已无业务调用。
- **关掉「仅美颜人物」后妆容滑杆无效**（待确认是否有意）— `needs_face_pipeline()` 在 `person_only=False` 时只看五官参数，但 `face_warp.py` 支持不分割时上妆。
- **onnxruntime 未声明、实际是 CPU 版** — 由 faster-whisper 间接带入，智能扫描跑在 CPU 上。若要 GPU 扫描需改依赖（注意别和 ctranslate2 / vs-mlrt 的 CUDA 运行库冲突）。
- **ffmpeg 是隐性外部依赖** — 查找路径含硬编码的 `<盘>:\tools\ffmpeg\ffmpeg.exe`，换机器时注意。
- 后台任务必须先连接信号再 `start()`（`core/tasks.py`），否则快速完成的任务结果会丢。
- mpv 滤镜参数里的路径要用 `mpv_quote()` 加 `%N%` 前缀，N 是 UTF-8 **字节数**。
- GLSL 参数不能叫 `smooth`（GLSL 关键字）。
- VapourSynth 会往 root logger 挂一个不完整的日志桥接器，所以 `app.py` 让 `inkplayer` logger 不向上冒泡。
- `vsmlrt-tensorrt` 发行包里的 `vsort` 是 DirectML 版；`ort_cuda` 后端要用 `vsmlrt-cuda` 发行包。
- TensorRT 首次构建 engine 约 86 秒，之后有缓存。
- Windows 控制台是 GBK，Python 打印特殊字符要设 `PYTHONIOENCODING=utf-8`。

## 6. 下一步
按顺序做；每步完成后更新 PROGRESS.md 并单独提交。
1. 在 RTX 4070 机器上执行 `uv sync --all-extras` 和 `uv run pytest`，确认 64 项全部通过，结果记进 PROGRESS.md。
2. **测人物美颜性能**：1080p 视频，分别测"仅 GLSL""仅美颜人物""仅美颜人物 + 五官 + 妆容""再加插帧"四种组合，记录 `estimated-vf-fps`、掉帧数、CPU 占用。如果默认组合达不到实时，和用户讨论是否把 `person_only` 默认值改为关闭、降低检测分辨率或拉大 `DETECT_INTERVAL`。
3. 重测新版 GLSL 着色器的帧耗时（mpv 统计页按 `i`）。
4. **测智能分段去码**：找有码片段分布不同的样片，记录扫描耗时、命中区间是否准确、拼接处有无跳帧或音画错位、相比全片的总耗时；逐个试 4 档速度预设能否被 `lada-cli v0.11.0` 接受。
5. 修"只装基础依赖无法启动"（推荐把 numpy 的导入挪进函数，保持原约定），加一个测试防回归。
6. 和用户确认"关掉仅美颜人物后妆容无效"是否有意；不是的话修 `needs_face_pipeline`。
7. 合并两份 RIFE 代码，删除或改造 `InterpolationController`（先问用户）。
8. 界面检查：无边框拖动 / 最大化 / 置顶、多显示器、高 DPI、浅色主题可读性、播放列表里文件被删后的行为。
9. 核实 MediaPipe 模型许可；把 `selfie_segmenter` 的下载地址从 `latest` 换成固定版本。
10. 用户填 API Key 后测一次在线翻译。

**给后续 agent 的约束**：
- 不要改技术栈或第 1、4 节的方向，有异议先问用户。
- 不要把没实测的写成"已验证"；README 顶部的状态说明、测试数量、性能表要和实际同步。
- 不要提交模型、`libmpv-2.dll`、`config.json`（里面有明文 API Key 和观看记录路径），不要把 API Key 写进日志。
- 沟通用中文；用户的全局工程规则在 `~/.claude/CLAUDE.md`（外科手术式修改、先读再写、大声失败等）。

## 7. 新会话启动提示
"先读 HANDOFF.md 和 docs/PROGRESS.md，遵守第 4 节的决策和第 6 节末尾的约束，从第 6 节第 1 步（全量依赖下跑 pytest）开始，每完成一步更新 PROGRESS.md 并单独提交。"

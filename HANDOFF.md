# 交接文档
> 生成时间：2026-12-17 10:50　工作目录：InkPlayer 仓库根目录　仓库：https://github.com/ChronicleL/InkPlayer（public，分支 main）

## 1. 目标
做一个 Windows 本地音视频播放器 InkPlayer：以 libmpv 为播放内核，Python + PySide6 做界面，集成语音识别字幕、字幕翻译、美颜、AI 插帧、去马赛克（成人视频打码区域修复）。

**当前阶段的"完成"判定**：
1. [docs/PROGRESS.md](docs/PROGRESS.md) 中 P7（智能分段去码）、P8（新界面）以及 P6 剩余的效果验证项全部勾选，并补上实测数据。
2. PROGRESS.md "已知问题（未修）"里的事项修掉，或由用户明确决定保留。
3. README 里所有标"未测""待核实"的地方换成实测结果或明确结论。

和用户确定过、**不要擅自改动**的方向：
- 目标硬件以 NVIDIA 独显为主，无 N 卡时降级而不是不可用。用户的开发 / 测试机是 Windows 11 + RTX 4070 12GB。
- 技术栈 Python + PySide6 + libmpv（python-mpv 嵌入），**不 fork mpv 源码**，只用 shinchiro 编译好的 `libmpv-2.dll`。
- 翻译以离线 NLLB-200 为主，在线 OpenAI 兼容接口为可选。
- 去马赛克离线处理，lada 本体以子进程调用。

## 2. 当前状态
- 已完成：
  - P0–P5（基础播放、字幕与翻译、GLSL 美颜、插帧、lada 全片去码）已在 RTX 4070 上实测，数据见 PROGRESS.md。
  - P6 人物美颜：五官微调、仅美颜人物（人物分割）、轻妆容、预设 + 自定义存档。
  - P7 智能分段去码 + 独立任务队列；P8 PotPlayer 风格界面、深浅主题、播放列表持久化、`InkPlayer.bat`。
  - 2026-12-17 修复了 4 个问题（详见 PROGRESS.md "已修复"）：只装基础依赖无法启动；关掉「仅美颜人物」后妆容无效；插帧两份 RIFE 代码合并为唯一模板 `features/pipeline.vpy`；新增 `demosaic` 可选依赖组并更新 `uv.lock`。
  - 2026-12-17 做了一次全面代码审查（4 个方向并行），修掉最高优先级的 10 条（PROGRESS.md "第二批"）：退出时去码子进程残留、AI 字幕覆盖同名字幕、字幕挂错视频、翻译放在识别后检查、管线失败不回滚、分割模型下载后不加载、m2ts 时间戳、去码输出容器、进度条不能拖动、pythonw 下异常不可见。其余发现列在 PROGRESS.md "审查发现、尚未处理"。
  - 2026-12-17 接着修了审查发现的体验与正确性问题 19 条（PROGRESS.md "第三批"，15 个提交），涵盖字幕、美颜、去码、界面。暂缓 3 条需要真机验证的：去码两次编码、10bit/HDR/字幕轨/章节丢失、视频区鼠标事件。
- 已验证：
  - 2026-12-17 用户在 RTX 4070 个人电脑上确认人物美颜性能够用（没有具体帧率数据）。
  - 2026-12-17 在另一台开发机（Anaconda Python 3.13.9，无 libmpv、无 N 卡，OpenCV 装在临时目录）跑 `pytest`：**152 项全部通过**；不装 OpenCV 时 3 项失败、1 项跳过。
  - 所有新增的回归测试都确认过：对修复前的代码会失败，对修复后的代码会通过。
  - 用假播放内核在离屏模式下构建真实主窗口：窗口边缘缩放、左边缘不再打开文件对话框（`tests/test_window_frame.py`）。
  - mpv `end-file` 事件的结束原因字段，按下载的 python-mpv 1.0.8 源码核实（`MpvEventEndFile.ERROR == 4`）。
  - 统一管线模板用假 VapourSynth 实际执行，覆盖只插帧（三种后端）、只美颜、美颜 + MVTools、美颜 + RIFE 四类组合。
  - `uv lock` 后锁文件只多了新依赖组的声明，没有任何包的版本变化。
- 未验证 / 被跳过：
  - **合并后的 `pipeline.vpy` 没有在真实 mpv + VapourSynth 上跑过**（插帧和人物美颜都要重新开一次确认）。
  - **第二批 10 条修复都没在真实 mpv / lada / ffmpeg 上跑过**，尤其是：有任务时关闭窗口的确认框与进程树结束、webm 源输出 mkv 后 ffmpeg / lada 是否正常、m2ts 实际扫描结果、真实鼠标拖动进度条。
  - **第三批 19 条同样没在真实环境跑过**，尤其是：窗口四周新增的 6px 缩放边框外观、系统缩放 / 移动与贴边、坏文件的 `end-file` 报错与自动跳下一项、ffmpeg `-progress` 的真实进度、旧显卡的计算类型回退、真实视频上的人脸配对 / 漏检保留 / 拖进度重置。
  - 只执行 `uv sync`（不带可选依赖）后真正打开播放器：只验证了能导入主程序。
  - 个人电脑上装了 `demosaic` 依赖组后的全量测试结果。
  - 关掉「仅美颜人物」只开妆容的真实视频效果；人物分割、腮红、唇釉、眼妆的效果。
  - P7 智能分段去码的端到端结果和提速；4 档速度预设能否被 `lada-cli v0.11.0` 接受。
  - P8 新界面；新版 GLSL 着色器帧耗时；插帧 + 人物美颜同开时的帧率；在线翻译。
  - MediaPipe 模型许可、lada 检测模型权重在本进程加载的许可影响。

## 3. 关键文件
- [inkplayer/ui/main_window.py](inkplayer/ui/main_window.py) — 无边框主窗口，所有功能在这里编排。`_sync_face_shaping` 决定是否挂载人物管线并按需下载 MediaPipe 模型；`_open_demosaic_dialog` 打开去码队列；`_run_task` 是主窗口的后台任务，同一时间只允许一个。
- [inkplayer/features/pipeline.vpy](inkplayer/features/pipeline.vpy) — **人物美颜 + 插帧唯一的 VapourSynth 脚本模板**（`string.Template`，占位符 `$face_shaping`、`$face_model_path`、`$warp_params_path`、`$backend`、`$multiplier`）。改 RIFE / MVTools / 美颜接入只改这里。
- [inkplayer/features/video_pipeline.py](inkplayer/features/video_pipeline.py) — `build_pipeline_script`（第 31 行）校验参数并填充模板；`VideoPipelineController`（第 60 行）管理 `@inkpipe` 滤镜，`_sync`（第 97 行）重挂滤镜、切换 / 恢复 hwdec。
- [inkplayer/features/interpolation/controller.py](inkplayer/features/interpolation/controller.py) — 只剩常量、`resolve_backend`（第 16 行）和 `mpv_quote`（第 24 行）。
- [inkplayer/features/beauty/face_warp.py](inkplayer/features/beauty/face_warp.py) — `FaceBeautyProcessor`：VapourSynth 里逐帧调用的 CPU 处理器。每 `DETECT_INTERVAL=2` 帧检测一次 + EMA 平滑；参数每 80ms 最多从 `cache/beauty_warp.json` 读一次。不开「仅美颜人物」时只上妆，不做美白提亮。
- [inkplayer/features/beauty/presets.py](inkplayer/features/beauty/presets.py) — 预设与参数分组；`needs_face_pipeline`（第 177 行）：五官或妆容参数 > 0 就要人物管线，「仅美颜人物」+ 提亮参数也要。
- [inkplayer/features/beauty/controller.py](inkplayer/features/beauty/controller.py) — GLSL 着色器参数（人物管线就绪且开了「仅美颜人物」时卸掉美白提亮）；`write_warp_params` 写人物层参数。
- [inkplayer/features/demosaic/smart_runner.py](inkplayer/features/demosaic/smart_runner.py) — `run_smart_demosaic` 三步流程；`resolve_ffmpeg` 查找 ffmpeg。
- [inkplayer/features/demosaic/scanner.py](inkplayer/features/demosaic/scanner.py) — 抽帧 + ONNX 检测；numpy / cv2 只在 `prepare_yolo_batch`（第 111 行）里导入。
- [inkplayer/features/demosaic/queue.py](inkplayer/features/demosaic/queue.py)、[lada_runner.py](inkplayer/features/demosaic/lada_runner.py) — 独立去码队列；lada 子进程、可执行文件查找（含注册表 PATH）、输出命名 `<名>_demosaic.<扩展名>`（非 mp4 / mkv / mov 源改为 mkv）。
- [inkplayer/player/mpv_widget.py](inkplayer/player/mpv_widget.py) — `get_property` 用属性访问读**运行时**属性。不要改回 `mpv[name]`（那样读的是 `options/` 选项值，已踩过坑）。
- [inkplayer/core/gpu.py](inkplayer/core/gpu.py) — `ensure_cuda_dll_paths` 注册虚拟环境里 `nvidia/*/bin`，CUDA 12 / cuDNN 9 靠它找到。
- [pyproject.toml](pyproject.toml) — 可选依赖组 `asr` / `translate` / `interpolation` / `beauty` / `demosaic`。
- [tests/test_base_install.py](tests/test_base_install.py) — 屏蔽所有可选模块后导入主程序；新增可选依赖时要把它的模块名加进 `OPTIONAL_MODULES`。
- [tests/test_interpolation.py](tests/test_interpolation.py) — 用假 VapourSynth 执行 `pipeline.vpy` 的测试。
- [docs/PROGRESS.md](docs/PROGRESS.md) — 验证清单、已知问题、已修复、决策记录。**每做完一项验证或修复就更新它**。

## 4. 已做决策与原因
- 用 libmpv 嵌入，不 fork mpv — 开发最快，AI 生态直接可用。
- 美颜分两层 — GLSL 着色器做全画面、零开销处理；需要人脸位置的五官微调、人物分割、妆容在 VapourSynth 里逐帧用 CPU 算。用户已确认性能够用。
- 人物美颜和插帧共用一个 VapourSynth 滤镜节点和**一个模板** — 按 `video_pipeline.py` 开头的说明，是为了共用同一个 vf 节点与 hwdec 状态；模板合并是为了 RIFE / MVTools 逻辑只写一处。
- 去码改为独立队列、输出到源视频旁边；智能分段为默认模式，有码比例高时自动退回全片。
- 智能扫描用 CPU 版 onnxruntime — 与 faster-whisper 依赖的是同一个包，`onnxruntime-gpu` 同时安装会互相覆盖。
- **可选依赖只能在函数内导入** — 保证只装基础依赖时主程序能启动，由 `tests/test_base_install.py` 守护。
- VapourSynth 锁 R74–R79、PyAV 锁 `<17` — 分别为兼容 vs-mlrt 的 API 3 插件和 faster-whisper 的参数，**不要随意升级**。
- 配置用 JSON 不用 TOML；续播用 mpv watch-later；字幕写视频同目录。
- git：仓库内 `user.email = ChronicleL@users.noreply.github.com`。提交信息用英文祈使句，主题行 ≤72 字符，末尾带 `Co-Authored-By` 署名行。

## 5. 已知问题与踩过的坑
- 未修：lada 检测模型权重（AGPL-3.0）在本进程加载，许可影响待确认；MediaPipe 模型许可待核实；`selfie_segmenter` 下载地址用的是 `latest`；模型下载没有 SHA256 校验；ffmpeg 查找路径含硬编码 `<盘>:\tools\ffmpeg\ffmpeg.exe`，设置里不能指定。
- 后台任务必须先连接信号再 `start()`（`core/tasks.py`），否则快速完成的任务结果会丢。
- mpv 滤镜参数里的路径要用 `mpv_quote()` 加 `%N%` 前缀，N 是 UTF-8 **字节数**。
- GLSL 参数不能叫 `smooth`（GLSL 关键字）。
- `video_in` 没有帧率，MVTools 之前必须 `AssumeFPS`；RIFE 要补边到 32 的倍数。
- VapourSynth 会往 root logger 挂一个不完整的日志桥接器，所以 `app.py` 让 `inkplayer` logger 不向上冒泡。
- `vsmlrt-tensorrt` 发行包里的 `vsort` 是 DirectML 版；`ort_cuda` 后端要用 `vsmlrt-cuda` 发行包。TensorRT 首次构建 engine 约 86 秒。
- Windows 上 Git Bash 设置 `PYTHONPATH` 多个路径时要用冒号分隔（会被自动转换），用分号会失效。
- Windows 控制台是 GBK，Python 打印特殊字符要设 `PYTHONIOENCODING=utf-8`。

## 6. 下一步
按顺序做；每步完成后更新 PROGRESS.md 并单独提交。
1. 在 RTX 4070 机器上拉取最新代码，执行 `uv sync --all-extras` 和 `uv run pytest`，确认 152 项全部通过。
2. **回归验证合并后的管线**：在真实播放器里分别开"只插帧（trt / mvtools）""只人物美颜""人物美颜 + 插帧"，确认画面正常、帧率和合并前一致（P4 的基准是 1080p 2x `48 fps / 0 掉帧`）。顺便在没装 VapourSynth 的环境里开插帧，确认报错后勾选状态和 hwdec 都恢复原样。
3. 关掉「仅美颜人物」只开腮红 / 唇釉 / 眼妆，确认妆容生效、背景不变亮；再勾上「仅美颜人物」（删掉 `selfie_segmenter.tflite` 让它重新下载），确认下载完成后脖子和手臂也被提亮。
4. **测智能分段去码**：找有码片段分布不同的样片，记录扫描耗时、命中区间是否准确、拼接处有无跳帧或音画错位、相比全片的总耗时；逐个试 4 档速度预设。额外测：一个 `.webm` 源（应输出 `.mkv`）、一个 `.m2ts` 源；任务进行中关闭播放器，确认有确认框、任务管理器里 lada / ffmpeg 都已结束、源目录没有半成品。
5. 字幕：目录里先放一个同名 `.srt` 再生成，确认不被覆盖；生成期间切到别的视频；目标语言填 `zh-TW` 走一次离线翻译。
6. 只执行 `uv sync`（新建一个干净虚拟环境）后打开播放器播放一个视频。
7. 界面检查：四边拖动缩放与 6px 边框观感（不满意可改 `RESIZE_MARGIN`）、标题栏拖动与贴边分屏、最大化 / 置顶、全屏进出后状态、多显示器、150% / 200% 缩放下图标清晰度、浅色主题可读性；播放列表里放一个已删除和一个损坏的文件，确认有提示且连播继续；焦点在列表时 ↑↓ / 回车 / Delete。
8. 字幕与美颜第三批：纯音乐片段应提示"没有识别到语音"；在线翻译断网重试；两人同框、侧脸、拖进度时五官效果不错位不闪烁；提亮滑杆拉满不发白；滑杆在 0 附近来回拖不卡顿；字幕识别进行中开美颜，任务结束后模型自动下载。
9. 重测新版 GLSL 着色器帧耗时（mpv 统计页按 `i`）。
10. 核实 MediaPipe 模型许可；把 `selfie_segmenter` 下载地址换成固定版本；考虑在设置里加 ffmpeg 路径。
11. 用户填 API Key 后测一次在线翻译。
12. 之后按 PROGRESS.md "审查发现、尚未处理" 的顺序继续修（先体验与正确性，再性能），修之前和用户确认范围。

**给后续 agent 的约束**：
- 不要改技术栈或第 1、4 节的方向，有异议先问用户。
- 不要把没实测的写成"已验证"；README 顶部的状态说明、测试数量、性能表要和实际同步。
- 新增可选依赖时：写进 `pyproject.toml` 对应的组、只在函数内导入、把模块名加进 `tests/test_base_install.py`。
- 不要提交模型、`libmpv-2.dll`、`config.json`（里面有明文 API Key 和观看记录路径），不要把 API Key 写进日志。
- 沟通用中文；用户的全局工程规则在 `~/.claude/CLAUDE.md`（外科手术式修改、先读再写、大声失败等）。

## 7. 新会话启动提示
"先读 HANDOFF.md 和 docs/PROGRESS.md，遵守第 4 节的决策和第 6 节末尾的约束，从第 6 节第 1 步（拉最新代码、全量依赖下跑 pytest）开始，每完成一步更新 PROGRESS.md 并单独提交。"

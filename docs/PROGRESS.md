# 开发进度

> 最后更新：2026-12-15

## 阶段总览

| 阶段 | 内容 | 代码 | 本机验证 | 真实环境验证 |
|---|---|---|---|---|
| P0 | 技术验证：依赖兼容、libmpv、模型仓库核实 | - | - | 未开始 |
| P1 | 基础播放器 | 已完成框架 | UI 用假播放内核冒烟通过 | **已验证**（`libmpv v0.42` + 10 格式 + `d3d11va` + 续播） |
| P2 | 字幕生成与翻译 | 已完成框架 | 流程编排单测通过 | **部分已验证**（Whisper CPU/CUDA + NLLB 离线 + ASS 挂载通过；在线翻译未用真实 API Key 测试） |
| P3 | 美颜着色器 | 已完成框架 | 控制器单测通过 | **已验证**（mpv 编译无报错，1080p 实测 `0.04 ms/帧`） |
| P4 | 插帧 | 已完成框架 | 脚本生成/滤镜字符串单测通过 | **已验证**（`mvtools` 与 `RIFE TensorRT` 1080p 2x 均 `48 fps / 0 掉帧`） |
| P5 | 去马赛克 | 已完成框架 | 用假命令跑通进程管理单测 | 未验证（无 lada） |

"已完成框架"指代码已写全，但从未接触真实的 mpv / 模型 / 显卡运行过。

## 已验证（开发机：i5-13500H + Iris Xe，无 libmpv / AI 库）

- `pytest`：46 项全部通过，覆盖：
  - 配置：旧配置缺字段可加载、类型错误和损坏 JSON 明确报错
  - SRT/ASS：时间进位、花括号转义防样式注入、译文数量不一致报错
  - 翻译：在线结果缺行时报错（防字幕错位）、分批、离线语言代码映射
  - 插帧：mpv 选项长度前缀按 UTF-8 字节计算、生成的 vpy 可编译、开/关插帧正确恢复 hwdec
  - 去马赛克：用模拟 lada 的子进程验证进度解析、成功/失败/取消、缓存复用、取消和失败后不留半成品
  - 任务队列：快速完成的任务结果不丢失、回调在主线程执行、取消可达
  - 字幕流程：同语言跳过翻译、输出路径与命名
- UI 冒烟（PySide6 离屏 + 假播放内核）：主窗口/菜单/设置对话框可构建；轨道菜单、全屏切换、美颜/插帧开关、后台任务成功与失败路径正常。
- 冒烟中发现并修复：任务在信号连接前就结束会丢失结果（`core/tasks.py` 改为先连接后 `start()`，已加回归测试）。

## 未验证 / 待核实（P0 优先处理）

播放内核（`player/mpv_widget.py`，已实测）：
- [x] python-mpv 能否找到 `third_party/mpv/libmpv-2.dll`（实测 `mpv v0.42.0-269-gafd386480` 加载与 `MainWindow` 嵌入启动正常）
- [x] mpv 选项 `watch_later_dir`、`keep_open`、`log_handler` 写法是否正确；续播是否生效（实测 30s 视频关闭前 10.4s、重开自动续播至 10.7s）
- [x] `event_callback("file-loaded")`、`eof-reached` 观察是否按预期触发（实测 `file_loaded` 与 `end_reached` 信号均正常触发；并修复了 `get_property` / `tracks` 误读 `options/` 前缀的问题）
- [x] 嵌入后键盘快捷键是否被 mpv 子窗口吞掉；拖放到视频区域是否被 mpv 自己处理（实测焦点在 `MpvWidget` 时 `Space` 快捷键正常触发；`WS_EX_ACCEPTFILES` 为 `False`，拖放归 Qt 父窗口）
- [x] 主流格式逐个播放、`hwdec-current` 确认硬解生效（实测 `mp4 / mkv / avi / flv / webm / mov / mp3 / flac / aac / opus` 均正常加载，`1080p` 下 `hwdec-current=d3d11va`）

字幕（`features/subtitles/`，已实测离线流程）：
- [x] 依赖在 Python 3.13 下能否安装（`uv sync --all-extras` 在 Python 3.13.16 下安装通过；锁定 `av>=11,<17` 以兼容 `faster-whisper` 的 `metadata_errors` 参数，并通过 `nvidia-cublas-cu12` + `nvidia-cudnn-cu12` 补齐 CUDA 12 / cuDNN 9 DLL）
- [x] 模型仓库名核实：`mobiuslabsgmbh/faster-whisper-large-v3-turbo`、`Systran/faster-whisper-*`、`JustFrederik/nllb-200-distilled-600M-ct2-int8` 均已核实并已在 `core/model_manager.py` 固定 `revision`
- [x] NLLB 的 ct2 仓库是否自带分词文件（已核实自带 `sentencepiece.bpe.model` / `tokenizer.json` 等且 `transformers` 加载正常，已移除单独的 `nllb-200-tokenizer` 条目）
- [x] 真实音频识别效果、CUDA 和 CPU 两种设备都要跑（实测 8s/30s 英文 TTS 语音：`whisper-small` CPU 约 1x 实时、CUDA 1.42s；`whisper-large-v3-turbo` CUDA 30s 音频含加载 6.59s；NLLB 离线翻译与双语 `.ass` 在 mpv 挂载正常）
- [ ] 在线翻译用真实 API 测一次（未提供真实 API Key，仅单测覆盖；待用户填 Key 后验证）

美颜（`features/beauty/beauty.glsl`）：
- [x] 着色器能否被 mpv 编译；`//!PARAM` 与 `set glsl-shader-opts` 实时调参是否生效（实测零报错零警告，实时更新生效）
- [x] 1080p 下的帧耗时（RTX 4070 实测 `vo-passes` 中 `Inkplayer beauty` pass 平均 `39.03 us ≈ 0.04 ms/帧`）

插帧（`features/interpolation/`，已实测）：
- [x] libmpv 构建是否带 VapourSynth；VapourSynth 与 Python 版本匹配（实测 `libmpv-2.dll` 含 `VSScript`，`vapoursynth==79` 兼容 Python 3.13 且同时加载 API 4 的 `vapoursynth-mvtools==29` 与 API 3 的 `vs-mlrt v15.16`；R80+ 移除 API 3）
- [x] vs-mlrt API 名称（`RIFEModel.v4_6`、`Backend.TRT` / `ORT_CUDA`）与当前版本一致（已在 `D:\tools\vs-mlrt\vsmlrt.py` 核实，且 `core.trt` / `core.ort` 加载成功）
- [x] MVTools 对输入格式的要求；`AssumeFPS` 后 mpv 时间戳是否正确（已修复 `rife.vpy`：`video_in` 无帧率，需在 `FlowFPS` 前置 `AssumeFPS`；RIFE 需 `AddBorders`/`Crop` 补齐 32 倍数高度以支持 1080p；时间戳推进正常）
- [x] `hwdec=auto-copy-safe` 在当前 mpv 版本有效（实测开启切至 `d3d11va-copy`，关闭正确恢复 `['auto-safe']` / `d3d11va`）
- [x] RTX 4070 实测 1080p 2x 实时性能：`trt`（首次构建 engine 约 86s，缓存后秒开）与 `mvtools` 均实测 `estimated-vf-fps=48.0`、`frame-drop-count=0`（注：`vsmlrt-tensorrt` 分发包中的 `vsort` 为 DirectML 版，不含 `onnxruntime_providers_cuda.dll`，`ort_cuda` 需 `vsmlrt-cuda` 分发包）

去马赛克（`features/demosaic/lada_runner.py`）：
- [ ] lada-cli 实际参数、进度输出格式（当前按"数字%"尽力解析；已核实 `lada-cli v0.11.0` 支持 `--input`、`--output`、`--device cuda:0`、`--encoding-preset hevc-nvidia-gpu-hq` 与 `--mp4-fast-start`）
- [ ] 输出编码（NVENC）参数如何传给 lada
- [ ] 处理完切换播放后位置是否保持

## 已做决策与原因

- Python + PySide6 + libmpv，不 fork mpv：开发最快，AI 生态直接可用。
- 去马赛克离线处理 + 子进程调用 lada：模型太重无法实时；AGPL 许可边界清晰；依赖隔离。
- 插帧走 mpv 的 vapoursynth 滤镜：帧不出 mpv 管线，开销最低，SVP 同类做法。
- 美颜先只做着色器：几乎零开销；瘦脸/大眼需要人脸关键点，放后期。
- 配置用 JSON 而非计划中的 TOML：标准库可读可写，不新增依赖（偏离计划，特此记录）。
- 续播直接用 mpv 自带的 watch-later，不自己存。
- 字幕默认写在视频同目录：mpv 能自动加载，用户可复用。

## 计划中但尚未实现

- 模型下载的 SHA256 校验（目前依赖 HuggingFace 下载；待核实仓库后固定 revision）
- 字幕短片段合并
- 去马赛克"边处理边播"
- 瘦脸/大眼（MediaPipe 人脸关键点）
- 模型管理界面（查看/删除已下载模型）
- [x] `uv.lock`（已通过 `uv sync --all-extras` 生成并锁定）

## 下一步

1. 在个人电脑执行 `uv sync --extra asr --extra translate`，确认 Python 3.13 兼容性，提交生成的 `uv.lock`。
2. 放置 `libmpv-2.dll`，运行 `uv run inkplayer`，逐项勾选上面"播放内核"清单。
3. 核实模型仓库名，跑通字幕生成（先 CPU + whisper-small，再 CUDA + turbo）。
4. 美颜着色器在 mpv 中编译并调参。
5. 安装 VapourSynth + vs-mlrt，验证插帧并记录实测性能，替换 README / 计划中的"估算"数字。
6. 安装 lada，确认命令行参数并更新 `core/config.py` 中的默认命令。

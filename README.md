# InkPlayer (墨播 · AI 本地播放器)

<div align="center">

![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011%20x64-0078D6?logo=windows&logoColor=white)
![Python Version](https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?logo=python&logoColor=white)
![GUI](https://img.shields.io/badge/GUI-PySide6%20%28Qt6%29-41CD52?logo=qt&logoColor=white)
![Player Core](https://img.shields.io/badge/Core-libmpv-691F69?logo=mpv&logoColor=white)
![GPU](https://img.shields.io/badge/GPU-NVIDIA%20RTX%203060%2B%20%7C%20CUDA%2012-76B900?logo=nvidia&logoColor=white)
![ASR](https://img.shields.io/badge/ASR-faster--whisper-orange)
![Translate](https://img.shields.io/badge/Translate-NLLB--200%20%7C%20OpenAI%20Compatible-blue)
![Interpolation](https://img.shields.io/badge/Interpolation-VapourSynth%20%2B%20RIFE-purple)
![Status](https://img.shields.io/badge/Status-%E6%A0%B8%E5%BF%83%E5%8A%9F%E8%83%BD%E5%B7%B2%E5%AE%9E%E6%B5%8B%20RTX%204070-green)

**一款以 mpv 为播放内核的 Windows 本地音视频播放器，集成 AI 字幕、翻译、美颜、插帧与去马赛克**  
*主流格式硬解播放 · Whisper 离线识别字幕 · 双语字幕翻译 · 人物美颜与轻妆容 · RIFE 实时插帧 · 智能分段去马赛克*

[🛠️ 环境与核心库](#️-环境与核心库) • [✨ 特性亮点](#-特性亮点) • [📊 功能全景](#-功能全景) • [📦 快速开始](#-快速开始) • [🧩 可选组件安装](#-可选组件安装) • [🏗️ 目录结构](#️-目录结构) • [🧪 测试](#-测试) • [🔐 隐私与数据](#-隐私与数据) • [📄 许可与声明](#-许可与声明)

</div>

> **当前状态**：共 152 项单元测试。播放、字幕、GLSL 美颜、插帧、lada 全片去码已在 Windows 11 + NVIDIA RTX 4070 (12GB) 上实测（在线翻译未用真实 API Key 测）；人物美颜的性能已在同一台机器上确认够用。**智能分段去码、新界面，以及人物美颜的妆容 / 人物分割效果尚未记录完整验证**。逐项清单见 [docs/PROGRESS.md](docs/PROGRESS.md)。

---

## 🛠️ 环境与核心库

### 基础运行环境

| 项目 | 要求 | 说明 |
| :--- | :--- | :--- |
| **操作系统** | Windows 10 / 11 x64 | 播放内核使用 Windows 版 libmpv |
| **Python** | `3.12` / `3.13` | 已在 Python 3.13.16 实测通过（`av<17`、`vapoursynth<=79`） |
| **包管理** | [`uv`](https://docs.astral.sh/uv/) | 依赖声明在 `pyproject.toml`，`uv.lock` 已锁定全量依赖 |
| **显卡（推荐）** | NVIDIA RTX 3060 8GB 及以上，推荐 RTX 4070+ | AI 插帧、去马赛克、GPU 字幕识别依赖 CUDA |
| **显卡（降级）** | 无 NVIDIA / 核显 | 字幕走 CPU；插帧降级为 MVTools；去马赛克不建议使用 |
| **CUDA 运行库** | CUDA 12 + cuDNN 9 | 已纳入 Windows `asr` / `translate` 依赖（`nvidia-cublas-cu12` / `nvidia-cudnn-cu12`），无需单独安装系统 CUDA |
| **内存 / 磁盘** | 16GB 内存；模型约 2–5GB 空间 | 视启用的模型大小而定 |

### 外部组件（不通过 pip 安装）

| 组件 | 用途 | 是否必需 | 获取方式 |
| :--- | :--- | :--- | :--- |
| `libmpv-2.dll` | 解码、渲染、硬件解码、字幕渲染 | **必需** | [shinchiro/mpv-winbuild-cmake](https://github.com/shinchiro/mpv-winbuild-cmake/releases)，放到 `third_party/mpv/` |
| vs-mlrt | RIFE 插帧推理（TensorRT / ONNX Runtime CUDA），自带 RIFE 模型 | NVIDIA 插帧 | [AmusementClub/vs-mlrt](https://github.com/AmusementClub/vs-mlrt/releases)，用环境变量 `INKPLAYER_VSMLRT_DIR` 指向解压目录；`ort_cuda` 后端需下载 `vsmlrt-cuda` 版 |
| lada | 去马赛克（检测 + 视频修复），独立进程调用 | 去马赛克时必需 | [ladaapp/lada](https://github.com/ladaapp/lada)（已验证 `lada-cli v0.11.0`），建议独立虚拟环境 |
| ffmpeg | 智能分段去码时切割有码片段、拼回整片 | 智能分段去码必需 | 放到 PATH，或 `<任意盘>:\tools\ffmpeg\ffmpeg.exe` |

> VapourSynth（R74–R79）和 MVTools 现在通过 `uv sync --extra interpolation` 以 pip 包安装，不再需要单独安装。

### 核心依赖库一览

| 模块 | 依赖库 | 用途说明 |
| :--- | :--- | :--- |
| **界面** | `PySide6` | 主窗口、控制栏、播放列表、设置面板、后台任务信号 |
| **播放内核** | `python-mpv` | libmpv 的 Python 绑定，通过窗口句柄嵌入 Qt |
| **语音识别** | `faster-whisper`（含 `ctranslate2` / `PyAV` / `huggingface_hub`） | Whisper 推理、直接读取音视频、内置 Silero VAD、模型下载 |
| **离线翻译** | `ctranslate2` / `transformers` / `sentencepiece` | NLLB-200 推理与分词 |
| **在线翻译** | `urllib`（Python 内置） | 调用 OpenAI 兼容 `/chat/completions` 接口，无额外依赖 |
| **插帧** | `vapoursynth`（R74–R79）/ `vapoursynth-mvtools` | 插帧与人物美颜共用的 VapourSynth 管线；MVTools 运动补偿 |
| **人物美颜** | `mediapipe` / `opencv-python-headless` / `numpy` | 人脸 478 点关键点、人物前景分割、局部液化与妆容合成 |
| **智能去码扫描** | `onnxruntime` / `opencv` / `numpy` / `av` | 抽帧跑马赛克检测模型（`onnxruntime` 为 CPU 版，与 faster-whisper 共用，不要换成 `onnxruntime-gpu`） |
| **配置 / 日志** | `json` / `logging`（Python 内置） | 用户目录 JSON 配置、结构化日志 |
| **测试** | `pytest` | 单元测试（不依赖 libmpv、模型和显卡；部分测试需要 OpenCV） |

可选依赖分组（`pyproject.toml`）：`asr`、`translate`、`interpolation`、`beauty`、`demosaic`。推荐 `uv sync --all-extras` 一次装齐；只装基础依赖（`uv sync`）也能启动播放器，对应功能在用到时才需要。

### AI 模型来源

| 功能 | 模型 | 来源 | 许可 |
| :--- | :--- | :--- | :--- |
| 语音识别 | Whisper large-v3-turbo（默认）/ medium / small | HuggingFace：`mobiuslabsgmbh/faster-whisper-large-v3-turbo`、`Systran/faster-whisper-*` | MIT |
| 语音活动检测 | Silero VAD | faster-whisper 内置 | MIT |
| 离线翻译 | NLLB-200 distilled 600M（CT2 int8） | HuggingFace：`JustFrederik/nllb-200-distilled-600M-ct2-int8`（自带分词文件） | CC-BY-NC-4.0 |
| 插帧 | RIFE v4.6 | 随 vs-mlrt 发行包 | MIT |
| 人脸关键点 | MediaPipe Face Landmarker（`face_landmarker.task`） | Google 官方 `storage.googleapis.com/mediapipe-models` | 待核实（推测 Apache-2.0） |
| 人物分割 | MediaPipe Selfie Segmenter（`selfie_segmenter.tflite`） | 同上 | 待核实（推测 Apache-2.0） |
| 去码扫描 | lada 马赛克检测 v4-fast（ONNX） | HuggingFace：`LIGA1998/Lada-ONNX` | AGPL-3.0 |
| 去马赛克修复 | YOLO 检测 + BasicVSR++ 修复（可选 DeepMosaics） | 随 lada 安装 | AGPL-3.0 |

> HuggingFace 仓库与 `revision` 已在 `inkplayer/core/model_manager.py` 核实并固定；MediaPipe 两个模型是直接 URL 下载，`selfie_segmenter` 用的是 `latest` 路径，没有固定版本。所有模型在首次使用时自动下载，国内网络可在设置中填 `https://hf-mirror.com`（只对 HuggingFace 模型生效）。

### 性能实测（RTX 4070 12GB / 1080p）

| 功能 | 运行位置 | 实测表现 |
| :--- | :--- | :--- |
| 基础播放 | mpv 硬解（`d3d11va`） | 1080p H.264 硬解正常；`mp4/mkv/avi/flv/webm/mov` 与 `mp3/flac/aac/opus` 均可播放 |
| 美颜着色器 | GPU（`libplacebo`） | 早期版本 `Inkplayer beauty` pass 平均 **0.039 ms/帧**；之后改为宽步长双边滤波 + 去油光，新版本**未重测** |
| 人物美颜（五官微调 / 仅美颜人物 / 妆容） | CPU（VapourSynth 内 MediaPipe + OpenCV） | 实测流畅够用（未记录具体帧率）。"仅美颜人物"默认开启，会走这条逐帧 CPU 路径 |
| RIFE 2x 插帧 | TensorRT FP16 | 1080p 24→48 fps **满帧 48.0 fps / 0 掉帧**（首次构建 engine ~86s，缓存后秒开）；`mvtools` 同样 **48.0 fps / 0 掉帧** |
| 字幕识别 large-v3-turbo | CUDA FP16 | 30s 音频含模型冷加载共 **6.59s**（纯推理远高于实时） |
| 字幕识别 small | CPU INT8 | 30s 音频含模型加载共 **28.80s**（约 1.0x 实时）；8s 音频 CUDA 仅 **1.42s** |
| NLLB 600M 翻译 | CUDA | 8s 字幕含首次加载+翻译共 **10.35s**（单句 CUDA 翻译远快于识别） |
| 去马赛克（lada 全片） | CUDA（`hevc-nvidia-gpu-hq`） | 1080p 3s 视频端到端处理耗时 **11.01s**（离线，约 0.27x 实时，音画完整同步） |
| 智能分段去码 | 扫描 CPU（onnxruntime）+ 修复 CUDA | **未测**（扫描耗时、相比全片的提速都没有记录） |

---

## ✨ 特性亮点

- 🎬 **mpv 内核本地播放**
  - **主流格式全覆盖**：基于 libmpv / FFmpeg，支持 `mp4 / mkv / avi / mov / flv / webm / wmv / ts / rmvb` 及 `mp3 / flac / aac / m4a / opus / ogg / wav / ape`，默认 `auto-safe` 硬件解码。
  - **播放体验**：播放列表（关闭后记住列表和上次播放的文件）、上一项 / 下一项、拖放打开、音轨 / 字幕轨切换、倍速、静音、截图、全屏、窗口置顶，以及基于 mpv `watch-later` 的自动续播。
  - **PotPlayer 风格界面**：无边框窗口，左上角「InkPlayer」按钮打开主菜单，深色 / 浅色主题一键切换，SVG 矢量图标。

- 📝 **AI 字幕生成与翻译**
  - **离线识别**：`faster-whisper` + Silero VAD，NVIDIA 显卡上 FP16 推理，无显卡时自动降级为 CPU INT8。
  - **双语字幕**：识别后可一键翻译，生成「译文大字 + 原文小字」的 ASS 双语字幕；离线使用 NLLB-200，也可切换到任意 OpenAI 兼容接口。
  - **即生成即加载**：字幕写在视频同目录（`<文件名>.<语言>.srt / .ass`），生成后自动挂载，下次打开由 mpv 自动加载；源语言与目标语言相同时自动跳过翻译。

- 💄 **轻美颜、轻妆容与自然微调**（两层实现）
  - **GPU 着色器层**：YCbCr 肤色掩码 + 宽步长双边滤波磨皮 + 去油光 + 美白 / 冷白 / 红润 / 立体提亮 / 对比度 + 非肤色锐化，实时调参。
  - **CPU 人物层**（VapourSynth 内 MediaPipe + OpenCV，与插帧共用一个滤镜节点）：
    - **仅美颜人物**（默认开启）：人物前景分割，只提亮人物皮肤，背景墙面保持原画。
    - **轻妆容**：眼下 / 苹果肌腮红、渐变唇釉、外眼角眼妆。
    - **五官微调**：瘦脸、大眼、V 下巴、瘦鼻，幅度有上限，避免变形。
  - **预设**：内置多套预设（如「纯欲 · 仅美颜人物」）和一键复位；调好后可「存为自定义」，下次直接加载。
  - 人物层首次使用时自动下载 MediaPipe 模型。只开妆容、不开「仅美颜人物」时只做人脸定位，不跑人物分割。

- 🎞️ **AI 插帧**
  - **帧不出管线**：通过 mpv 的 `vapoursynth` 滤镜接入 vs-mlrt RIFE，TensorRT FP16 推理，支持 2–4 倍帧率。
  - **自动降级**：无 NVIDIA 显卡时切换到 MVTools 运动补偿；状态栏实时显示输出帧率与掉帧数。

- 🧹 **去马赛克任务队列**
  - **独立窗口、按序导出**：可拖入多个视频排队处理，不占用播放器；每个任务显示进度，可取消，取消或失败不留半成品文件。
  - **智能分段（默认）**：先抽帧扫描出有码区间，只把这些区间交给 lada 修复，再用 ffmpeg 拼回整片；没有马赛克时直接跳过，有码比例过高时自动改为全片处理。也可手动选「全片扫描去码」。
  - **导出到原视频旁边**：输出 `<文件名>_demosaic.<扩展名>`（mp4 / mkv / mov 保留原扩展名，webm、rmvb、avi、ts 等装不下重编码视频的格式改为 `.mkv`），重名时递增为 `_2`、`_3`，不覆盖已有文件；完成后可在队列窗口直接播放或打开所在文件夹。
  - **速度预设**：设置里可选 HEVC NVENC 高画质 / 均衡、H.264 NVENC 极速，以及 DeepMosaics 轻量修复。

---

## 📊 功能全景

所有菜单都在左上角「InkPlayer」按钮的主菜单里：

| 菜单 | 核心职责 | 关键特性 |
| :--- | :--- | :--- |
| **文件** | 打开与设置 | 多文件打开 · 拖放 · 设置 · 退出 |
| **播放** | 播放控制 | 播放暂停 · 停止 · 上一项 / 下一项 · 快进快退 · 音量 · 静音 · 全屏 · 截图 · 音轨切换 |
| **字幕** | 字幕管理 | 加载字幕文件 · AI 生成字幕 · AI 生成双语字幕 · 字幕轨切换 |
| **画面与 AI** | 画面增强 | 轻美颜开关 · 美颜参数与预设 · AI 插帧开关 · 去马赛克任务队列 · 深色 / 浅色主题 |
| **设置** | 全局设置 | 模型下载地址 · 硬解 · 截图目录 · 字幕与翻译 · 插帧后端与倍数 · 去马赛克命令、模式与速度预设 |

**快捷键**：`空格` 播放/暂停 · `← →` 快退/快进 5 秒 · `↑ ↓` 音量 · `M` 静音 · `F` 全屏 · `Esc` 退出全屏 · `S` 截图 · `Ctrl+O` 打开文件

**播放列表有焦点时**：`↑ ↓` 选择 · `回车` 播放 · `Delete` 移除（不再触发音量快捷键）

---

## 📦 快速开始

### 1. 克隆仓库并安装依赖

```powershell
git clone https://github.com/ChronicleL/InkPlayer.git
cd InkPlayer

# 完整安装（推荐）：播放器 + 字幕识别 + 离线翻译 + 插帧 + 人物美颜 + 智能去码
uv sync --all-extras

# 或按需安装
uv sync --extra asr --extra translate --extra interpolation --extra beauty --extra demosaic

# 只装播放器本身
uv sync
```

### 2. 放置 libmpv

从 [shinchiro/mpv-winbuild-cmake Releases](https://github.com/shinchiro/mpv-winbuild-cmake/releases) 下载 `mpv-dev-x86_64-*.7z`，解压出 `libmpv-2.dll` 放到 `third_party/mpv/`。也可以用环境变量 `INKPLAYER_MPV_DIR` 指向其他目录。

### 3. 启动

```powershell
uv run inkplayer                 # 或直接双击根目录 InkPlayer.bat 静默启动
uv run inkplayer D:\video.mkv    # 直接打开文件
```

---

## 🧩 可选组件安装

### 插帧

1. 执行 `uv sync --extra interpolation` 会自动安装 **VapourSynth R74–R79**（因 `vs-mlrt` 插件为 API 3，R80+ 已不再兼容）与 **MVTools**（API 4）。
2. NVIDIA 显卡：解压 **vs-mlrt**（TensorRT 版，含 RIFE 模型）并设置环境变量 `INKPLAYER_VSMLRT_DIR` 指向该目录。
3. 确认所用 `libmpv-2.dll` 构建启用了 VapourSynth 支持（shinchiro 官方构建已包含）。
4. 在「设置 → 插帧」选择后端（`auto` / `trt` / `ort_cuda` / `mvtools`）和帧率倍数。

### 人物美颜（五官微调 / 仅美颜人物 / 轻妆容）

1. 执行 `uv sync --extra beauty`（安装 MediaPipe 与 OpenCV），并确保插帧依赖已安装（人物美颜跑在 VapourSynth 管线里）。
2. 首次开启时自动下载 `face_landmarker.task` 和 `selfie_segmenter.tflite` 到 `%APPDATA%\Inkplayer\models\face-landmarker\`。
3. 只想用零开销的 GPU 着色器美颜时，在美颜面板关掉「仅美颜人物」，并把五官微调（瘦脸、大眼、V 下巴、瘦鼻）滑杆归零。

### 去马赛克

1. lada 单独安装（建议独立虚拟环境，避免与本项目依赖冲突）。程序会依次在 PATH、注册表中的系统 / 用户 PATH 里查找 `lada-cli`。找不到时，在「设置 → 去马赛克」里填写完整路径，**每行一个参数**，`{input}` / `{output}` 为占位符：

   ```text
   C:\tools\lada\venv\Scripts\lada-cli.exe
   --input
   {input}
   --output
   {output}
   ```

2. 智能分段模式还需要 `uv sync --extra demosaic`（抽帧扫描用）和 **ffmpeg**（见上方外部组件表）。
3. 在「设置 → 去马赛克」可选择处理模式（智能分段 / 全片）、扫描步长和速度预设。
4. 从主菜单「画面与 AI → 去马赛克任务队列」打开队列窗口，添加或拖入视频即可。结果导出到原视频同目录 `<文件名>_demosaic.<扩展名>`。

> 智能分段首次使用时会自动下载马赛克检测模型（`LIGA1998/Lada-ONNX`）。

### 模型手动放置

无法联网时，可把 HuggingFace 模型手动放到 `%APPDATA%\Inkplayer\models\<key>\`，并在该目录创建空文件 `.complete`，程序将不再下载。`key` 见 `inkplayer/core/model_manager.py`（如 `whisper-large-v3-turbo`、`nllb-200-distilled-600m-ct2`、`demosaic-detector-v4-fast`）。MediaPipe 的两个模型文件直接放进 `models\face-landmarker\` 即可。

---

## 🏗️ 目录结构

```text
InkPlayer/
├── InkPlayer.bat                   # 双击启动（无控制台窗口）；首次运行自动 uv sync --all-extras
├── pyproject.toml                  # 依赖声明与可选依赖 asr / translate / interpolation / beauty / demosaic、pytest 配置
├── uv.lock                         # 锁定的全量依赖版本
├── README.md
├── HANDOFF.md                      # 交接文档（给后续开发会话）
├── docs/
│   └── PROGRESS.md                 # 开发进度、已验证 / 未验证清单、已知问题、决策记录
├── third_party/
│   └── mpv/                        # 放置 libmpv-2.dll（不进仓库）
├── inkplayer/
│   ├── app.py                      # 入口：日志（隔离 VapourSynth 的 root logger）、配置、主窗口
│   ├── core/
│   │   ├── config.py               # 用户目录 JSON 配置（缺省补齐、类型校验）
│   │   ├── cancellation.py         # 任务进度上报与取消（无 Qt 依赖）
│   │   ├── tasks.py                # 后台任务线程 + Qt 信号回传
│   │   ├── gpu.py                  # NVIDIA / CUDA 探测、CUDA DLL 搜索路径注册
│   │   └── model_manager.py        # 模型注册表、HuggingFace 与直链下载
│   ├── player/
│   │   └── mpv_widget.py           # libmpv 嵌入 Qt、属性/事件转信号、续播
│   ├── ui/
│   │   ├── main_window.py          # 无边框主窗口：主菜单、状态栏、功能编排
│   │   ├── title_bar.py            # 顶栏：品牌主菜单按钮、拖动、置顶 / 主题 / 窗口按钮
│   │   ├── theme.py                # 深色 / 浅色主题样式与 SVG 图标
│   │   ├── control_bar.py          # 播放控制栏
│   │   ├── playlist.py             # 播放列表（持久化）
│   │   ├── settings_dialog.py      # 设置对话框（含去码速度预设）
│   │   ├── beauty_panel.py         # 美颜面板：预设、自定义存档、仅美颜人物、分组滑杆
│   │   └── demosaic_dialog.py      # 去马赛克任务队列窗口
│   └── features/
│       ├── video_pipeline.py       # 填充管线模板、挂载 @inkpipe 滤镜、切换与恢复 hwdec
│       ├── pipeline.vpy            # 人物美颜 + 插帧共用的唯一 VapourSynth 脚本模板
│       ├── subtitles/
│       │   ├── asr.py              # faster-whisper 识别
│       │   ├── translate.py        # NLLB 离线翻译 / OpenAI 兼容在线翻译
│       │   ├── srt_writer.py       # SRT 与双语 ASS 输出
│       │   └── service.py          # 识别 → 字幕 → 翻译 流程编排
│       ├── beauty/
│       │   ├── beauty.glsl         # mpv 美颜着色器（GPU 层）
│       │   ├── controller.py       # 着色器调参、人物层参数写入 beauty_warp.json
│       │   ├── face_warp.py        # MediaPipe 关键点 / 人物分割、五官微调、妆容（CPU 层）
│       │   └── presets.py          # 美颜预设与参数分组
│       ├── interpolation/
│       │   └── controller.py       # 插帧后端选择、mpv 选项转义
│       └── demosaic/
│           ├── lada_runner.py      # lada 子进程调用、进度解析、可执行文件查找、输出命名
│           ├── scanner.py          # 抽帧 + ONNX 检测马赛克区间
│           ├── smart_runner.py     # 智能分段：扫描 → 分段修复 → ffmpeg 拼接
│           └── queue.py            # 去码任务队列（独立于主窗口任务）
└── tests/                          # pytest 单元测试（152 项）
```

---

## 🧪 测试

```powershell
uv run pytest
```

共 152 项，覆盖只装基础依赖能否启动、配置兼容、字幕格式与时间轴修正、翻译预检 / 重试 / 失败回退、人脸跟踪与提亮溢出、插帧 / 人物美颜管线模板（用假 VapourSynth 实际执行）与失败回滚、去马赛克进程管理（含退出时结束进程树）、ffmpeg 进度与智能分段逻辑、进度条拖动、播放列表键盘、窗口边缘缩放、高 DPI 图标、未捕获异常处理、美颜参数、后台任务信号等。**不需要 libmpv、模型文件和显卡**，但其中 4 项需要 OpenCV（`beauty` 或 `demosaic` 可选依赖），没装时会失败或跳过。真实环境的验证清单见 [docs/PROGRESS.md](docs/PROGRESS.md)。

---

## 🔐 隐私与数据

- **全部本地处理**：字幕识别、离线翻译、美颜、插帧、去马赛克都在本机运行；只有启用在线翻译时，字幕文本才会发送到你配置的 API。
- **本地数据位置**（均在 `%APPDATA%\Inkplayer\`，不会同步到仓库）：

  | 路径 | 内容 |
  | :--- | :--- |
  | `config.json` | 配置；**在线翻译 API Key 以明文保存于此**，还包含播放列表和上次播放文件的完整路径，请勿分享该文件 |
  | `logs/inkplayer.log` | 运行日志（不记录 API Key） |
  | `models/` | 下载的 AI 模型 |
  | `cache/` | VapourSynth 管线脚本、人物美颜参数（`beauty_warp.json`）、无法写入视频目录时的字幕 |
  | `watch_later/` | mpv 续播记录 |

- **写到视频旁边的文件**：生成的字幕（`<文件名>.<语言>.srt / .ass`）和去码结果（`<文件名>_demosaic.<扩展名>`）都写在原视频同目录。

- **仓库隔离**：`.gitignore` 已排除 `third_party/mpv/` 下的二进制、`models/`、虚拟环境与缓存。

---

## 📄 许可与声明

- shinchiro 的 libmpv 构建为 **GPL**，分发本程序时需遵守 GPL。
- lada 为 **AGPL-3.0**，本项目以独立进程调用 lada 做修复，不导入其代码；但智能分段扫描会在本进程里加载 lada 的检测模型权重（AGPL-3.0），对分发许可的影响待确认。
- MediaPipe 模型的许可待核实。
- NLLB-200 为 **非商用许可（CC-BY-NC-4.0）**，商用需换用其他翻译模型或在线 API。
- 去马赛克模型是按画面**生成**补全内容，不能还原被打码的真实信息。请仅处理你有权处理的视频，并遵守所在地法律法规。

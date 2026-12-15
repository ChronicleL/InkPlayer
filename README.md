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
![Status](https://img.shields.io/badge/Status-%E5%B7%B2%E5%AE%9E%E6%B5%8B%20RTX%204070-brightgreen)

**一款以 mpv 为播放内核的 Windows 本地音视频播放器，集成 AI 字幕、翻译、美颜、插帧与去马赛克**  
*主流格式硬解播放 · Whisper 离线识别字幕 · 双语字幕翻译 · GPU 实时美颜 · RIFE 实时插帧 · 后台去马赛克*

[🛠️ 环境与核心库](#️-环境与核心库) • [✨ 特性亮点](#-特性亮点) • [📊 功能全景](#-功能全景) • [📦 快速开始](#-快速开始) • [🧩 可选组件安装](#-可选组件安装) • [🏗️ 目录结构](#️-目录结构) • [🧪 测试](#-测试) • [🔐 隐私与数据](#-隐私与数据) • [📄 许可与声明](#-许可与声明)

</div>

> **当前状态**：单元测试 49 项通过；已在 Windows 11 + NVIDIA RTX 4070 (12GB) 上完成真实 `libmpv` / `VapourSynth` / `RIFE TensorRT` / `Whisper + NLLB` / `lada` 联调验证（仅在线翻译未用真实 API Key 测试）。逐项验证清单见 [docs/PROGRESS.md](docs/PROGRESS.md)。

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
| VapourSynth | mpv 插帧滤镜的脚本运行时 | 插帧时必需 | [vapoursynth/vapoursynth](https://github.com/vapoursynth/vapoursynth/releases)，版本需匹配 Python |
| vs-mlrt | RIFE 插帧推理（TensorRT / ONNX Runtime CUDA），自带 RIFE 模型 | NVIDIA 插帧 | [AmusementClub/vs-mlrt](https://github.com/AmusementClub/vs-mlrt/releases) |
| MVTools | 运动补偿插帧（CPU 降级方案） | 无 N 卡插帧 | VapourSynth 插件 |
| lada | 去马赛克（检测 + 视频修复），独立进程调用 | 去马赛克时必需 | [ladaapp/lada](https://github.com/ladaapp/lada)，建议独立虚拟环境 |

### 核心依赖库一览

| 模块 | 依赖库 | 用途说明 |
| :--- | :--- | :--- |
| **界面** | `PySide6` | 主窗口、控制栏、播放列表、设置面板、后台任务信号 |
| **播放内核** | `python-mpv` | libmpv 的 Python 绑定，通过窗口句柄嵌入 Qt |
| **语音识别** | `faster-whisper`（含 `ctranslate2` / `PyAV` / `huggingface_hub`） | Whisper 推理、直接读取音视频、内置 Silero VAD、模型下载 |
| **离线翻译** | `ctranslate2` / `transformers` / `sentencepiece` | NLLB-200 推理与分词 |
| **在线翻译** | `urllib`（Python 内置） | 调用 OpenAI 兼容 `/chat/completions` 接口，无额外依赖 |
| **配置 / 日志** | `json` / `logging`（Python 内置） | 用户目录 JSON 配置、结构化日志 |
| **测试** | `pytest` | 单元测试（不依赖 mpv 与 AI 模型） |

### AI 模型来源

| 功能 | 模型 | 来源 | 许可 |
| :--- | :--- | :--- | :--- |
| 语音识别 | Whisper large-v3-turbo（默认）/ medium / small | HuggingFace：`mobiuslabsgmbh/faster-whisper-large-v3-turbo`、`Systran/faster-whisper-*` | MIT |
| 语音活动检测 | Silero VAD | faster-whisper 内置 | MIT |
| 离线翻译 | NLLB-200 distilled 600M（CT2 int8） | HuggingFace：`JustFrederik/nllb-200-distilled-600M-ct2-int8`（自带分词文件） | CC-BY-NC-4.0 |
| 插帧 | RIFE v4.6 | 随 vs-mlrt 发行包 | MIT |
| 去马赛克 | YOLO 检测 + BasicVSR++ 修复 | 随 lada 安装 | AGPL-3.0 |

> 以上 HuggingFace 仓库与 `revision` 已在 `inkplayer/core/model_manager.py` 核实并固定。字幕模型首次使用时自动下载，国内网络可在设置中填 `https://hf-mirror.com` 作为下载地址。

### 性能实测（RTX 4070 12GB / 1080p）

| 功能 | 运行位置 | 实测表现 |
| :--- | :--- | :--- |
| 基础播放 | mpv 硬解（`d3d11va`） | 1080p H.264 硬解正常；`mp4/mkv/avi/flv/webm/mov` 与 `mp3/flac/aac/opus` 均可播放 |
| 美颜着色器 | GPU（`libplacebo`） | `Inkplayer beauty` pass 平均 **0.039 ms/帧**，零报错实时调参 |
| RIFE 2x 插帧 | TensorRT FP16 | 1080p 24→48 fps **满帧 48.0 fps / 0 掉帧**（首次构建 engine ~86s，缓存后秒开）；`mvtools` 同样 **48.0 fps / 0 掉帧** |
| 字幕识别 large-v3-turbo | CUDA FP16 | 30s 音频含模型冷加载共 **6.59s**（纯推理远高于实时） |
| 字幕识别 small | CPU INT8 | 30s 音频含模型加载共 **28.80s**（约 1.0x 实时）；8s 音频 CUDA 仅 **1.42s** |
| NLLB 600M 翻译 | CUDA | 8s 字幕含首次加载+翻译共 **10.35s**（单句 CUDA 翻译远快于识别） |
| 去马赛克 | CUDA（`hevc-nvidia-gpu-hq`） | 1080p 3s 视频端到端处理耗时 **11.01s**（离线，约 0.27x 实时，音画完整同步） |

---

## ✨ 特性亮点

- 🎬 **mpv 内核本地播放**
  - **主流格式全覆盖**：基于 libmpv / FFmpeg，支持 `mp4 / mkv / avi / mov / flv / webm / wmv / ts / rmvb` 及 `mp3 / flac / aac / m4a / opus / ogg / wav / ape`，默认 `auto-safe` 硬件解码。
  - **播放体验**：播放列表、拖放打开、音轨 / 字幕轨切换、倍速、截图、全屏，以及基于 mpv `watch-later` 的自动续播。

- 📝 **AI 字幕生成与翻译**
  - **离线识别**：`faster-whisper` + Silero VAD，NVIDIA 显卡上 FP16 推理，无显卡时自动降级为 CPU INT8。
  - **双语字幕**：识别后可一键翻译，生成「译文大字 + 原文小字」的 ASS 双语字幕；离线使用 NLLB-200，也可切换到任意 OpenAI 兼容接口。
  - **即生成即加载**：字幕写在视频同目录（`<文件名>.<语言>.srt / .ass`），生成后自动挂载，下次打开由 mpv 自动加载；源语言与目标语言相同时自动跳过翻译。

- 💄 **抖音网红风实时美颜**
  - **肤质光影（GLSL 着色器）**：YCbCr 肤色掩码 + 高频微细节保留磨皮 + 美白 + 冷白奶油肌 + 红润气色 + 立体提亮 + 非肤色锐化，零开销实时调参。
  - **五官塑形（MediaPipe + 局部液化）**：支持 **瘦脸、大眼、V 下巴、瘦鼻**，并与插帧共用 VapourSynth 管线，拖动滑杆热更新生效；内置「抖音网红风」「清透自然」「纯欲氛围」等一键预设。

- 🎞️ **AI 插帧**
  - **帧不出管线**：通过 mpv 的 `vapoursynth` 滤镜接入 vs-mlrt RIFE，TensorRT FP16 推理，支持 2–4 倍帧率。
  - **自动降级**：无 NVIDIA 显卡时切换到 MVTools 运动补偿；状态栏实时显示输出帧率与掉帧数。

- 🧹 **后台去马赛克**
  - **独立进程处理**：调用 lada 离线处理当前视频，状态栏显示进度，可随时取消，取消或失败不留半成品文件。
  - **无缝切换**：处理完成后自动切换到修复后的视频并保持播放位置；结果按文件缓存，同一视频不重复处理。

---

## 📊 功能全景

| 菜单 | 核心职责 | 关键特性 |
| :--- | :--- | :--- |
| **文件** | 打开与设置 | 多文件打开 · 拖放 · 设置（模型下载地址 / 硬解 / 字幕 / 插帧 / 去马赛克命令） |
| **播放** | 播放控制 | 播放暂停 · 快进快退 · 音量 · 全屏 · 截图 · 音轨切换 |
| **字幕** | 字幕管理 | 加载字幕文件 · AI 生成字幕 · 生成双语字幕 · 字幕轨切换 |
| **画面** | 画面增强 | 美颜开关与参数面板 · 插帧开关 · 去马赛克（后台处理当前视频） |

**快捷键**：`空格` 播放/暂停 · `← →` 快退/快进 5 秒 · `↑ ↓` 音量 · `F` 全屏 · `Esc` 退出全屏 · `S` 截图 · `Ctrl+O` 打开文件

---

## 📦 快速开始

### 1. 克隆仓库并安装依赖

```powershell
git clone https://github.com/ChronicleL/InkPlayer.git
cd InkPlayer

# 完整安装（播放器 + 字幕识别 + 离线翻译 + 插帧）
uv sync --all-extras

# 或按需安装
uv sync --extra asr --extra translate --extra interpolation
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

### 去马赛克

lada 单独安装（建议独立虚拟环境，避免与本项目依赖冲突），然后在「设置 → 去马赛克」填写命令，**每行一个参数**，`{input}` / `{output}` 为占位符：

```text
C:\tools\lada\venv\Scripts\lada-cli.exe
--input
{input}
--output
{output}
```

> lada-cli 的实际参数以其官方文档为准。处理结果缓存在 `%APPDATA%\Inkplayer\cache\demosaic\`。

### 模型手动放置

无法联网时，可把模型手动放到 `%APPDATA%\Inkplayer\models\<key>\`，并在该目录创建空文件 `.complete`，程序将不再下载。`key` 见 `inkplayer/core/model_manager.py`（如 `whisper-large-v3-turbo`、`nllb-200-distilled-600m-ct2`）。

---

## 🏗️ 目录结构

```text
InkPlayer/
├── pyproject.toml                  # 依赖声明（uv）、可选依赖 asr / translate、pytest 配置
├── README.md
├── docs/
│   └── PROGRESS.md                 # 开发进度、已验证 / 未验证清单、决策记录
├── third_party/
│   └── mpv/                        # 放置 libmpv-2.dll（不进仓库）
├── inkplayer/
│   ├── app.py                      # 入口：日志、配置加载、libmpv 缺失提示、主窗口
│   ├── core/
│   │   ├── config.py               # 用户目录 JSON 配置（缺省补齐、类型校验）
│   │   ├── cancellation.py         # 任务进度上报与取消（无 Qt 依赖）
│   │   ├── tasks.py                # 后台任务线程 + Qt 信号回传
│   │   ├── gpu.py                  # NVIDIA / CUDA 探测与设备选择
│   │   └── model_manager.py        # 模型注册表与 HuggingFace 按需下载
│   ├── player/
│   │   └── mpv_widget.py           # libmpv 嵌入 Qt、属性/事件转信号、续播
│   ├── ui/
│   │   ├── main_window.py          # 主窗口：菜单、状态栏任务进度、功能编排
│   │   ├── control_bar.py          # 播放控制栏
│   │   ├── playlist.py             # 播放列表停靠栏
│   │   ├── settings_dialog.py      # 设置对话框
│   │   └── beauty_panel.py         # 美颜参数面板
│   └── features/
│       ├── subtitles/
│       │   ├── asr.py              # faster-whisper 识别
│       │   ├── translate.py        # NLLB 离线翻译 / OpenAI 兼容在线翻译
│       │   ├── srt_writer.py       # SRT 与双语 ASS 输出
│       │   └── service.py          # 识别 → 字幕 → 翻译 流程编排
│       ├── beauty/
│       │   ├── beauty.glsl         # mpv 美颜着色器
│       │   └── controller.py       # 着色器加载与实时调参
│       ├── interpolation/
│       │   ├── rife.vpy            # VapourSynth 插帧脚本模板
│       │   └── controller.py       # 生成脚本、挂载 vf 滤镜、hwdec 切换与恢复
│       └── demosaic/
│           └── lada_runner.py      # lada 子进程调用、进度解析、取消与缓存
└── tests/                          # pytest 单元测试
```

---

## 🧪 测试

```powershell
uv run pytest
```

测试覆盖配置兼容、字幕格式与转义、翻译结果对齐、插帧脚本生成、去马赛克进程管理（成功 / 失败 / 取消 / 缓存）、后台任务信号等逻辑，**不依赖 libmpv、AI 模型和显卡**。真实环境的验证步骤见 [docs/PROGRESS.md](docs/PROGRESS.md)。

---

## 🔐 隐私与数据

- **全部本地处理**：字幕识别、离线翻译、美颜、插帧、去马赛克都在本机运行；只有启用在线翻译时，字幕文本才会发送到你配置的 API。
- **本地数据位置**（均在 `%APPDATA%\Inkplayer\`，不会同步到仓库）：

  | 路径 | 内容 |
  | :--- | :--- |
  | `config.json` | 配置；**在线翻译 API Key 以明文保存于此**，请勿分享该文件 |
  | `logs/inkplayer.log` | 运行日志（不记录 API Key） |
  | `models/` | 下载的 AI 模型 |
  | `cache/` | 插帧脚本、去马赛克结果、无法写入视频目录时的字幕 |
  | `watch_later/` | mpv 续播记录 |

- **仓库隔离**：`.gitignore` 已排除 `third_party/mpv/` 下的二进制、`models/`、虚拟环境与缓存。

---

## 📄 许可与声明

- shinchiro 的 libmpv 构建为 **GPL**，分发本程序时需遵守 GPL。
- lada 为 **AGPL-3.0**，本项目只以独立进程调用，不导入其代码。
- NLLB-200 为 **非商用许可（CC-BY-NC-4.0）**，商用需换用其他翻译模型或在线 API。
- 去马赛克模型是按画面**生成**补全内容，不能还原被打码的真实信息。请仅处理你有权处理的视频，并遵守所在地法律法规。

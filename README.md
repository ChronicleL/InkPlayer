# Inkplayer

基于 [mpv](https://mpv.io/)（libmpv 嵌入）的本地音视频播放器，在播放内核之上集成 AI 功能：

| 功能 | 实现方式 | 运行模式 |
|---|---|---|
| 主流音视频格式播放 | mpv / FFmpeg，硬件解码 | 实时 |
| 语音识别生成字幕 | faster-whisper + Silero VAD | 后台生成 SRT |
| 字幕翻译 | NLLB-200（离线）/ OpenAI 兼容 API（可选） | 后台生成双语 ASS |
| 美颜 | mpv GLSL 着色器（肤色掩码 + 双边滤波磨皮 + 美白 + 锐化） | 实时 |
| 插帧 | mpv vapoursynth 滤镜 + vs-mlrt RIFE（TensorRT），无 N 卡降级 MVTools | 实时 |
| 去马赛克 | 子进程调用 [lada](https://github.com/ladaapp/lada) | 离线处理后自动切换播放 |

目标硬件：NVIDIA 独显（最低 RTX 3060 级别）。无 NVIDIA 时字幕功能走 CPU，插帧降级为 MVTools，去马赛克不建议使用。

开发进度、已验证/未验证项见 [docs/PROGRESS.md](docs/PROGRESS.md)。

## 架构

```
PySide6 UI ── libmpv（python-mpv，wid 嵌入 Qt 窗口）
                 ├─ 解码/渲染/硬解：mpv
                 ├─ 美颜：glsl-shaders + glsl-shader-opts 实时调参
                 ├─ 插帧：vf=vapoursynth（脚本由模板生成）
                 └─ 字幕：sub-add 加载生成的字幕
后台任务（工作线程，Qt 信号回传进度/结果，可取消）
  ├─ ASR：faster-whisper（CUDA fp16 / CPU int8）
  ├─ 翻译：CTranslate2 + NLLB-200 / 在线 API
  └─ 去马赛克：lada 子进程 → 缓存文件 → mpv 播放
```

## 目录结构

```
inkplayer/
  app.py                       入口（日志、配置、主窗口）
  core/config.py               配置（JSON，用户目录）
  core/cancellation.py         任务进度上报与取消（无 Qt 依赖）
  core/tasks.py                后台任务（Qt 信号）
  core/gpu.py                  NVIDIA / CUDA 探测
  core/model_manager.py        模型注册表与按需下载
  player/mpv_widget.py         libmpv 嵌入与信号封装
  ui/                          主窗口、控制栏、播放列表、设置、美颜面板
  features/subtitles/          asr.py / translate.py / srt_writer.py / service.py
  features/beauty/             beauty.glsl / controller.py
  features/interpolation/      rife.vpy（模板）/ controller.py
  features/demosaic/           lada_runner.py
tests/                         单元测试（不依赖 mpv 和 AI 库）
third_party/mpv/               放 libmpv-2.dll（不进仓库）
docs/PROGRESS.md               开发进度
```

## 环境准备（Windows）

### 1. Python 依赖

需要 Python 3.12 或 3.13（3.13 与 VapourSynth 的兼容性待核实）和 [uv](https://docs.astral.sh/uv/)。

```powershell
uv sync --extra asr --extra translate   # 首次会生成 uv.lock，请提交到仓库
```

只想先跑播放器时，`uv sync` 即可（不装 AI 依赖）。

使用 NVIDIA 显卡跑 faster-whisper 需要 CUDA 12 + cuDNN 9 运行库（见 faster-whisper 文档的 GPU 说明）。

### 2. libmpv

从 [shinchiro/mpv-winbuild-cmake](https://github.com/shinchiro/mpv-winbuild-cmake/releases) 下载 `mpv-dev-x86_64-*.7z`，把 `libmpv-2.dll` 放到 `third_party/mpv/`。也可以用环境变量 `INKPLAYER_MPV_DIR` 指定目录。

### 3. 插帧（可选）

1. 安装 [VapourSynth](https://github.com/vapoursynth/vapoursynth/releases)（版本需与 Python 版本匹配）。
2. NVIDIA：安装 [vs-mlrt](https://github.com/AmusementClub/vs-mlrt/releases)（含 TensorRT 后端和 RIFE 模型）。
3. 无 NVIDIA：安装 MVTools 插件。
4. 确认使用的 libmpv 构建启用了 VapourSynth 支持。

### 4. 去马赛克（可选）

lada 单独安装（建议独立虚拟环境，避免与本项目的依赖冲突），安装方式见 lada 项目说明。然后在「设置 → 去马赛克」里填写命令，每行一个参数，`{input}` / `{output}` 为占位符，例如：

```
C:\tools\lada\venv\Scripts\lada-cli.exe
--input
{input}
--output
{output}
```

lada-cli 的实际参数以其文档为准。处理结果缓存在 `%APPDATA%\Inkplayer\cache\demosaic\`，同一文件不会重复处理。

### 5. 模型

字幕相关模型在首次使用时自动下载到 `%APPDATA%\Inkplayer\models\`。国内网络可在「设置 → 通用 → 模型下载地址」填 `https://hf-mirror.com`。

| key | 来源 | 许可 |
|---|---|---|
| whisper-large-v3-turbo | mobiuslabsgmbh/faster-whisper-large-v3-turbo | MIT |
| whisper-medium / whisper-small | Systran/faster-whisper-* | MIT |
| nllb-200-distilled-600m-ct2 | JustFrederik/nllb-200-distilled-600M-ct2-int8 | CC-BY-NC-4.0 |
| nllb-200-tokenizer | facebook/nllb-200-distilled-600M（仅分词文件） | CC-BY-NC-4.0 |

以上仓库名待核实（见进度文档 P0）。也可以手动把模型放到 `models/<key>/` 下，并在该目录创建空文件 `.complete`，程序就不会再下载。

RIFE 模型随 vs-mlrt 安装，lada 模型随 lada 安装。

## 运行

```powershell
uv run inkplayer                 # 或 uv run python -m inkplayer
uv run inkplayer D:\video.mkv    # 直接打开文件
```

快捷键：空格 播放/暂停，← → 快退/快进 5 秒，↑ ↓ 音量，F 全屏，Esc 退出全屏，S 截图，Ctrl+O 打开文件。

## 测试

```powershell
uv run pytest
```

测试不依赖 libmpv 和 AI 模型。与真实 mpv / 模型 / 显卡相关的验证步骤见进度文档。

## 配置与数据位置

都在 `%APPDATA%\Inkplayer\`：

- `config.json`：配置（首次在设置里点确定后生成）。在线翻译的 API Key 以明文保存在这里，注意不要分享该文件。
- `logs/inkplayer.log`：日志
- `models/`：下载的模型
- `cache/`：插帧脚本、去马赛克结果、不可写目录下的字幕
- `watch_later/`：mpv 续播记录

生成的字幕默认写在视频同目录（`<文件名>.<语言>.srt` / `.ass`），mpv 下次打开会自动加载。

## 许可注意

- shinchiro 的 libmpv 构建为 GPL，分发本程序时需遵守 GPL。
- lada 为 AGPL-3.0，本项目只以独立进程调用，不导入其代码。
- NLLB-200 为非商用许可，商用需换成其他翻译模型或在线 API。
- 去马赛克模型是按画面"生成"补全内容，不能还原被打码的真实信息。

# 开发进度

> 最后更新：2026-12-17（修复启动依赖、妆容开关、插帧代码重复、依赖声明）

## 阶段总览

| 阶段 | 内容 | 真实环境验证（Windows 11 + RTX 4070 12GB） |
|---|---|---|
| P0 | 技术验证：依赖兼容、libmpv、模型仓库核实 | **已核实**（Python 3.13.16 + CUDA12/cuDNN9 + VapourSynth R79 + HF 仓库 revision 固定） |
| P1 | 基础播放器 | **已验证**（`libmpv v0.42` + 10 种格式 + `d3d11va` 硬解 + 续播） |
| P2 | 字幕生成与翻译 | **部分已验证**（Whisper CPU/CUDA + NLLB 离线 + ASS 挂载通过；在线翻译未用真实 API Key 测） |
| P3 | 美颜 GLSL 着色器 | **已验证**（mpv 编译无报错，1080p 实测 `0.04 ms/帧`） |
| P4 | 插帧 | **已验证**（`mvtools` 与 `RIFE TensorRT` 1080p 2x 均 `48 fps / 0 掉帧`） |
| P5 | 去马赛克（lada 全片） | **已验证**（`lada-cli v0.11.0` 1080p：进度解析、音画同步、切换续播） |
| P6 | 人物美颜：五官微调 + 仅美颜人物 + 轻妆容 + 预设 | **部分验证**：早期版本（瘦脸/大眼/去油光）用 mpv 渲染截图目视检查过；**性能由用户在 RTX 4070 个人电脑上确认够用**（2026-12-17，未记录具体帧率）；人物分割、腮红、唇釉、眼妆的效果未记录验证 |
| P7 | 智能分段去马赛克 + 独立任务队列 | **部分验证**：提交记录显示做过真实运行（修复过跨编码器拼接导致的画面损坏），但**没有记录验证数据** |
| P8 | 界面重做：PotPlayer 风格无边框窗口、深浅主题、播放列表记忆 | **未记录验证**（无截图或检查清单） |

## 已验证

### 单元测试

- 共 152 项（`uv run pytest`）。
- 2026-12-17 在开发机（Anaconda Python 3.13.9 + PySide6 + numpy 2.1.3，`opencv-python-headless 5.1.0` 装在临时目录）上运行：**152 项全部通过**。不装 OpenCV 时 148 项通过、3 项失败、1 项跳过，这 4 项需要 `beauty` 或 `demosaic` 可选依赖。个人电脑上的结果未记录。
- 覆盖范围：
  - 只装基础依赖：在子进程里屏蔽全部可选模块（numpy、cv2、av、onnxruntime、mediapipe、vapoursynth、AI 库）后，主程序仍能导入
  - 配置：旧配置缺字段可加载、类型错误和损坏 JSON 明确报错、新字段（`custom_beauty`、`playlist`、`demosaic.mode` 等）往返保存
  - SRT/ASS：时间进位、花括号转义防样式注入、译文数量不一致报错
  - 翻译：在线结果缺行时报错（防字幕错位）、分批、离线语言代码映射
  - 插帧与统一管线：mpv 选项长度前缀按 UTF-8 字节计算；用假 VapourSynth 实际执行 `pipeline.vpy`，验证只插帧时不加载美颜依赖、`AssumeFPS` 在 `FlowFPS` 之前、RIFE 补边到 32 倍数再裁回、美颜 + RIFE 时直接用美颜后的 RGB 帧、只美颜时帧率不变；开/关插帧正确恢复 hwdec
  - 去马赛克：进度解析；输出写到源视频同目录并加 `_demosaic` 后缀、重复导出递增为 `_2` 不覆盖；成功/失败/取消不留半成品；可执行文件从注册表 PATH 回退查找；队列按顺序执行
  - 智能分段：命中时间点补边合并成区间、时间线切分、YOLO 输入预处理、无马赛克时跳过、有码比例高时退回全片、用 concat 滤镜拼接、片段超过输入上限时分批拼接
  - 人物美颜：管线脚本在各模式下可编译、五官微调与插帧共用节点的开关协调、五官微调只轻微改动脸部像素、仅美颜人物时背景不变、GPU 着色器在人物管线就绪时卸掉美白提亮、关掉「仅美颜人物」后只调妆容仍会启用人物管线、只调美白时不启用 CPU 管线；美颜面板 / 控制栏 / 播放列表离屏构建
  - 任务队列：快速完成的任务结果不丢失、回调在主线程执行、取消可达
  - mpv 封装：运行时属性读写不走 `options/` 前缀；CUDA DLL 目录只注册一次

### 播放内核（`player/mpv_widget.py`）

- [x] python-mpv 能找到 `third_party/mpv/libmpv-2.dll`（实测 `mpv v0.42.0-269-gafd386480`，`MainWindow` 嵌入启动正常）
- [x] `watch_later_dir`、`keep_open`、`log_handler` 写法正确；续播生效（30s 视频关闭前 10.4s，重开续播至 10.7s）
- [x] `file-loaded` 事件、`eof-reached` 观察正常触发；修复了 `get_property` / `tracks` 误读 `options/` 前缀的问题
- [x] 焦点在视频区域时 `Space` 快捷键正常；`WS_EX_ACCEPTFILES` 为 `False`，拖放归 Qt 父窗口处理
- [x] `mp4 / mkv / avi / flv / webm / mov / mp3 / flac / aac / opus` 均正常加载，1080p 下 `hwdec-current=d3d11va`

### 字幕（`features/subtitles/`）

- [x] `uv sync --all-extras` 在 Python 3.13.16 下安装通过；`av>=11,<17` 兼容 faster-whisper 的 `metadata_errors` 参数；`nvidia-cublas-cu12` + `nvidia-cudnn-cu12` 提供 CUDA 12 / cuDNN 9 DLL
- [x] 模型仓库已核实并在 `core/model_manager.py` 固定 `revision`；NLLB 的 CT2 仓库自带分词文件，已删掉单独的 tokenizer 条目
- [x] 实测：`whisper-small` CPU 约 1x 实时、CUDA 8s 音频 1.42s；`whisper-large-v3-turbo` CUDA 30s 音频含加载 6.59s；NLLB 离线翻译与双语 `.ass` 在 mpv 挂载正常
- [ ] 在线翻译用真实 API Key 测一次

### 美颜 GLSL 着色器（`features/beauty/beauty.glsl`）

- [x] mpv 编译零报错零警告；`set glsl-shader-opts` 实时调参生效
- [x] 1080p 帧耗时：`Inkplayer beauty` pass 平均 39.03 µs（约 0.04 ms/帧）。注意：这是 P3 时的版本，之后着色器改为宽步长双边滤波并加了去油光、对比度参数，**新版本耗时未重测**

### 插帧（`features/video_pipeline.py` + 模板 `features/pipeline.vpy`）

2026-12-17 起插帧和人物美颜共用同一个模板 `features/pipeline.vpy`（原 `interpolation/rife.vpy` 合并而来）。下面的实测是在合并前做的；合并后各组合的处理步骤与原来一致（已用假 VapourSynth 执行验证），但**没有在真实 mpv 上重新跑过**。

- [x] `libmpv-2.dll` 含 VSScript；`vapoursynth==79` 兼容 Python 3.13，同时能加载 API 4 的 `vapoursynth-mvtools==29` 与 API 3 的 `vs-mlrt v15.16`（R80+ 移除 API 3，所以锁定 `<=79`）
- [x] vs-mlrt 的 `RIFEModel.v4_6`、`Backend.TRT` / `ORT_CUDA` 名称已核实，`core.trt` / `core.ort` 加载成功
- [x] `video_in` 没有帧率，需在 `FlowFPS` 前先 `AssumeFPS`；RIFE 需 `AddBorders`/`Crop` 补到 32 的倍数才能处理 1080p
- [x] `hwdec=auto-copy-safe` 有效（开启切到 `d3d11va-copy`，关闭恢复）
- [x] 1080p 2x：`trt`（首次构建 engine 约 86s，缓存后秒开）与 `mvtools` 均 `estimated-vf-fps=48.0`、`frame-drop-count=0`
- 注：`vsmlrt-tensorrt` 发行包里的 `vsort` 是 DirectML 版，不含 `onnxruntime_providers_cuda.dll`；要用 `ort_cuda` 后端需下载 `vsmlrt-cuda` 发行包
- [ ] 插帧与五官微调同时开启（共用一个 VapourSynth 节点）时的帧率**未测**

### 去马赛克（`features/demosaic/`）

- [x] `lada-cli v0.11.0` 默认参数 `--input {input} --output {output}`，`cuda:0` 可用；进度百分比能被 `_PROGRESS_RE` 解析
- [x] 默认编码 `--encoding-preset hevc-nvidia-gpu-hq`，1080p 3s 视频 11.01s 完成，输出 `hevc + aac`，音画时长一致
- [x] 处理完切换播放时能从指定位置起播（P5 时的行为；现在去码改为独立队列导出，完成后由队列窗口发起播放，**新流程未记录验证**）
- [ ] 智能分段模式的端到端结果（命中区间是否准确、分段拼接处有无跳帧/音画错位、相比全片的提速）未记录
- [ ] 设置里 4 档速度预设（HEVC HQ / Balanced / H.264 Fast / DeepMosaics）是否都能被 `lada-cli v0.11.0` 接受，未记录

## 未验证 / 待核实

人物美颜（P6）：
- [x] 逐帧 CPU 处理（MediaPipe + OpenCV + numpy）的性能：用户在 RTX 4070 个人电脑上确认够用（2026-12-17）。没有记录具体帧率和 CPU 占用
- [ ] 人脸检测每 `DETECT_INTERVAL` 帧一次 + EMA 平滑，快速转头、多人、侧脸时的稳定性
- [ ] 关掉「仅美颜人物」后只开妆容（2026-12-17 修复的路径）在真实视频上的效果
- [ ] 腮红、唇釉、眼妆的效果（只有单测，没有截图记录）
- [ ] MediaPipe 模型（`face_landmarker.task`、`selfie_segmenter.tflite`）的许可证（推测为 Apache-2.0，待核实）

智能去马赛克（P7）：
- [ ] 扫描跑在 CPU 上（`onnxruntime` 是 CPU 版，见下方"已做决策"），扫描耗时未测
- [ ] `ffmpeg` 是外部依赖（分段切割与拼接要用），查找顺序：PATH → 注册表 PATH → 各盘 `\tools\ffmpeg\ffmpeg.exe`；README 已补说明，没有 ffmpeg 时的报错提示是否清楚未测

依赖：
- [ ] 只执行 `uv sync`（不带可选依赖）后真正打开播放器、播放视频；目前只验证了屏蔽可选模块后主程序能导入
- [ ] 在个人电脑上用 `uv sync --all-extras` 装上新的 `demosaic` 依赖组后跑一遍 `uv run pytest`

界面（P8）：
- [ ] 无边框窗口的拖动、最大化、置顶、多显示器、高 DPI 缩放
- [ ] 浅色主题下各控件是否都可读
- [ ] 播放列表记忆：文件被移动或删除后重开的行为

## 已知问题（未修）

- **lada 许可边界变了**：最初的决策是"lada 只以子进程调用、不进本进程"。现在智能扫描在本进程里用 onnxruntime 加载了 lada 的检测模型权重（`LIGA1998/Lada-ONNX`，AGPL-3.0）。代码依然没有导入 lada，但模型权重在本进程加载，对许可的影响待确认。
- 模型下载没有 SHA256 校验：HF 模型靠固定 `revision`；MediaPipe 两个模型从 `storage.googleapis.com` 直接下载，`selfie_segmenter` 用的是 `latest` 路径，没有固定版本。
- ffmpeg 查找路径里有硬编码的 `<盘>:\tools\ffmpeg\ffmpeg.exe`（`smart_runner.resolve_ffmpeg`），设置里不能指定 ffmpeg 路径。

## 已修复（2026-12-17）

- **只装基础依赖时无法启动**：`scanner.py` 顶层 `import numpy`，被主窗口间接导入，而 numpy 不在基础依赖里。已把导入挪进 `prepare_yolo_batch()`；新增 `tests/test_base_install.py`，屏蔽所有可选模块后导入主程序（对旧代码会失败）。
- **关掉「仅美颜人物」后妆容不生效**：`presets.needs_face_pipeline()` 在 `person_only=False` 时只看五官参数。已改为妆容参数在任何时候都会启用人物管线（此时只做人脸定位，不跑人物分割；美白提亮仍由 GPU 着色器全画面处理）。内置预设都开着「仅美颜人物」，效果不变。
- **插帧有两份 RIFE 代码**：合并为唯一模板 `features/pipeline.vpy`，`video_pipeline.build_pipeline_script()` 只负责填参数；删除没有业务调用的 `InterpolationController`、`render_script`、`build_vf`，`interpolation/controller.py` 只保留后端选择和 `mpv_quote`。
- **依赖未声明**：新增 `demosaic` 可选依赖组（onnxruntime、opencv-python-headless、numpy、av），`beauty` 组补上 numpy；`uv.lock` 已更新，没有任何包的版本变化。

### 第二批：全面审查后修的 10 条（2026-12-17）

每条都有回归测试，并确认过测试对修复前的代码会失败。都只在开发机上用测试和假播放内核验证过，**没有在真实 mpv / lada / ffmpeg 上跑过**。

1. **关闭窗口时去码子进程残留**：以前只发取消信号不等待，lada / ffmpeg 在后台继续跑并留下半成品。现在登记所有子进程，退出时用 `taskkill /T /F` 结束整个进程树，等工作线程删掉半成品，有未完成任务时先弹窗确认。附带修掉：lada 派生的子进程继承了输出管道，以前取消要等它自己退出（测试中卡了 60 秒）。
2. **AI 字幕覆盖同名字幕**：已存在同名文件时依次改用 `<名>.<语言>_2.srt`、`_3`……，用独占创建占住文件名。
3. **字幕挂到别的视频上**：完成时核对当前播放的文件，不一致只在状态栏提示保存位置。
4. **翻译放在识别后才检查、失败时 SRT 也丢了**：识别前先检查目标语言、在线配置，离线模型先下载好；翻译失败时仍加载识别出的 SRT 并弹出警告。语言映射补上 `yue`、`zh-TW` / `zh-Hant`、`nl`、`tr`、`uk`、`pl`、`hi`，大小写不敏感。
5. **插帧 / 人物美颜开启失败后状态不回滚**：挂载滤镜失败时恢复原状态和原滤镜（含 hwdec）再报错。
6. **分割模型下载后不会被加载**（2026-12-17 修妆容开关时让这条路径变得可达）：管线状态加入"分割模型是否就绪"，变化时重建；着色器只在分割模型已加载时才卸掉美白；人脸模型就绪时先挂管线让妆容生效，同时下载分割模型。
7. **扫描时间戳没减文件起点**：`.ts` / `.m2ts` 会被误报无码或区间错位。改为减去容器起始时间（和 ffmpeg `-ss` 一致）。
8. **去码输出沿用源扩展名**：webm / rmvb / avi / ts 等改为输出 `.mkv`；`-movflags +faststart` 只在 mp4 / mov 输出时加。
9. **进度条不能拖动**：按下、拖动、松开由进度条自己处理，拖动中不被播放进度拉回，松开时跳转。
10. **pythonw 下异常不显示不记录**：安装 `sys.excepthook`，写日志并弹窗（已验证 PySide6 槽函数里的异常会走到这个钩子）。

### 第三批：审查发现的体验与正确性问题（2026-12-17）

共修 19 条（15 个提交），每条都有回归测试并确认对修复前的代码会失败。同样**只在开发机上用测试和假播放内核验证过**。

- 字幕：识别不到语音时报错而不是写空文件；时间轴修正（每条至少显示 0.3 秒、不与下一条重叠）；在线翻译保留换行的续行（空行后的内容视为模型附言）、限流 / 5xx / 网络错误按指数退避重试（遵守 `Retry-After`）、缺行时拆批重试；CUDA 计算类型按显卡支持情况从 float16 回退（只用替身模块测过，真实旧显卡未测）。
- 美颜：先上妆再变形；多人脸按鼻尖位置配对后平滑；漏检 3 次内保留效果；帧号不连续（拖进度）时重置跟踪；提亮溢出时整体缩放、保持色相（预设附近效果不变）；滑杆归零后延迟 1.5 秒才卸载管线；有其他后台任务时推迟模型下载并在任务结束后补做。
- 去码：读不到时长时报错（提示改用全片模式）；lada 正常退出但没生成文件时给出可读错误；ffmpeg 用 `-progress pipe:1` 上报真实进度，第 2 步按片段时长分配进度，错误信息只保留真正的错误行。
- 界面：文件打不开时提示并跳到下一项、连播跳过已删除的文件（`end-file` 的结束原因按 python-mpv 1.0.8 源码核实）；窗口模式四周留 6px 缩放边、优先用系统缩放 / 移动；退出全屏恢复最大化和播放列表状态；设置里改 hwdec 不再被覆盖、只写回对话框字段、保存失败有提示；播放列表有焦点时方向键 / 回车 / Delete 归列表；图标按常见缩放比例原生渲染。

## 审查发现、尚未处理

标"推测"的需要真实 mpv / 显卡 / ffmpeg 才能确认。

暂缓（需要真机验证，改错会破坏已验证的去码 / 播放流程）：
- 去码：有码区间 ≥10 段时整片有损编码两遍（改成直接拼接有花屏的历史，需实测手段后再做）；10bit / HDR、字幕轨、章节在智能分段输出中丢失。
- 播放时视频区可能收不到右键和双击（推测，mpv 原生子窗口）。
- GLSL 着色器的美白 / 冷白等也是逐通道相加，拉满时可能有同样的偏色（推测，未测）。

性能（收益均为估算）：
- 五官变形每帧在全分辨率重建映射，改为只处理人脸区域预计快 5–10 倍；无人脸时每帧都跑检测；只开五官时也跑人物分割。
- faster-whisper 改用 `BatchedInferencePipeline`，4070 上预计快 2–4 倍。
- 扫描模型加载时转 fp32（CPU 推理预计快 1.5–3 倍），解码与推理并行；编码改 VBR / CQ，避免输出比源文件大 2–3 倍。
- UI：`time-pos` 每帧刷新界面；启动时同步等 `nvidia-smi`；插帧统计每秒同步读 mpv 属性。

功能缺口：字幕识别结果缓存（翻译失败或换语言不必重跑识别）；字幕按句切分 + 时间轴偏移；解码 / VAD 阶段的真实进度。

## 已做决策与原因

- Python + PySide6 + libmpv，不 fork mpv：开发最快，AI 生态直接可用。
- 去马赛克离线处理，lada 本体以子进程调用：模型太重无法实时；依赖隔离。（智能扫描在本进程加载检测模型，见"已知问题"）
- 插帧走 mpv 的 vapoursynth 滤镜：帧不出 mpv 管线，开销最低。插帧与人物美颜共用模板 `features/pipeline.vpy`，RIFE / MVTools 逻辑只写在这一处。
- 智能扫描用 CPU 版 onnxruntime：faster-whisper 依赖的就是它，`onnxruntime-gpu` 与之同时安装会互相覆盖；扫描只是每秒抽一帧、480 分辨率，先用 CPU。
- 可选 AI 库只能在函数内导入：保证只装基础依赖时主程序能启动，由 `tests/test_base_install.py` 守护。
- **美颜从"只做着色器"扩展为两层**（P6 时变更）：GLSL 着色器负责全画面的磨皮、锐化等零开销处理；五官微调、人物分割、妆容走 VapourSynth 的 CPU 管线，和插帧共用一个 `@inkpipe` 滤镜节点（`VideoPipelineController`），参数通过 `cache/beauty_warp.json` 热更新（处理器每 80ms 最多读一次）。人物管线就绪时，着色器卸掉美白提亮，避免背景被提亮。
- **去马赛克改为独立队列导出**（P7 时变更）：不再占用主窗口的后台任务槽，也不再把结果放缓存目录；输出写到源视频同目录 `<文件名>_demosaic.<扩展名>`（2026-12-17 起非 mp4 / mkv / mov 源改为 mkv），重名时递增 `_2`、`_3`，不覆盖。默认"智能分段"：先抽帧扫描有码区间，只对这些区间调 lada，最后用 ffmpeg 拼回整片；可切换为"全片"。
- 配置用 JSON 而非 TOML：标准库可读可写，不新增依赖（偏离最初计划）。
- 续播用 mpv 自带的 watch-later。
- 字幕默认写在视频同目录：mpv 能自动加载。
- VapourSynth 锁定 R74–R79：vs-mlrt 插件是 API 3，R80+ 不兼容。
- PyAV 锁定 `<17`：faster-whisper 依赖 `metadata_errors` 参数。

## 计划中但尚未实现

- 模型下载 SHA256 校验
- 字幕短片段合并
- 去马赛克"边处理边播"
- 模型管理界面（查看 / 删除已下载模型）

已完成的计划项：瘦脸大眼（P6）、`uv.lock`、字幕轨实时刷新、去码后播放列表衔接、插帧设置即时生效。

# Inkplayer VapourSynth 管线模板（由 video_pipeline.py 用 string.Template 填充后交给 mpv 的 vapoursynth 滤镜）
# 处理顺序：人物美颜（可选，CPU 逐帧）→ 插帧（可选）。人物美颜与插帧共用这一个脚本，RIFE / MVTools 逻辑只写在这里。
# mpv 注入的变量：video_in（输入 clip）、container_fps、display_fps
# 依赖：VapourSynth；人物美颜需要 numpy / mediapipe / opencv；trt / ort_cuda 需要 vs-mlrt（含 RIFE 模型），mvtools 需要 MVTools 插件
import vapoursynth as vs
from fractions import Fraction

from vapoursynth import core

FACE_SHAPING = $face_shaping
FACE_MODEL_PATH = $face_model_path
WARP_PARAMS_PATH = $warp_params_path
BACKEND = "$backend"  # none / trt / ort_cuda / mvtools
MULTIPLIER = $multiplier
FALLBACK_FPS = 24000 / 1001
FPS_MAX_DENOMINATOR = 1001

src_fps = container_fps if container_fps > 0 else FALLBACK_FPS
in_fps = Fraction(src_fps).limit_denominator(FPS_MAX_DENOMINATOR)
out_fps = in_fps if BACKEND == "none" else Fraction(src_fps * MULTIPLIER).limit_denominator(FPS_MAX_DENOMINATOR)
# mpv 注入的 video_in 默认无固定帧率，MVTools FlowFPS 要求输入 clip 已绑定帧率
clip = core.std.AssumeFPS(video_in, fpsnum=in_fps.numerator, fpsden=in_fps.denominator)
# 人物美颜输出的 RGB 帧；后面走 RIFE 时直接复用，省掉一次 RGB→YUV→RGB 往返
rgb24 = None

if FACE_SHAPING:
    from pathlib import Path

    import numpy as np

    from inkplayer.features.beauty.face_warp import FaceBeautyProcessor

    _proc = FaceBeautyProcessor(Path(FACE_MODEL_PATH), Path(WARP_PARAMS_PATH))

    def _warp_frame(n, f):
        rgb = np.dstack([np.asarray(f[p]) for p in range(3)])
        out = _proc.process(rgb, n)
        if out is rgb:
            return f
        fout = f.copy()
        for p in range(3):
            np.copyto(np.asarray(fout[p]), out[:, :, p])
        return fout

    rgb24 = core.resize.Bicubic(clip, format=vs.RGB24, matrix_in_s="709")
    rgb24 = core.std.ModifyFrame(rgb24, rgb24, _warp_frame)
    clip = core.resize.Bicubic(rgb24, format=vs.YUV420P8, matrix_s="709")

if BACKEND == "mvtools":
    sup = core.mv.Super(clip, pel=2)
    backward = core.mv.Analyse(sup, isb=True)
    forward = core.mv.Analyse(sup, isb=False)
    clip = core.mv.FlowFPS(clip, sup, backward, forward, num=out_fps.numerator, den=out_fps.denominator)
elif BACKEND in ("trt", "ort_cuda"):
    import os
    import sys

    vsmlrt_dir = os.environ.get("INKPLAYER_VSMLRT_DIR")
    if vsmlrt_dir and os.path.isdir(vsmlrt_dir):
        if vsmlrt_dir not in sys.path:
            sys.path.insert(0, vsmlrt_dir)
        plugin_name = "vstrt.dll" if BACKEND == "trt" else "vsort.dll"
        ns = "trt" if BACKEND == "trt" else "ort"
        plugin_path = os.path.join(vsmlrt_dir, plugin_name)
        if not hasattr(core, ns) and os.path.isfile(plugin_path):
            core.std.LoadPlugin(plugin_path)

    from vsmlrt import RIFE, Backend, RIFEModel

    backend = Backend.TRT(fp16=True) if BACKEND == "trt" else Backend.ORT_CUDA(fp16=True)
    if rgb24 is not None:
        rgb = core.resize.Bicubic(rgb24, format=vs.RGBS)
    else:
        rgb = core.resize.Bicubic(clip, format=vs.RGBS, matrix_in_s="709")
    # RIFE 要求宽高是 32 的倍数，1080p 需先补边再裁回
    pad_w = (-rgb.width) % 32
    pad_h = (-rgb.height) % 32
    if pad_w or pad_h:
        rgb = core.std.AddBorders(rgb, right=pad_w, bottom=pad_h)
    rgb = RIFE(rgb, multi=MULTIPLIER, model=RIFEModel.v4_6, backend=backend)
    if pad_w or pad_h:
        rgb = core.std.Crop(rgb, right=pad_w, bottom=pad_h)
    clip = core.resize.Bicubic(rgb, format=vs.YUV420P8, matrix_s="709")

clip = core.std.AssumeFPS(clip, fpsnum=out_fps.numerator, fpsden=out_fps.denominator)
clip.set_output()

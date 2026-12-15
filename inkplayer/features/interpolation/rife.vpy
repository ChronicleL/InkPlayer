# Inkplayer 插帧脚本模板（由 controller.py 用 string.Template 填充后交给 mpv 的 vapoursynth 滤镜）
# mpv 注入的变量：video_in（输入 clip）、container_fps、display_fps
# 依赖：VapourSynth；trt/ort_cuda 需要 vs-mlrt（含 RIFE 模型），mvtools 需要 MVTools 插件
import vapoursynth as vs
from fractions import Fraction

from vapoursynth import core

BACKEND = "$backend"
MULTIPLIER = $multiplier
FALLBACK_FPS = 24000 / 1001
FPS_MAX_DENOMINATOR = 1001

src_fps = container_fps if container_fps > 0 else FALLBACK_FPS
in_fps = Fraction(src_fps).limit_denominator(FPS_MAX_DENOMINATOR)
out_fps = Fraction(src_fps * MULTIPLIER).limit_denominator(FPS_MAX_DENOMINATOR)
# mpv 注入的 video_in 默认无固定帧率，MVTools FlowFPS 要求输入 clip 已绑定帧率
clip = core.std.AssumeFPS(video_in, fpsnum=in_fps.numerator, fpsden=in_fps.denominator)

if BACKEND == "mvtools":
    sup = core.mv.Super(clip, pel=2)
    backward = core.mv.Analyse(sup, isb=True)
    forward = core.mv.Analyse(sup, isb=False)
    clip = core.mv.FlowFPS(clip, sup, backward, forward, num=out_fps.numerator, den=out_fps.denominator)
else:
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
    rgb = core.resize.Bicubic(clip, format=vs.RGBS, matrix_in_s="709")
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

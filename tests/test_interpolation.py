from pathlib import Path

import pytest

from inkplayer.core.config import InterpolationConfig
from inkplayer.features.interpolation.controller import (
    VF_LABEL, InterpolationController, build_vf, mpv_quote, render_script, resolve_backend,
)


def test_auto_backend_depends_on_nvidia():
    assert resolve_backend("auto", has_nvidia=True) == "trt"
    assert resolve_backend("auto", has_nvidia=False) == "mvtools"
    with pytest.raises(ValueError):
        resolve_backend("cuda", has_nvidia=True)


def test_mpv_quote_counts_utf8_bytes():
    # mpv 的 %n% 前缀按字节计长度，中文路径按字符计会截断
    assert mpv_quote("C:/a") == "%4%C:/a"
    assert mpv_quote("D:/视频") == "%9%D:/视频"


def test_vf_string_protects_windows_drive_colon():
    vf = build_vf(Path("C:/cache/interp.vpy"))
    assert vf.startswith(f"{VF_LABEL}:vapoursynth=file=%")
    assert "%19%C:/cache/interp.vpy" in vf


@pytest.mark.parametrize("backend", ["trt", "ort_cuda", "mvtools"])
def test_rendered_script_is_valid_python(backend):
    script = render_script(backend, 2)
    assert "$" not in script
    compile(script, "interp.vpy", "exec")


def test_rendered_script_assumes_fps_early_and_pads_for_rife():
    mv_script = render_script("mvtools", 2)
    assert mv_script.index("core.std.AssumeFPS") < mv_script.index("core.mv.FlowFPS")
    trt_script = render_script("trt", 2)
    assert "AddBorders" in trt_script and "Crop" in trt_script


def test_multiplier_out_of_range_rejected():
    with pytest.raises(ValueError):
        render_script("trt", 8)


class FakePlayer:
    def __init__(self):
        self.props = {"hwdec": "nvdec"}
        self.commands = []

    def command(self, *args):
        self.commands.append(args)

    def get_property(self, name):
        return self.props[name]

    def set_property(self, name, value):
        self.props[name] = value


def test_enable_switches_to_copy_back_and_disable_restores_hwdec():
    # vapoursynth 拿不到显存里的帧，必须切 copy-back；关闭后要还原用户原来的硬解设置
    player = FakePlayer()
    ctrl = InterpolationController(player)
    assert ctrl.enable(InterpolationConfig(backend="mvtools"), has_nvidia=False) == "mvtools"
    assert player.props["hwdec"] == "auto-copy-safe"
    assert player.commands[-1][:2] == ("vf", "add")
    ctrl.disable()
    assert player.props["hwdec"] == "nvdec"
    assert player.commands[-1] == ("vf", "remove", VF_LABEL)


def test_re_enable_does_not_lose_original_hwdec():
    player = FakePlayer()
    ctrl = InterpolationController(player)
    ctrl.enable(InterpolationConfig(backend="mvtools"), has_nvidia=False)
    ctrl.enable(InterpolationConfig(backend="mvtools", multiplier=3), has_nvidia=False)
    ctrl.disable()
    assert player.props["hwdec"] == "nvdec"

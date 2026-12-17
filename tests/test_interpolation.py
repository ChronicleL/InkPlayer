"""插帧：后端选择、mpv 参数转义，以及统一管线模板 pipeline.vpy 在各种组合下的实际处理步骤。"""

import sys
import types
from pathlib import Path

import pytest

from inkplayer.core.config import InterpolationConfig
from inkplayer.features import video_pipeline
from inkplayer.features.interpolation.controller import mpv_quote, resolve_backend
from inkplayer.features.video_pipeline import PIPE_LABEL, VideoPipelineController, build_pipeline_script

SOURCE_W, SOURCE_H = 1920, 1080


def test_auto_backend_depends_on_nvidia():
    assert resolve_backend("auto", has_nvidia=True) == "trt"
    assert resolve_backend("auto", has_nvidia=False) == "mvtools"
    with pytest.raises(ValueError):
        resolve_backend("cuda", has_nvidia=True)


def test_mpv_quote_counts_utf8_bytes():
    # mpv 的 %n% 前缀按字节计长度，中文路径按字符计会截断
    assert mpv_quote("C:/a") == "%4%C:/a"
    assert mpv_quote("D:/视频") == "%9%D:/视频"


def test_invalid_backend_or_multiplier_rejected():
    with pytest.raises(ValueError):
        build_pipeline_script(face_shaping=False, face_model_path=None, warp_params_path=None,
                              interp_backend="trt", interp_multiplier=8)
    with pytest.raises(ValueError):
        build_pipeline_script(face_shaping=False, face_model_path=None, warp_params_path=None,
                              interp_backend="cuda", interp_multiplier=2)


# ---------- 用假的 VapourSynth 执行模板，记录实际调用 ----------

class FakeClip:
    def __init__(self, made_by: str):
        self.made_by = made_by
        self.width, self.height = SOURCE_W, SOURCE_H


class FakeVS:
    def __init__(self):
        self.calls: list[tuple[str, tuple, dict]] = []

    def record(self, name, args, kwargs):
        self.calls.append((name, args, kwargs))
        clip = FakeClip(name)
        clip.set_output = lambda: self.calls.append(("set_output", (clip,), {}))
        return clip

    def namespace(self, ns):
        return types.SimpleNamespace(**{
            fn: (lambda *a, _n=f"{ns}.{fn}", **k: self.record(_n, a, k))
            for fn in ("AssumeFPS", "ModifyFrame", "AddBorders", "Crop", "LoadPlugin", "Bicubic",
                       "Super", "Analyse", "FlowFPS")
        })

    def names(self):
        return [c[0] for c in self.calls]

    def first(self, name):
        return next(c for c in self.calls if c[0] == name)


@pytest.fixture
def run_script(monkeypatch):
    def run(script: str) -> FakeVS:
        fake = FakeVS()
        core = types.SimpleNamespace(std=fake.namespace("std"), resize=fake.namespace("resize"), mv=fake.namespace("mv"))
        vs_mod = types.ModuleType("vapoursynth")
        vs_mod.core, vs_mod.RGB24, vs_mod.RGBS, vs_mod.YUV420P8 = core, "RGB24", "RGBS", "YUV420P8"
        vsmlrt = types.ModuleType("vsmlrt")
        vsmlrt.RIFE = lambda *a, **k: fake.record("RIFE", a, k)
        vsmlrt.Backend = types.SimpleNamespace(TRT=lambda **k: "TRT", ORT_CUDA=lambda **k: "ORT_CUDA")
        vsmlrt.RIFEModel = types.SimpleNamespace(v4_6="v4_6")
        face_warp = types.ModuleType("inkplayer.features.beauty.face_warp")
        face_warp.FaceBeautyProcessor = lambda model, params: object()
        monkeypatch.setitem(sys.modules, "vapoursynth", vs_mod)
        monkeypatch.setitem(sys.modules, "vsmlrt", vsmlrt)
        monkeypatch.setitem(sys.modules, "inkplayer.features.beauty.face_warp", face_warp)
        monkeypatch.delenv("INKPLAYER_VSMLRT_DIR", raising=False)
        exec(compile(script, "pipeline.vpy", "exec"),
             {"video_in": FakeClip("video_in"), "container_fps": 24000 / 1001, "display_fps": 60.0})
        return fake

    return run


def _script(face: bool, backend: str | None, tmp_path: Path, multiplier: int = 2) -> str:
    return build_pipeline_script(
        face_shaping=face,
        face_model_path=tmp_path / "face_landmarker.task" if face else None,
        warp_params_path=tmp_path / "beauty_warp.json" if face else None,
        interp_backend=backend,
        interp_multiplier=multiplier,
    )


@pytest.mark.parametrize("backend", ["trt", "ort_cuda", "mvtools"])
def test_interpolation_only_does_not_need_beauty_dependencies(backend, run_script, tmp_path, monkeypatch):
    # 只开插帧时，不能要求用户装 numpy / mediapipe 等人物美颜依赖
    monkeypatch.setitem(sys.modules, "numpy", None)
    fake = run_script(_script(False, backend, tmp_path))
    assert "std.ModifyFrame" not in fake.names()
    assert fake.names()[-1] == "set_output"


def test_mvtools_binds_fps_before_flowfps(run_script, tmp_path):
    # video_in 没有帧率，FlowFPS 之前必须先 AssumeFPS，否则 MVTools 报错
    names = run_script(_script(False, "mvtools", tmp_path)).names()
    assert names.index("std.AssumeFPS") < names.index("mv.FlowFPS")


def test_rife_pads_1080p_to_multiple_of_32_and_crops_back(run_script, tmp_path):
    fake = run_script(_script(False, "trt", tmp_path, multiplier=3))
    assert fake.first("std.AddBorders")[2] == {"right": 0, "bottom": 8}
    assert fake.first("std.Crop")[2] == {"right": 0, "bottom": 8}
    assert fake.first("RIFE")[2]["multi"] == 3


def test_face_with_rife_feeds_beauty_rgb_directly(run_script, tmp_path):
    # 人物美颜 + RIFE：RIFE 的输入应直接来自美颜后的 RGB 帧，不能先转 YUV 再转回来
    fake = run_script(_script(True, "trt", tmp_path))
    to_rgbs = next(c for c in fake.calls if c[0] == "resize.Bicubic" and c[2].get("format") == "RGBS")
    assert to_rgbs[1][0].made_by == "std.ModifyFrame"
    assert "matrix_in_s" not in to_rgbs[2]


def test_face_with_mvtools_interpolates_the_beautified_frames(run_script, tmp_path):
    names = run_script(_script(True, "mvtools", tmp_path)).names()
    assert names.index("std.ModifyFrame") < names.index("mv.FlowFPS")


def test_face_only_keeps_source_frame_rate(run_script, tmp_path):
    fake = run_script(_script(True, None, tmp_path))
    fps_calls = [c[2] for c in fake.calls if c[0] == "std.AssumeFPS"]
    assert fps_calls[0] == fps_calls[-1]
    assert "RIFE" not in fake.names() and "mv.FlowFPS" not in fake.names()


# ---------- 滤镜挂载与 hwdec ----------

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


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(video_pipeline, "cache_dir", lambda: tmp_path / "cache")
    player = FakePlayer()
    return player, VideoPipelineController(player), tmp_path / "cache" / "pipeline.vpy"


def test_vf_string_protects_windows_drive_colon(pipeline):
    player, ctrl, script_path = pipeline
    ctrl.enable_interpolation(InterpolationConfig(backend="mvtools"), has_nvidia=False)
    vf = player.commands[-1][2]
    assert vf.startswith(f"{PIPE_LABEL}:vapoursynth=file=%")
    assert mpv_quote(script_path.as_posix()) in vf


def test_enable_switches_to_copy_back_and_disable_restores_hwdec(pipeline):
    # vapoursynth 拿不到显存里的帧，必须切 copy-back；关闭后要还原用户原来的硬解设置
    player, ctrl, _ = pipeline
    assert ctrl.enable_interpolation(InterpolationConfig(backend="mvtools"), has_nvidia=False) == "mvtools"
    assert player.props["hwdec"] == "auto-copy-safe"
    assert player.commands[-1][:2] == ("vf", "add")
    ctrl.disable_interpolation()
    assert player.props["hwdec"] == "nvdec"
    assert player.commands[-1] == ("vf", "remove", PIPE_LABEL)


class FailingPlayer(FakePlayer):
    """模拟 mpv 挂载滤镜失败（如没装 VapourSynth）。只对写着指定内容的脚本失败。"""

    def __init__(self, script_path: Path, fail_if_script_contains: str):
        super().__init__()
        self._script_path = script_path
        self._marker = fail_if_script_contains

    def command(self, *args):
        if args[:2] == ("vf", "add") and self._marker in self._script_path.read_text(encoding="utf-8"):
            raise RuntimeError("vf add failed")
        super().command(*args)


def test_failed_enable_rolls_back_state_and_hwdec(tmp_path, monkeypatch):
    # 回归：失败后界面显示已关闭，控制器却仍标记插帧开启，hwdec 停在 copy-back 且不再恢复
    monkeypatch.setattr(video_pipeline, "cache_dir", lambda: tmp_path)
    player = FailingPlayer(tmp_path / "pipeline.vpy", 'BACKEND = "mvtools"')
    ctrl = VideoPipelineController(player)
    with pytest.raises(RuntimeError):
        ctrl.enable_interpolation(InterpolationConfig(backend="mvtools"), has_nvidia=False)
    assert ctrl.interp_enabled is False
    assert player.props["hwdec"] == "nvdec"
    assert not any(c[:2] == ("vf", "add") for c in player.commands)


def test_failed_interpolation_keeps_face_pipeline_running(tmp_path, monkeypatch):
    # 人物美颜已开着时插帧失败，必须把美颜管线恢复回去，而不是两个都没了
    monkeypatch.setattr(video_pipeline, "cache_dir", lambda: tmp_path)
    player = FailingPlayer(tmp_path / "pipeline.vpy", 'BACKEND = "mvtools"')
    ctrl = VideoPipelineController(player)
    ctrl.set_face_shaping(True, tmp_path / "face.task", tmp_path / "warp.json")
    with pytest.raises(RuntimeError):
        ctrl.enable_interpolation(InterpolationConfig(backend="mvtools"), has_nvidia=False)
    assert ctrl.face_shaping is True and ctrl.interp_enabled is False
    assert player.commands[-1][:2] == ("vf", "add")
    assert "FACE_SHAPING = True" in (tmp_path / "pipeline.vpy").read_text(encoding="utf-8")
    assert player.props["hwdec"] == "auto-copy-safe"


def test_hwdec_changed_in_settings_survives_pipeline_detach(pipeline):
    # 回归：插帧开着时把硬解码改成 no，关掉插帧后又被恢复成旧值，要重启才生效
    player, ctrl, _ = pipeline
    ctrl.enable_interpolation(InterpolationConfig(backend="mvtools"), has_nvidia=False)
    ctrl.set_user_hwdec("no")
    assert player.props["hwdec"] == "auto-copy-safe"  # 管线挂着时仍保持 copy-back
    ctrl.disable_interpolation()
    assert player.props["hwdec"] == "no"


def test_hwdec_applies_immediately_without_pipeline(pipeline):
    player, ctrl, _ = pipeline
    ctrl.set_user_hwdec("d3d11va")
    assert player.props["hwdec"] == "d3d11va"


def test_re_enable_does_not_lose_original_hwdec(pipeline):
    player, ctrl, _ = pipeline
    ctrl.enable_interpolation(InterpolationConfig(backend="mvtools"), has_nvidia=False)
    ctrl.enable_interpolation(InterpolationConfig(backend="mvtools", multiplier=3), has_nvidia=False)
    ctrl.disable_interpolation()
    assert player.props["hwdec"] == "nvdec"

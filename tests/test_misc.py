"""GPU 探测、美颜控制器、字幕流程编排。"""

from pathlib import Path

import pytest

from inkplayer.core.cancellation import TaskContext
from inkplayer.core.config import AsrConfig, BeautyConfig, TranslateConfig
from inkplayer.core import gpu
from inkplayer.core.gpu import parse_nvidia_smi_output, resolve_device
from inkplayer.features.beauty.controller import BeautyController, shader_opts
from inkplayer.features.subtitles import service
from inkplayer.features.subtitles.srt_writer import Segment


def test_nvidia_smi_parsing():
    info = parse_nvidia_smi_output("NVIDIA GeForce RTX 3060, 12288\n")
    assert info.name == "NVIDIA GeForce RTX 3060" and info.memory_mb == 12288
    assert parse_nvidia_smi_output("") is None
    assert parse_nvidia_smi_output("garbage") is None


def test_explicit_device_is_respected_and_typos_rejected():
    assert resolve_device("cpu") == "cpu"
    with pytest.raises(ValueError):
        resolve_device("gpu")


def test_ensure_cuda_dll_paths_registers_nvidia_bin_once(monkeypatch, tmp_path):
    bin_dir = tmp_path / "nvidia" / "cublas" / "bin"
    bin_dir.mkdir(parents=True)
    added = []
    monkeypatch.setattr(gpu, "_cuda_paths_checked", False)
    monkeypatch.setattr(gpu, "_registered_cuda_dirs", [])
    monkeypatch.setattr(gpu.sys, "platform", "win32")
    monkeypatch.setattr(gpu.sysconfig, "get_path", lambda name: str(tmp_path))
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(gpu.os, "add_dll_directory", lambda p: added.append(p) or object(), raising=False)

    gpu.ensure_cuda_dll_paths()
    gpu.ensure_cuda_dll_paths()

    assert added == [str(bin_dir)]
    assert str(bin_dir) in gpu.os.environ["PATH"]


def test_mpv_widget_get_set_property_uses_runtime_properties():
    from types import SimpleNamespace
    from inkplayer.player.mpv_widget import MpvWidget

    class FakeMpv:
        def __init__(self):
            self.track_list = [{"id": 1, "type": "video"}, {"id": 2, "type": "audio"}]
            self.hwdec_current = "d3d11va"
            self.set_calls = []

        def _set_property(self, name, value):
            self.set_calls.append((name, value))

        def __getitem__(self, name):
            raise AssertionError("不应通过 options[] 访问运行时属性")

    widget = SimpleNamespace(_mpv=FakeMpv())
    widget.get_property = lambda name: MpvWidget.get_property(widget, name)
    widget.set_property = lambda name, val: MpvWidget.set_property(widget, name, val)
    assert widget.get_property("hwdec-current") == "d3d11va"
    assert MpvWidget.tracks(widget, "audio") == [{"id": 2, "type": "audio"}]
    widget.set_property("hwdec", "auto-copy-safe")
    assert widget._mpv.set_calls == [("hwdec", "auto-copy-safe")]


class RecordingPlayer:
    def __init__(self):
        self.commands = []

    def command(self, *args):
        self.commands.append(args)


def test_beauty_enable_twice_loads_shader_once():
    player = RecordingPlayer()
    ctrl = BeautyController(player)
    ctrl.enable(BeautyConfig())
    ctrl.enable(BeautyConfig(smooth=0.9))
    appends = [c for c in player.commands if c[:3] == ("change-list", "glsl-shaders", "append")]
    assert len(appends) == 1
    assert player.commands[-1] == ("set", "glsl-shader-opts", shader_opts(BeautyConfig(smooth=0.9)))


def test_beauty_update_while_disabled_does_nothing():
    player = RecordingPlayer()
    BeautyController(player).update(BeautyConfig())
    assert player.commands == []


def test_shader_param_names_match_shader_file():
    shader = Path(service.__file__).parents[1].joinpath("beauty", "beauty.glsl").read_text(encoding="utf-8")
    for pair in shader_opts(BeautyConfig()).split(","):
        assert f"//!PARAM {pair.split('=')[0]}" in shader


@pytest.fixture
def fake_pipeline(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "resolve_device", lambda pref: "cpu")
    monkeypatch.setattr(service.model_manager, "ensure_model", lambda key, endpoint: tmp_path / key)
    monkeypatch.setattr(
        service.asr, "transcribe",
        lambda media, model_dir, device, language, ctx: ([Segment(0, 1, "こんにちは")], "ja"),
    )
    media = tmp_path / "movie.mkv"
    media.write_bytes(b"")
    return media


def test_subtitles_written_next_to_video_for_mpv_autoload(fake_pipeline):
    out = service.generate_subtitles(fake_pipeline, AsrConfig(), None, "", TaskContext())
    assert out == fake_pipeline.with_name("movie.ja.srt")
    assert "こんにちは" in out.read_text(encoding="utf-8")


def test_existing_subtitle_with_same_name_is_never_overwritten(fake_pipeline):
    # 回归：用户下载的 movie.ja.srt 会被 AI 识别结果直接覆盖，且无法恢复
    users_own = fake_pipeline.with_name("movie.ja.srt")
    users_own.write_text("1\n00:00:00,000 --> 00:00:01,000\n用户自己的字幕\n", encoding="utf-8")
    first = service.generate_subtitles(fake_pipeline, AsrConfig(), None, "", TaskContext())
    second = service.generate_subtitles(fake_pipeline, AsrConfig(), None, "", TaskContext())
    assert "用户自己的字幕" in users_own.read_text(encoding="utf-8")
    assert (first.name, second.name) == ("movie.ja_2.srt", "movie.ja_3.srt")
    assert "こんにちは" in first.read_text(encoding="utf-8")


def test_same_language_skips_translation(fake_pipeline, monkeypatch):
    monkeypatch.setattr(service, "build_translator", lambda *a: pytest.fail("不应调用翻译"))
    out = service.generate_subtitles(fake_pipeline, AsrConfig(), TranslateConfig(target_language="ja"), "", TaskContext())
    assert out.suffix == ".srt"


def test_translation_produces_bilingual_ass(fake_pipeline, monkeypatch):
    class FakeTranslator:
        def translate(self, texts, source, target, ctx):
            return ["你好" for _ in texts]

    monkeypatch.setattr(service, "build_translator", lambda *a: FakeTranslator())
    out = service.generate_subtitles(fake_pipeline, AsrConfig(), TranslateConfig(), "", TaskContext())
    assert out.name == "movie.ja-zh.ass"
    assert "你好" in out.read_text(encoding="utf-8")

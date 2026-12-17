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
from inkplayer.features.subtitles.translate import TranslationError, to_nllb_code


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
    out = service.generate_subtitles(fake_pipeline, AsrConfig(), None, "", TaskContext()).path
    assert out == fake_pipeline.with_name("movie.ja.srt")
    assert "こんにちは" in out.read_text(encoding="utf-8")


@pytest.mark.parametrize("supported, expected", [
    ({"float32", "float16", "int8_float16", "int8"}, "float16"),  # RTX 系列
    ({"float32", "int8", "int8_float32"}, "int8"),  # GTX 10 系：没有 float16
    ({"float32"}, "float32"),
])
def test_cuda_compute_type_falls_back_when_float16_unsupported(monkeypatch, supported, expected):
    # 回归：CUDA 上固定用 float16，旧显卡有卡有驱动却直接识别失败，也不降级
    import sys
    import types

    from inkplayer.features.subtitles import asr

    fake = types.ModuleType("ctranslate2")
    fake.get_supported_compute_types = lambda device: supported
    monkeypatch.setitem(sys.modules, "ctranslate2", fake)
    assert asr.pick_compute_type("cuda") == expected
    assert asr.pick_compute_type("cpu") == "int8"


def test_no_speech_fails_clearly_without_writing_empty_file(fake_pipeline, monkeypatch):
    # 回归：纯音乐视频会写出 0 字节的 .srt 并提示"字幕生成完成"，用户看不到字幕也不知道原因
    monkeypatch.setattr(service.asr, "transcribe", lambda *a: ([], "en"))
    with pytest.raises(service.NoSpeechError):
        service.generate_subtitles(fake_pipeline, AsrConfig(), None, "", TaskContext())
    assert not list(fake_pipeline.parent.glob("*.srt"))


def test_written_subtitles_have_fixed_timeline(fake_pipeline, monkeypatch):
    monkeypatch.setattr(service.asr, "transcribe", lambda *a: ([Segment(1.0, 1.0, "a"), Segment(0.5, 2.0, "b")], "ja"))
    text = service.generate_subtitles(fake_pipeline, AsrConfig(), None, "", TaskContext()).path.read_text(encoding="utf-8")
    assert "00:00:00,500 --> 00:00:01,000\nb" in text
    assert "00:00:01,000 --> 00:00:01,300\na" in text


def test_existing_subtitle_with_same_name_is_never_overwritten(fake_pipeline):
    # 回归：用户下载的 movie.ja.srt 会被 AI 识别结果直接覆盖，且无法恢复
    users_own = fake_pipeline.with_name("movie.ja.srt")
    users_own.write_text("1\n00:00:00,000 --> 00:00:01,000\n用户自己的字幕\n", encoding="utf-8")
    first = service.generate_subtitles(fake_pipeline, AsrConfig(), None, "", TaskContext()).path
    second = service.generate_subtitles(fake_pipeline, AsrConfig(), None, "", TaskContext()).path
    assert "用户自己的字幕" in users_own.read_text(encoding="utf-8")
    assert (first.name, second.name) == ("movie.ja_2.srt", "movie.ja_3.srt")
    assert "こんにちは" in first.read_text(encoding="utf-8")


def test_same_language_skips_translation(fake_pipeline, monkeypatch):
    monkeypatch.setattr(service, "build_translator", lambda *a: pytest.fail("不应调用翻译"))
    out = service.generate_subtitles(fake_pipeline, AsrConfig(), TranslateConfig(target_language="ja"), "", TaskContext())
    assert out.path.suffix == ".srt"


def test_translation_produces_bilingual_ass(fake_pipeline, monkeypatch):
    class FakeTranslator:
        def translate(self, texts, source, target, ctx):
            return ["你好" for _ in texts]

    monkeypatch.setattr(service, "build_translator", lambda *a: FakeTranslator())
    result = service.generate_subtitles(fake_pipeline, AsrConfig(), TranslateConfig(), "", TaskContext())
    assert result.path.name == "movie.ja-zh.ass" and result.warning == ""
    assert "你好" in result.path.read_text(encoding="utf-8")


@pytest.mark.parametrize("translate_cfg", [
    TranslateConfig(backend="offline", target_language="xx"),
    TranslateConfig(backend="online", api_key=""),
])
def test_translation_problems_found_before_long_recognition(fake_pipeline, monkeypatch, translate_cfg):
    # 回归：识别几十分钟后才报"不支持该语言 / 未填 API Key"，识别全部白做
    monkeypatch.setattr(service.asr, "transcribe", lambda *a: pytest.fail("翻译跑不了时不应开始识别"))
    with pytest.raises(TranslationError):
        service.generate_subtitles(fake_pipeline, AsrConfig(), translate_cfg, "", TaskContext())


def test_translation_failure_still_delivers_recognized_subtitles(fake_pipeline, monkeypatch):
    # 回归：翻译失败时整个任务报错，已写好的 SRT 既不加载也不提示
    class BrokenTranslator:
        def translate(self, texts, source, target, ctx):
            raise TranslationError("在线翻译 HTTP 429")

    monkeypatch.setattr(service, "build_translator", lambda *a: BrokenTranslator())
    result = service.generate_subtitles(fake_pipeline, AsrConfig(), TranslateConfig(), "", TaskContext())
    assert result.path.name == "movie.ja.srt"
    assert "こんにちは" in result.path.read_text(encoding="utf-8")
    assert "翻译失败" in result.warning and "429" in result.warning


def test_regional_and_cantonese_codes_supported_for_offline_translation():
    assert to_nllb_code("zh-TW") == "zho_Hant"
    assert to_nllb_code("yue") == "yue_Hant"
    assert to_nllb_code("ZH") == "zho_Hans"

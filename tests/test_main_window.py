"""主窗口里不依赖 libmpv 的编排逻辑。MainWindow 需要真实 mpv 才能构建，这里用替身对象直接调用方法。"""

from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from inkplayer.features.subtitles.service import SubtitleResult  # noqa: E402
from inkplayer.ui.main_window import MainWindow  # noqa: E402


def _window_stub(current: Path) -> SimpleNamespace:
    return SimpleNamespace(
        _player=SimpleNamespace(current_path=current),
        attached=[], messages=[],
        _attach_subtitle=None, _show_status_message=None,
    )


def _wire(stub: SimpleNamespace) -> SimpleNamespace:
    stub._attach_subtitle = stub.attached.append
    stub._show_status_message = stub.messages.append
    return stub


def test_subtitles_not_attached_after_switching_to_another_video(tmp_path):
    # 回归：识别 A 片期间切到 B 片，完成后 A 的字幕被挂到 B 上并被选中
    a, b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    stub = _wire(_window_stub(current=b))
    MainWindow._on_subtitles_ready(stub, a, SubtitleResult(tmp_path / "a.ja.srt"))
    assert stub.attached == []
    assert "a.mp4" in stub.messages[0] and "a.ja.srt" in stub.messages[0]


class RecordingPlayer:
    def __init__(self):
        self.props = {"hwdec": "auto-safe"}
        self.commands = []

    def command(self, *args):
        self.commands.append(args)

    def get_property(self, name):
        return self.props[name]

    def set_property(self, name, value):
        self.props[name] = value


def test_segmenter_downloaded_later_rebuilds_person_pipeline(tmp_path, monkeypatch):
    # 回归：先只开妆容挂上管线，再勾「仅美颜人物」并下载分割模型；下载完同一组路径的调用被提前返回，
    # 处理器里没有分割模型，提亮只作用在脸上，同时着色器却已卸掉美白
    from inkplayer.core import model_manager
    from inkplayer.core.config import BeautyConfig
    from inkplayer.features import video_pipeline
    from inkplayer.features.video_pipeline import VideoPipelineController

    monkeypatch.setattr(model_manager, "models_dir", lambda: tmp_path / "models")
    monkeypatch.setattr(video_pipeline, "cache_dir", lambda: tmp_path / "cache")
    face_dir = tmp_path / "models" / "face-landmarker"
    face_dir.mkdir(parents=True)
    (face_dir / model_manager.FACE_LANDMARKER_FILENAME).write_bytes(b"face")

    player = RecordingPlayer()
    downloads = []
    stub = SimpleNamespace(
        _beauty=SimpleNamespace(enabled=True),
        _pipeline=VideoPipelineController(player),
        _current_task=None,
        _run_task=lambda name, fn, on_done: downloads.append(name),
        _on_face_model_ready=lambda path: None,
    )
    stub._person_pipeline_active = lambda: MainWindow._person_pipeline_active(stub)
    params = BeautyConfig(person_only=True, blush=0.3)

    MainWindow._sync_face_shaping(stub, params)
    assert stub._pipeline.face_shaping is True  # 妆容先用人脸模型生效
    assert stub._person_pipeline_active() is False  # 美白仍由着色器全画面处理
    assert downloads  # 开始下载分割模型

    (face_dir / model_manager.SELFIE_SEGMENTER_FILENAME).write_bytes(b"seg")
    adds_before = sum(c[:2] == ("vf", "add") for c in player.commands)
    MainWindow._sync_face_shaping(stub, params)  # 下载完成后的重新同步
    assert sum(c[:2] == ("vf", "add") for c in player.commands) == adds_before + 1
    assert stub._person_pipeline_active() is True


def test_subtitles_attached_when_still_playing_same_video(tmp_path):
    a = tmp_path / "a.mp4"
    stub = _wire(_window_stub(current=a))
    MainWindow._on_subtitles_ready(stub, a, SubtitleResult(tmp_path / "a.ja.srt"))
    assert stub.attached == [tmp_path / "a.ja.srt"]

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


class FakeTimer:
    def __init__(self):
        self.active = False

    def start(self):
        self.active = True

    def stop(self):
        self.active = False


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
        _face_detach_timer=FakeTimer(),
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


def test_dragging_slider_across_zero_does_not_rebuild_pipeline(tmp_path, monkeypatch):
    # 回归：腮红从 0 拖到 1% 再拖回 0，每次都 vf remove + vf add，重新加载 MediaPipe（开着插帧还要重载 TensorRT）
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
    no_face_effects = dict(person_only=False, blush=0.0, lip_tint=0.0, eye_makeup=0.0,
                           slim_face=0.0, big_eyes=0.0, chin_v=0.0, slim_nose=0.0)
    blush_zero = BeautyConfig(**no_face_effects)
    blush_on = BeautyConfig(**{**no_face_effects, "blush": 0.3})
    updates = []
    stub = SimpleNamespace(
        _beauty=SimpleNamespace(enabled=True, update=lambda p, person_pipeline_active: updates.append(p)),
        _pipeline=VideoPipelineController(player),
        _current_task=None,
        _face_detach_timer=FakeTimer(),
        _config=SimpleNamespace(beauty=blush_on),
    )
    stub._person_pipeline_active = lambda: MainWindow._person_pipeline_active(stub)

    MainWindow._sync_face_shaping(stub, blush_on)
    for params in (blush_zero, blush_on, blush_zero, blush_on):
        MainWindow._sync_face_shaping(stub, params)
    vf_commands = [c for c in player.commands if c[0] == "vf"]
    assert vf_commands == [vf_commands[0]] and vf_commands[0][1] == "add"  # 只挂载了一次

    MainWindow._sync_face_shaping(stub, blush_zero)  # 最后停在 0
    assert stub._pipeline.face_shaping and stub._face_detach_timer.active
    stub._config.beauty = blush_zero
    MainWindow._detach_face_pipeline_if_unused(stub)  # 定时器到点
    assert stub._pipeline.face_shaping is False


def test_face_model_download_deferred_until_running_task_ends(tmp_path, monkeypatch):
    # 回归：字幕识别进行中开美颜，模型下载被静默跳过，任务结束后也不补做，妆容和五官一直不生效
    from inkplayer.core import model_manager
    from inkplayer.core.config import BeautyConfig
    from inkplayer.features.video_pipeline import VideoPipelineController
    from inkplayer.ui import main_window as main_window_module

    monkeypatch.setattr(model_manager, "models_dir", lambda: tmp_path / "models")  # 模型都还没下载
    monkeypatch.setattr(main_window_module, "QTimer", SimpleNamespace(singleShot=lambda ms, fn: fn()))
    params = BeautyConfig(person_only=True, blush=0.3)
    downloads, messages = [], []
    hidden = SimpleNamespace(setVisible=lambda visible: None, clear=lambda: None)
    stub = SimpleNamespace(
        _beauty=SimpleNamespace(enabled=True),
        _pipeline=VideoPipelineController(RecordingPlayer()),
        _current_task=SimpleNamespace(name="字幕生成"),
        _face_models_pending=False,
        _run_task=lambda name, fn, on_done: downloads.append(name),
        _on_face_model_ready=lambda path: None,
        _face_detach_timer=FakeTimer(),
        _show_status_message=messages.append,
        _config=SimpleNamespace(beauty=params),
        _task_label=hidden, _task_progress=hidden, _task_cancel=hidden,
    )
    stub._sync_face_shaping = lambda p: MainWindow._sync_face_shaping(stub, p)
    stub._retry_pending_face_models = lambda: MainWindow._retry_pending_face_models(stub)

    MainWindow._sync_face_shaping(stub, params)
    assert downloads == [] and stub._face_models_pending
    assert "字幕生成" in messages[-1]

    MainWindow._end_task(stub, "字幕生成完成")
    assert downloads == ["准备人脸与人物分割模型"]
    assert stub._face_models_pending is False


class FakeWindowState:
    """记录主窗口全屏相关调用的替身。"""

    def __init__(self, maximized: bool, playlist_visible: bool):
        self.full, self.maximized = False, maximized
        self.playlist_checked = []
        self.widgets = {name: SimpleNamespace(visible=True) for name in ("title", "controls")}
        self.playlist = SimpleNamespace(visible=playlist_visible)
        for w in (*self.widgets.values(), self.playlist):
            w.setVisible = (lambda target: lambda v: setattr(target, "visible", v))(w)
        self.playlist.isVisible = lambda: self.playlist.visible

    def stub(self) -> SimpleNamespace:
        def show(full, maximized):
            self.full, self.maximized = full, maximized
        return SimpleNamespace(
            isFullScreen=lambda: self.full, isMaximized=lambda: self.maximized,
            showFullScreen=lambda: show(True, self.maximized),
            showMaximized=lambda: show(False, True), showNormal=lambda: show(False, False),
            _title_bar=self.widgets["title"], _controls=SimpleNamespace(
                setVisible=self.widgets["controls"].setVisible, set_playlist_checked=self.playlist_checked.append),
            _playlist=self.playlist, _refresh_status_bar_visibility=lambda: None,
            _was_maximized=False, _playlist_was_visible=True,
        )


@pytest.mark.parametrize("maximized, playlist_visible", [(True, False), (False, True), (True, True)])
def test_leaving_fullscreen_restores_previous_window_state(maximized, playlist_visible):
    # 回归：最大化时进全屏，退出后变成普通大小；隐藏的播放列表也被强制显示出来
    state = FakeWindowState(maximized, playlist_visible)
    stub = state.stub()
    MainWindow._toggle_fullscreen(stub)
    assert state.full and not state.playlist.visible
    MainWindow._toggle_fullscreen(stub)
    assert not state.full
    assert state.maximized is maximized
    assert state.playlist.visible is playlist_visible
    assert state.playlist_checked[-1] is playlist_visible


@pytest.mark.parametrize("reason, expect_failure", [(4, True), (0, False), (2, False)])  # ERROR / EOF / ABORTED
def test_mpv_reports_load_failure_only_for_error_end(reason, expect_failure):
    from inkplayer.player.mpv_widget import MpvWidget

    emitted = []
    stub = SimpleNamespace(load_failed=SimpleNamespace(emit=emitted.append))
    MpvWidget._on_end_file(stub, SimpleNamespace(data=SimpleNamespace(reason=reason, error=-13)))
    assert bool(emitted) is expect_failure


def test_missing_file_is_reported_instead_of_played(tmp_path):
    started, messages = [], []
    stub = SimpleNamespace(_player=SimpleNamespace(play=lambda p, s: started.append(p)), _show_status_message=messages.append)
    assert MainWindow.play(stub, tmp_path / "moved_away.mp4") is False
    assert started == [] and "moved_away.mp4" in messages[0]


def _playlist_stub(tmp_path, existing: set[str]):
    order = [tmp_path / n for n in ("a.mp4", "b.mp4", "c.mp4", "d.mp4")]
    for p in order:
        if p.name in existing:
            p.write_bytes(b"")
    played, messages = [], []
    stub = SimpleNamespace(
        _current_playlist_anchor=lambda: order[0],
        _playlist=SimpleNamespace(next_after=lambda p: order[order.index(p) + 1] if order.index(p) + 1 < len(order) else None),
        _player=SimpleNamespace(current_path=order[0]),
        _show_status_message=messages.append,
    )
    stub.play = lambda p: (played.append(p), p.is_file())[1]
    stub._play_next = lambda: MainWindow._play_next(stub)
    return stub, order, played, messages


def test_autoplay_skips_files_that_no_longer_exist(tmp_path):
    # 回归：播放列表持久化保存，下一集被删除后自动连播就停在这里
    stub, order, played, _ = _playlist_stub(tmp_path, existing={"a.mp4", "c.mp4", "d.mp4"})
    MainWindow._play_next(stub)
    assert played == [order[1], order[2]]  # b 不存在被跳过，播放 c


def test_unplayable_file_reports_and_moves_on(tmp_path):
    # 回归：格式不支持或文件损坏时黑屏且没有任何提示，eof-reached 也不触发，连播中断
    stub, order, played, messages = _playlist_stub(tmp_path, existing={"a.mp4", "b.mp4"})
    MainWindow._on_load_failed(stub, "mpv 错误码 -13")
    assert "a.mp4" in messages[0]
    assert played == [order[1]]


def test_subtitles_attached_when_still_playing_same_video(tmp_path):
    a = tmp_path / "a.mp4"
    stub = _wire(_window_stub(current=a))
    MainWindow._on_subtitles_ready(stub, a, SubtitleResult(tmp_path / "a.ja.srt"))
    assert stub.attached == [tmp_path / "a.ja.srt"]

"""轻美颜、无叠加五官微调、统一视频管线与 PotPlayer 风格 UI 单测。"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

from inkplayer.core.config import BeautyConfig, InterpolationConfig
from inkplayer.features import video_pipeline
from inkplayer.features.beauty.controller import shader_opts
from inkplayer.features.beauty import face_warp
from inkplayer.features.beauty.face_warp import apply_person_beauty_and_makeup, warp_frame_with_landmarks
from inkplayer.features.beauty.presets import PRESETS, needs_face_pipeline
from inkplayer.features.video_pipeline import VideoPipelineController, build_pipeline_script


def test_build_pipeline_script_compiles_for_all_modes(tmp_path):
    model = tmp_path / "face_landmarker.task"
    params = tmp_path / "beauty_warp.json"

    for interp in (None, "mvtools", "trt"):
        script = build_pipeline_script(
            face_shaping=True,
            face_model_path=model,
            warp_params_path=params,
            interp_backend=interp,
            interp_multiplier=2,
        )
        compile(script, "pipeline.vpy", "exec")
        assert "FaceBeautyProcessor" in script


class FakePipePlayer:
    def __init__(self):
        self.props = {"hwdec": ["auto-safe"]}
        self.commands = []

    def command(self, *args):
        self.commands.append(args)

    def get_property(self, name):
        return self.props[name]

    def set_property(self, name, value):
        self.props[name] = value


def test_video_pipeline_coordinates_face_shaping_and_interpolation(tmp_path, monkeypatch):
    monkeypatch.setattr(video_pipeline, "cache_dir", lambda: tmp_path / "cache")
    player = FakePipePlayer()
    ctrl = VideoPipelineController(player)
    model = tmp_path / "face.task"
    params = tmp_path / "warp.json"

    ctrl.set_face_shaping(True, model, params)
    assert player.props["hwdec"] == "auto-copy-safe"
    assert ctrl.face_shaping is True

    backend = ctrl.enable_interpolation(InterpolationConfig(backend="mvtools"), has_nvidia=False)
    assert backend == "mvtools"
    assert ctrl.interp_enabled is True
    assert player.props["hwdec"] == "auto-copy-safe"

    ctrl.disable_interpolation()
    assert player.props["hwdec"] == "auto-copy-safe"

    ctrl.set_face_shaping(False, None, None)
    assert player.props["hwdec"] == ["auto-safe"]


def test_makeup_still_applies_after_turning_off_person_only():
    # 回归：关掉「仅美颜人物」后只调妆容，管线不挂载，腮红/唇釉/眼妆滑杆没有任何效果
    for field in ("blush", "lip_tint", "eye_makeup"):
        params = BeautyConfig(**{**_all_zero(), field: 0.3, "person_only": False})
        assert needs_face_pipeline(params) is True, field


def test_whitening_without_person_only_stays_on_gpu():
    # 不分割人物时，美白等提亮由 GPU 着色器全画面处理，不应为此额外启动逐帧 CPU 管线
    params = BeautyConfig(**{**_all_zero(), "whiten": 0.4, "highlight": 0.2, "person_only": False})
    assert needs_face_pipeline(params) is False
    assert "beauty_whiten=0.400" in shader_opts(params, person_pipeline_active=False)


def _all_zero() -> dict:
    return {name: 0.0 for name, value in vars(BeautyConfig()).items() if isinstance(value, float)}


def _face_at(x: float, y: float = 100.0) -> np.ndarray:
    pts = np.zeros((478, 2), dtype=np.float32)
    pts[:] = [x, y]
    pts[33], pts[263] = [x - 30, y - 20], [x + 30, y - 20]  # 眼距 60
    return pts


def test_faces_matched_by_position_when_detection_order_swaps():
    # 回归：按下标配对时，两个人的返回顺序一对调，平滑后的关键点落在两张脸之间
    previous = [_face_at(100), _face_at(500)]
    smoothed, missed = face_warp.smooth_faces(previous, [_face_at(505), _face_at(102)], missed=0)
    assert missed == 0
    assert abs(smoothed[0][face_warp.NOSE_CENTER_PT, 0] - 505) < 10
    assert abs(smoothed[1][face_warp.NOSE_CENTER_PT, 0] - 102) < 10


def test_face_that_jumped_far_is_not_blended_with_old_position():
    smoothed, _ = face_warp.smooth_faces([_face_at(100)], [_face_at(900)], missed=0)
    assert smoothed[0][face_warp.NOSE_CENTER_PT, 0] == 900


def test_brief_missed_detection_keeps_effect():
    # 回归：漏检一次就清空，侧脸 / 运动模糊时脸型和妆容一闪一闪
    faces = [_face_at(100)]
    kept, missed = face_warp.smooth_faces(faces, [], missed=0)
    assert kept == faces and missed == 1
    kept, missed = face_warp.smooth_faces(kept, [], missed=missed)
    assert kept == faces
    cleared, missed = face_warp.smooth_faces(kept, [], missed=missed)
    assert cleared == [] and missed == face_warp.MAX_MISSED_DETECTIONS


def _processor_without_models(detections, monkeypatch, calls):
    proc = object.__new__(face_warp.FaceBeautyProcessor)
    proc._reset_tracking()
    proc._params = {"big_eyes": 0.5, "blush": 0.3}
    proc._last_param_read = float("inf")  # 不去读参数文件
    queue = list(detections)
    proc._detect = lambda frame, need_segmenter: (queue.pop(0), None)
    monkeypatch.setattr(face_warp, "apply_person_beauty_and_makeup",
                        lambda frame, faces, mask, params: calls.append(("makeup", faces)) or frame)
    monkeypatch.setattr(face_warp, "warp_frame_with_landmarks",
                        lambda frame, faces, params: calls.append(("warp", faces)) or frame)
    return proc


def test_makeup_is_applied_before_warping(monkeypatch):
    # 回归：先变形再用变形前的关键点上妆，开大眼时眼线落到眼白上
    calls = []
    proc = _processor_without_models([[_face_at(100)]], monkeypatch, calls)
    proc.process(np.zeros((4, 4, 3), dtype=np.uint8), frame_number=0)
    assert [c[0] for c in calls] == ["makeup", "warp"]


def test_seeking_resets_tracking_instead_of_blending_old_position(monkeypatch):
    # 回归：拖动进度条后第一次检测会和旧画面的人脸位置按 0.65/0.35 混合
    calls = []
    proc = _processor_without_models([[_face_at(100)], [_face_at(400)]], monkeypatch, calls)
    frame = np.zeros((4, 4, 3), dtype=np.uint8)
    proc.process(frame, frame_number=10)
    proc.process(frame, frame_number=11)  # 连续帧，DETECT_INTERVAL=2 时不检测
    proc.process(frame, frame_number=500)  # 跳转：必须立即重新检测且不混合
    last_faces = calls[-1][1]
    assert last_faces[0][face_warp.NOSE_CENTER_PT, 0] == 400


def test_overflow_limit_keeps_hue_and_leaves_in_range_pixels_alone():
    base = np.array([[161, 140, 125], [120, 95, 80]], dtype=np.float32) / 255
    adjusted = np.array([[1.10, 0.94, 1.08], [0.60, 0.50, 0.45]], dtype=np.float32)
    out = face_warp.limit_overflow_keep_hue(base, adjusted)
    assert np.allclose(out[1], adjusted[1])  # 没溢出：原样保留（预设效果不变）
    assert out[0].max() == pytest.approx(1.0) and out[0].min() >= 0
    delta_in, delta_out = adjusted[0] - base[0], out[0] - base[0]
    assert np.allclose(delta_out / delta_in, delta_out[0] / delta_in[0])  # 各通道同比例缩小，色相不偏


def test_max_brightening_does_not_flatten_skin_to_white():
    # 回归：提亮类参数全部拉满时皮肤顶成 (255,255,255) 或偏品红 (255,240,255)
    pytest.importorskip("cv2")
    img = np.zeros((120, 160, 3), dtype=np.uint8)
    img[:, :] = [199, 178, 163]
    pmask = np.ones((60, 80), dtype=np.float32)
    pts = np.zeros((478, 2), dtype=np.float32)
    pts[:] = [80.0, 60.0]
    pts[33], pts[263] = [65.0, 50.0], [95.0, 50.0]
    maxed = {"person_only": True, "whiten": 1.0, "cool_white": 1.0, "highlight": 1.0, "rosy": 1.0, "contrast": 1.0}
    out = apply_person_beauty_and_makeup(img, [pts], pmask, maxed)
    center = out[40:80, 60:100].reshape(-1, 3).mean(axis=0)
    assert center.min() < 245  # 不是一片纯白
    assert center[0] > center[1] and center[0] >= center[2]  # 仍是暖肤色，没有翻成品红


def test_warp_frame_with_landmarks_modifies_face_pixels_gently():
    img = np.zeros((240, 320, 3), dtype=np.uint8)
    img[::16, :] = 255
    img[:, ::16] = 255
    pts = np.zeros((478, 2), dtype=np.float32)
    pts[:] = [160.0, 120.0]
    for i in (33, 133, 159, 145):
        pts[i] = [130.0, 100.0]
    for i in (362, 263, 386, 374):
        pts[i] = [190.0, 100.0]
    pts[132] = [108.0, 125.0]
    pts[172] = [115.0, 150.0]
    pts[361] = [212.0, 125.0]
    pts[397] = [205.0, 150.0]
    pts[152] = [160.0, 180.0]
    pts[129] = [148.0, 132.0]
    pts[358] = [172.0, 132.0]

    out = warp_frame_with_landmarks(
        img, [pts], {"slim_face": 0.20, "big_eyes": 0.15, "chin_v": 0.10, "slim_nose": 0.10}
    )
    assert out.shape == img.shape and out.dtype == img.dtype
    assert not np.array_equal(out, img)
    # 轻微形变下，整图平均像素差异应保持极克制（避免大面积夸张拉扯）
    mean_diff = float(np.abs(out.astype(np.int16) - img.astype(np.int16)).mean())
    assert mean_diff < 8.0


def test_person_beauty_preserves_background_and_offloads_gpu_shader():
    pure = next(p for p in PRESETS if p.key == "pure_desire")
    reset_p = next(p for p in PRESETS if p.key == "reset")
    assert needs_face_pipeline(pure.config) is True
    assert needs_face_pipeline(reset_p.config) is False

    # 当人物管线激活时，GPU 着色器停用整屏美白以保护墙面/背景
    assert "beauty_whiten=0.000" in shader_opts(pure.config, person_pipeline_active=True)
    assert "beauty_whiten=0.280" in shader_opts(pure.config, person_pipeline_active=False)

    # 造一张右半为米黄墙背景(person_mask=0)、左半为肤色人物(person_mask=1)的测试图
    img = np.zeros((120, 160, 3), dtype=np.uint8)
    img[:, :80] = [200, 160, 140]  # 人物肤色
    img[:, 80:] = [145, 130, 112]  # 米黄墙面背景
    pmask = np.zeros((60, 80), dtype=np.float32)
    pmask[:, :36] = 1.0
    pts = np.zeros((478, 2), dtype=np.float32)
    pts[:] = [40.0, 60.0]
    pts[33], pts[263] = [28.0, 48.0], [52.0, 48.0]
    pts[50], pts[280] = [28.0, 66.0], [52.0, 66.0]
    pts[111], pts[340] = [28.0, 56.0], [52.0, 56.0]
    pts[117], pts[346] = [28.0, 58.0], [52.0, 58.0]

    out = apply_person_beauty_and_makeup(
        img, [pts], pmask,
        {"person_only": True, "whiten": 0.30, "cool_white": 0.35, "highlight": 0.2,
         "rosy": 0.1, "contrast": 0.15, "blush": 0.34, "lip_tint": 0.30, "eye_makeup": 0.35},
    )
    # 墙面右侧远离边界像素必须严格保持原样
    assert np.array_equal(out[:, 110:], img[:, 110:])
    # 人物冷白肤色显著提亮，蓝通道涨幅大于红通道
    diff_face = out[:, :40].mean(axis=(0, 1)) - img[:, :40].mean(axis=(0, 1))
    assert diff_face[2] > diff_face[0] > 5.0


def test_beauty_panel_control_bar_and_playlist_offscreen(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from inkplayer.ui.beauty_panel import BeautyPanel
    from inkplayer.ui.control_bar import ControlBar
    from inkplayer.ui.playlist import PlaylistDock
    from inkplayer.ui.title_bar import TitleBar

    app = QApplication.instance() or QApplication(sys.argv)
    custom = BeautyConfig(smooth=0.61, contrast=0.33, slim_face=0.19)
    panel = BeautyPanel(BeautyConfig(), custom_params=custom)
    emitted = []
    saved = []
    panel.params_changed.connect(emitted.append)
    panel.custom_saved.connect(saved.append)

    oxygen = next(p for p in PRESETS if p.key == "oxygen")
    panel.apply_preset(oxygen)
    assert emitted[-1] == oxygen.config
    assert oxygen.config.slim_face <= 0.30

    # 修改部分参数并存为自定义，再切到复位，然后点自定义恢复
    panel._sliders["smooth"].setValue(77)
    panel.save_as_custom()
    assert saved[-1].smooth == pytest.approx(0.77)

    reset_p = next(p for p in PRESETS if p.key == "reset")
    panel.apply_preset(reset_p)
    assert emitted[-1].smooth == 0.0

    panel.apply_custom()
    assert emitted[-1].smooth == pytest.approx(0.77)

    bar = ControlBar()
    bar.apply_theme("light")
    bar.apply_theme("dark")
    bar.set_duration(120.0)
    bar.set_position(30.0)
    bar.set_paused(False)
    bar.set_muted(True)
    bar.set_demosaic_status(2, 0.45)

    playlist = PlaylistDock()
    changed = []
    playlist.playlist_changed.connect(lambda: changed.append(playlist.paths()))
    playlist.add_paths([Path("a.mp4"), Path("b.mp4"), Path("a.mp4")])
    assert playlist.paths() == [Path("a.mp4"), Path("b.mp4")]
    assert playlist.next_after(Path("a.mp4")) == Path("b.mp4")
    assert playlist.prev_before(Path("b.mp4")) == Path("a.mp4")
    assert len(changed) == 1
    assert playlist._list.horizontalScrollBarPolicy() == pytest.importorskip("PySide6.QtCore").Qt.ScrollBarPolicy.ScrollBarAlwaysOff

    from inkplayer.features.demosaic.queue import DemosaicQueue
    from inkplayer.ui.demosaic_dialog import DemosaicDialog

    dq = DemosaicQueue()
    dlg = DemosaicDialog(dq, lambda: None, lambda: ["lada-cli", "{input}", "{output}"])
    dlg.refresh_state()
    dlg.close()

    title_bar = TitleBar()
    title_bar.set_title("demo.mp4")
    title_bar.apply_theme("dark")

    bar.close()
    panel.close()
    playlist.close()
    title_bar.close()

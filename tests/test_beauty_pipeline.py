"""抖音风美颜、五官液化变形、统一视频管线与现代控制栏 UI 单测。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pytest

from inkplayer.core.config import BeautyConfig, InterpolationConfig
from inkplayer.features import video_pipeline
from inkplayer.features.beauty.face_warp import warp_frame_with_landmarks
from inkplayer.features.beauty.presets import PRESETS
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

    # 关闭插帧但保留五官塑形，hwdec 保持 auto-copy-safe
    ctrl.disable_interpolation()
    assert player.props["hwdec"] == "auto-copy-safe"

    # 再关闭五官塑形，恢复最初保存的 hwdec
    ctrl.set_face_shaping(False, None, None)
    assert player.props["hwdec"] == ["auto-safe"]


def test_warp_frame_with_landmarks_modifies_face_pixels():
    img = np.zeros((240, 320, 3), dtype=np.uint8)
    # 构造棋盘格纹理以便验证像素位移
    img[::16, :] = 255
    img[:, ::16] = 255
    pts = np.zeros((478, 2), dtype=np.float32)
    pts[:] = [160.0, 120.0]
    for i in (33, 133, 159, 145):
        pts[i] = [130.0, 100.0]
    for i in (362, 263, 386, 374):
        pts[i] = [190.0, 100.0]
    pts[1] = [160.0, 120.0]
    pts[4] = [160.0, 125.0]
    pts[152] = [160.0, 180.0]
    pts[234] = [105.0, 125.0]
    pts[454] = [215.0, 125.0]

    out = warp_frame_with_landmarks(img, [pts], {"slim_face": 0.6, "big_eyes": 0.5, "chin_v": 0.3, "slim_nose": 0.3})
    assert out.shape == img.shape and out.dtype == img.dtype
    assert not np.array_equal(out, img)


def test_beauty_panel_and_control_bar_offscreen(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from inkplayer.ui.beauty_panel import BeautyPanel
    from inkplayer.ui.control_bar import ControlBar

    app = QApplication.instance() or QApplication(sys.argv)
    panel = BeautyPanel(BeautyConfig())
    emitted = []
    panel.params_changed.connect(emitted.append)
    douyin = next(p for p in PRESETS if p.key == "douyin")
    panel.apply_preset(douyin)
    assert emitted[-1] == douyin.config

    bar = ControlBar()
    bar.apply_theme("light")
    bar.apply_theme("dark")
    bar.set_duration(120.0)
    bar.set_position(30.0)
    bar.set_paused(False)
    bar.set_muted(True)
    bar.close()
    panel.close()

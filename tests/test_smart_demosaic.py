"""三步智能分段去马赛克单测（区间合并、时间轴切分、无码跳过与高占比回退）。"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import numpy as np

from inkplayer.core.cancellation import TaskContext
from inkplayer.features.demosaic import smart_runner
from inkplayer.features.demosaic.scanner import MosaicSegment, VideoProbeInfo, merge_hit_timestamps, prepare_yolo_batch
from inkplayer.features.demosaic.smart_runner import build_timeline, run_smart_demosaic


def test_merge_hit_timestamps_pads_merges_and_snaps_edges():
    segs = merge_hit_timestamps([0.5, 2.0, 5.0, 20.0, 24.5, 29.4], duration=30.0)
    # 前段 [0, 7] 与后段 [18, 30]（间隔 <= 3s 合并，贴近头尾 <1s 自动吸合到 0.0 / 30.0）
    assert segs == [MosaicSegment(0.0, 7.0), MosaicSegment(18.0, 30.0)]
    assert merge_hit_timestamps([], duration=30.0) == []


def test_build_timeline_alternates_clean_and_mosaic_chunks():
    segs = [MosaicSegment(5.0, 12.0), MosaicSegment(25.0, 30.0)]
    tl = build_timeline(segs, duration=40.0)
    assert tl == [
        (False, 0.0, 5.0),
        (True, 5.0, 12.0),
        (False, 12.0, 25.0),
        (True, 25.0, 30.0),
        (False, 30.0, 40.0),
    ]


def test_prepare_yolo_batch_letterbox_shape_and_dtype():
    img = np.zeros((1080, 1920, 3), dtype=np.uint8)
    tensor = prepare_yolo_batch([img, img], input_size=480)
    assert tensor.shape == (2, 3, 480, 480)
    assert tensor.dtype == np.float16


def test_smart_demosaic_skips_when_no_mosaic(monkeypatch, tmp_path):
    media = tmp_path / "clean.mp4"
    media.write_bytes(b"clean")
    probe = VideoProbeInfo(duration=30.0, fps=Fraction(30, 1), width=1280, height=720, codec_name="h264", has_audio=True)
    monkeypatch.setattr(smart_runner.model_manager, "ensure_model", lambda *_a: tmp_path)
    monkeypatch.setattr(smart_runner, "scan_mosaic_segments", lambda *_a, **_kw: ([], probe))

    res = run_smart_demosaic(media, ["lada-cli", "--input", "{input}", "--output", "{output}"], TaskContext())
    assert res.status == "no_mosaic"
    assert res.output is None


def test_smart_demosaic_falls_back_to_full_on_high_coverage(monkeypatch, tmp_path):
    media = tmp_path / "heavy.mp4"
    media.write_bytes(b"heavy")
    probe = VideoProbeInfo(duration=20.0, fps=Fraction(30, 1), width=1280, height=720, codec_name="h264", has_audio=True)
    monkeypatch.setattr(smart_runner.model_manager, "ensure_model", lambda *_a: tmp_path)
    monkeypatch.setattr(
        smart_runner, "scan_mosaic_segments",
        lambda *_a, **_kw: ([MosaicSegment(0.0, 18.0)], probe),
    )
    called = []

    def fake_full(src, cmd, ctx, output_path=None):
        called.append((src, output_path))
        return output_path

    monkeypatch.setattr(smart_runner, "run_demosaic", fake_full)
    res = run_smart_demosaic(media, ["lada-cli", "--input", "{input}", "--output", "{output}"], TaskContext())
    assert res.status == "exported"
    assert res.output == tmp_path / "heavy_demosaic.mp4"
    assert len(called) == 1

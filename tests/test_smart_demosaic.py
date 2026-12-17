"""三步智能分段去马赛克单测（区间合并、时间轴切分、无码跳过与高占比回退）。"""

from __future__ import annotations

import sys
import types
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from inkplayer.core.cancellation import TaskContext
from inkplayer.features.demosaic import scanner, smart_runner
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


def _fake_av_container(start_s: float, duration_s: int, time_base: Fraction):
    """模拟 PyAV：每秒一帧，帧时间戳从 start_s 开始（蓝光 m2ts 常见约 600 秒）。"""
    frames = [
        types.SimpleNamespace(pts=int((start_s + t) / time_base), time_base=time_base, to_ndarray=lambda format: "frame")
        for t in range(duration_s)
    ]
    container = types.SimpleNamespace(
        start_time=int(start_s * 1_000_000),
        streams=types.SimpleNamespace(video=[types.SimpleNamespace(codec_context=types.SimpleNamespace())]),
        decode=lambda video: iter(frames),
    )

    class Opened:
        def __enter__(self):
            return container

        def __exit__(self, *exc):
            return False

    fake_av = types.ModuleType("av")
    fake_av.time_base = 1_000_000
    fake_av.open = lambda path: Opened()
    return fake_av


def test_scan_times_are_relative_to_file_start_for_m2ts(monkeypatch, tmp_path):
    # 回归：m2ts 时间戳从约 600 秒开始，未减文件起点时 30 秒的片子所有命中都超出时长，被误报"未检测到马赛克"
    duration = 30
    monkeypatch.setitem(sys.modules, "av", _fake_av_container(600.0, duration, Fraction(1, 90000)))
    monkeypatch.setattr(scanner, "probe_video", lambda p: VideoProbeInfo(
        duration=float(duration), fps=Fraction(1), width=64, height=36, codec_name="h264", has_audio=False,
    ))
    session = types.SimpleNamespace(
        get_inputs=lambda: [types.SimpleNamespace(name="images")],
        run=lambda names, feed: [list(feed.values())[0]],
    )
    monkeypatch.setattr(scanner, "create_detector_session", lambda f: session)
    monkeypatch.setattr(scanner, "prepare_yolo_batch", lambda frames, input_size: frames)
    monkeypatch.setattr(scanner, "_has_mosaic_in_outputs", lambda out, thr: [True] * len(out))  # 每帧都有码
    (tmp_path / scanner.DETECTOR_FILENAME).write_bytes(b"")

    segments, _ = scanner.scan_mosaic_segments(tmp_path / "movie.m2ts", tmp_path, TaskContext(), sample_interval_s=1.0)
    assert segments == [MosaicSegment(0.0, float(duration))]


def test_unknown_duration_is_an_error_not_reported_as_clean(monkeypatch, tmp_path):
    # 回归：读不到时长时直接返回空区间，队列显示"未检测到马赛克"，用户以为片子是干净的
    monkeypatch.setitem(sys.modules, "av", types.ModuleType("av"))
    monkeypatch.setattr(scanner, "probe_video", lambda p: VideoProbeInfo(
        duration=0.0, fps=Fraction(30), width=64, height=36, codec_name="h264", has_audio=False,
    ))
    (tmp_path / scanner.DETECTOR_FILENAME).write_bytes(b"")
    with pytest.raises(RuntimeError, match="全片扫描去码"):
        scanner.scan_mosaic_segments(tmp_path / "live.flv", tmp_path, TaskContext())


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


def test_smart_demosaic_uses_concat_filter_for_partial_segments(monkeypatch, tmp_path):
    media = tmp_path / "movie.mp4"
    media.write_bytes(b"movie")
    probe = VideoProbeInfo(duration=40.0, fps=Fraction(30, 1), width=1280, height=720, codec_name="h264", has_audio=True)
    ref_probe = VideoProbeInfo(duration=7.0, fps=Fraction(30, 1), width=1280, height=720, codec_name="hevc", has_audio=False)

    monkeypatch.setattr(smart_runner.model_manager, "ensure_model", lambda *_a: tmp_path)
    monkeypatch.setattr(smart_runner, "scan_mosaic_segments", lambda *_a, **_kw: ([MosaicSegment(10.0, 17.0)], probe))
    monkeypatch.setattr(smart_runner, "resolve_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(smart_runner, "detect_nvidia_gpu", lambda: None)
    monkeypatch.setattr(smart_runner, "probe_video", lambda *_a: ref_probe)
    monkeypatch.setattr(smart_runner, "_run_ffmpeg", lambda args, ctx, duration_s=None: None)
    monkeypatch.setattr(smart_runner, "run_demosaic", lambda src, cmd, ctx, output_path=None: output_path)

    concat_calls = []

    def fake_concat(ffmpeg, inputs, rp, work_dir, out_file, codec, opts, ctx, *, audio_source=None, duration_s=None):
        concat_calls.append((inputs, codec, audio_source))
        out_file.write_bytes(b"joined-mp4")

    monkeypatch.setattr(smart_runner, "_concat_filter_chunk", fake_concat)

    res = run_smart_demosaic(media, ["lada-cli", "--input", "{input}", "--output", "{output}"], TaskContext())
    assert res.status == "exported"
    assert res.output is not None and res.output.read_bytes() == b"joined-mp4"
    assert len(concat_calls) == 1
    inputs, codec, audio_src = concat_calls[0]
    # 3 段时间轴：0..10s(原片), 10..17s(去码输出), 17..40s(原片)
    assert len(inputs) == 3
    assert inputs[0][1:] == (0.0, 10.0)
    assert inputs[1][1:] == (None, None)
    assert inputs[2][1:] == (17.0, 23.0)
    assert codec == "libx265"
    assert audio_src == media


@pytest.mark.parametrize("out_name, expects_faststart", [("x.mp4", True), ("x.mov", True), ("x.mkv", False)])
def test_faststart_flag_only_for_mp4_family_outputs(monkeypatch, tmp_path, out_name, expects_faststart):
    # webm 等源改为输出 mkv 后，mp4 专用的 -movflags 不能再带上
    captured = []
    monkeypatch.setattr(smart_runner, "_run_ffmpeg", lambda args, ctx, duration_s=None: captured.append(args))
    probe = VideoProbeInfo(duration=5.0, fps=Fraction(30), width=64, height=36, codec_name="h264", has_audio=False)
    out_file = tmp_path / out_name
    smart_runner._concat_filter_chunk(
        "ffmpeg", [(tmp_path / "a.mp4", None, None)], probe, tmp_path, out_file, "libx264", [], TaskContext(),
    )
    assert ("-movflags" in captured[0]) is expects_faststart
    assert captured[0][-1] == str(out_file)


FAKE_FFMPEG_PROGRESS = (
    "import sys\n"
    "for us in ('N/A', 2_000_000, 5_000_000, 9_000_000):\n"
    "    print(f'frame=10\\nout_time_us={us}\\nspeed=1.5x\\nprogress=continue', flush=True)\n"
    "print('progress=end', flush=True)\n"
)
FAKE_FFMPEG_ERROR = (
    "import sys\n"
    "print('out_time_us=1000000\\nprogress=continue', flush=True)\n"
    "print('[matroska @ 0x1] Codec not supported', file=sys.stderr, flush=True)\n"
    "sys.exit(1)\n"
)


def test_ffmpeg_progress_is_reported_from_encoded_time():
    # 回归：第 3 步整片编码可能十几分钟，进度一直停在 82%
    reports = []
    smart_runner._run_ffmpeg([sys.executable, "-c", FAKE_FFMPEG_PROGRESS], TaskContext(
        report_callback=lambda f, m: reports.append(f)), duration_s=10.0)
    assert reports == pytest.approx([0.2, 0.5, 0.9])


def test_ffmpeg_error_message_contains_the_error_not_progress_lines():
    # 回归：只附带输出的最后 600 个字符，常常全是统计行，看不到真正的错误
    with pytest.raises(RuntimeError) as info:
        smart_runner._run_ffmpeg([sys.executable, "-c", FAKE_FFMPEG_ERROR], TaskContext(), duration_s=10.0)
    message = str(info.value)
    assert "Codec not supported" in message
    assert "out_time_us" not in message and "progress=" not in message


def test_every_ffmpeg_command_is_quiet_and_reports_progress(monkeypatch, tmp_path):
    captured = []
    monkeypatch.setattr(smart_runner, "_run_ffmpeg", lambda args, ctx, duration_s=None: captured.append(args))
    probe = VideoProbeInfo(duration=5.0, fps=Fraction(30), width=64, height=36, codec_name="h264", has_audio=False)
    smart_runner._concat_filter_chunk(
        "ffmpeg", [(tmp_path / "a.mp4", None, None)], probe, tmp_path, tmp_path / "x.mp4", "libx264", [], TaskContext(),
    )
    flags = smart_runner.FFMPEG_QUIET_PROGRESS
    assert captured[0][1:1 + len(flags)] == flags  # 全局选项要放在输入之前


def test_step2_progress_is_weighted_by_segment_duration(monkeypatch, tmp_path):
    # 3 秒和 30 秒的有码片段以前各占一半进度，进度条忽快忽慢
    media = tmp_path / "movie.mp4"
    media.write_bytes(b"movie")
    probe = VideoProbeInfo(duration=100.0, fps=Fraction(30), width=64, height=36, codec_name="h264", has_audio=False)
    segments = [MosaicSegment(10.0, 13.0), MosaicSegment(50.0, 80.0)]
    monkeypatch.setattr(smart_runner.model_manager, "ensure_model", lambda *_a: tmp_path)
    monkeypatch.setattr(smart_runner, "scan_mosaic_segments", lambda *_a, **_kw: (segments, probe))
    monkeypatch.setattr(smart_runner, "resolve_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(smart_runner, "detect_nvidia_gpu", lambda: None)
    monkeypatch.setattr(smart_runner, "probe_video", lambda *_a: probe)
    monkeypatch.setattr(smart_runner, "_run_ffmpeg", lambda args, ctx, duration_s=None: None)
    monkeypatch.setattr(smart_runner, "run_demosaic", lambda src, cmd, ctx, output_path=None: output_path)
    monkeypatch.setattr(smart_runner, "_concat_filter_chunk", lambda *a, **kw: a[4].write_bytes(b"x"))
    reports = []
    run_smart_demosaic(media, ["lada-cli", "{input}", "{output}"], TaskContext(report_callback=lambda f, m: reports.append((f, m))))
    second_segment_start = next(f for f, m in reports if "截取片段 2/2" in m)
    assert second_segment_start == pytest.approx(smart_runner.STEP2_START + smart_runner.STEP2_SPAN * 3 / 33)


def test_smart_demosaic_batches_when_timeline_exceeds_max_inputs(monkeypatch, tmp_path):
    media = tmp_path / "many.mp4"
    media.write_bytes(b"many")
    probe = VideoProbeInfo(duration=200.0, fps=Fraction(30, 1), width=1280, height=720, codec_name="h264", has_audio=False)
    ref_probe = VideoProbeInfo(duration=2.0, fps=Fraction(30, 1), width=1280, height=720, codec_name="hevc", has_audio=False)

    segs = [MosaicSegment(float(i * 15 + 5), float(i * 15 + 7)) for i in range(12)]  # 25 段 (> MAX_CONCAT_INPUTS=20)
    monkeypatch.setattr(smart_runner.model_manager, "ensure_model", lambda *_a: tmp_path)
    monkeypatch.setattr(smart_runner, "scan_mosaic_segments", lambda *_a, **_kw: (segs, probe))
    monkeypatch.setattr(smart_runner, "resolve_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(smart_runner, "detect_nvidia_gpu", lambda: None)
    monkeypatch.setattr(smart_runner, "probe_video", lambda *_a: ref_probe)
    monkeypatch.setattr(smart_runner, "_run_ffmpeg", lambda args, ctx, duration_s=None: None)
    monkeypatch.setattr(smart_runner, "run_demosaic", lambda src, cmd, ctx, output_path=None: output_path)

    batch_sizes = []

    def fake_concat(ffmpeg, inputs, rp, work_dir, out_file, codec, opts, ctx, *, audio_source=None, duration_s=None):
        batch_sizes.append(len(inputs))
        out_file.write_bytes(b"batch")

    monkeypatch.setattr(smart_runner, "_concat_filter_chunk", fake_concat)

    res = run_smart_demosaic(media, ["lada-cli", "--input", "{input}", "--output", "{output}"], TaskContext())
    assert res.status == "exported"
    assert res.output is not None and res.output.exists()
    # 25 段按 MAX_CONCAT_INPUTS=20 分为 2 批 (20 + 5)，再终合 (2)
    assert batch_sizes == [20, 5, 2]

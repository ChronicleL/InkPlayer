"""第一步：基于 ONNX 快速抽帧扫描视频中的马赛克片段并合并区间。"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any

from inkplayer.core.cancellation import TaskCancelled, TaskContext

if TYPE_CHECKING:  # numpy 属于可选依赖，运行时在函数内导入，保证只装基础依赖时主程序能启动
    import numpy as np

logger = logging.getLogger(__name__)

DETECTOR_FILENAME = "lada_mosaic_detection_model_v4_fast_dynamic_fp16.onnx"
DEFAULT_SCAN_INTERVAL_S = 1.0
DEFAULT_CONF_THRESHOLD = 0.30
DEFAULT_INPUT_SIZE = 480
DEFAULT_BATCH_SIZE = 8
DEFAULT_PAD_S = 2.0
DEFAULT_MERGE_GAP_S = 3.0
DEFAULT_MIN_EDGE_S = 1.0


@dataclass(frozen=True)
class MosaicSegment:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass(frozen=True)
class VideoProbeInfo:
    duration: float
    fps: Fraction
    width: int
    height: int
    codec_name: str
    has_audio: bool
    pix_fmt: str = "yuv420p"
    timescale: int = 90000


def probe_video(media_path: Path) -> VideoProbeInfo:
    """使用 PyAV 读取视频时长、帧率、编码与音轨存在性。"""
    import av

    with av.open(str(media_path)) as container:
        if not container.streams.video:
            raise ValueError(f"文件不包含视频轨: {media_path}")
        vs = container.streams.video[0]
        duration = 0.0
        if vs.duration is not None and vs.time_base is not None:
            duration = float(vs.duration * vs.time_base)
        elif container.duration is not None:
            duration = float(container.duration / av.time_base)
        fps = vs.average_rate or vs.guessed_rate or Fraction(30, 1)
        if fps <= 0:
            fps = Fraction(30, 1)
        timescale = vs.time_base.denominator if vs.time_base and vs.time_base.denominator > 0 else 90000
        return VideoProbeInfo(
            duration=max(0.0, duration),
            fps=fps,
            width=int(vs.width or 0),
            height=int(vs.height or 0),
            codec_name=str(vs.codec_context.name or "h264"),
            has_audio=bool(container.streams.audio),
            pix_fmt=str(vs.pix_fmt or "yuv420p"),
            timescale=int(timescale),
        )


def seconds_from_file_start(pts: int, time_base: Fraction, container_start_s: float) -> float:
    """帧时间换算成相对文件起点的秒数。.ts / .m2ts 的时间戳常从几百秒开始，
    而后续切段用的 ffmpeg -ss 是从文件起点算的，不减掉起点会漏检或整体错位。"""
    return float(pts * time_base) - container_start_s


def merge_hit_timestamps(
    timestamps: list[float],
    duration: float,
    pad_s: float = DEFAULT_PAD_S,
    merge_gap_s: float = DEFAULT_MERGE_GAP_S,
    min_edge_s: float = DEFAULT_MIN_EDGE_S,
) -> list[MosaicSegment]:
    """将命中的零散时间戳扩边并合并为连续区间，避免切出过短的无码边界碎片。"""
    if not timestamps or duration <= 0:
        return []
    raw = sorted(
        (max(0.0, t - pad_s), min(duration, t + pad_s))
        for t in timestamps
    )
    merged: list[list[float]] = []
    for start, end in raw:
        if end <= start:
            continue
        if merged and start - merged[-1][1] <= merge_gap_s:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])

    if not merged:
        return []
    if merged[0][0] < min_edge_s:
        merged[0][0] = 0.0
    if duration - merged[-1][1] < min_edge_s:
        merged[-1][1] = duration
    return [MosaicSegment(start=round(s, 3), end=round(e, 3)) for s, e in merged if e > s]


def prepare_yolo_batch(frames_rgb: list[np.ndarray], input_size: int = DEFAULT_INPUT_SIZE) -> np.ndarray:
    """将一批 RGB uint8 帧缩放到固定正方形 letterbox，输出 float16 NCHW 张量。"""
    import cv2
    import numpy as np

    batch = np.empty((len(frames_rgb), 3, input_size, input_size), dtype=np.float16)
    for i, img in enumerate(frames_rgb):
        ih, iw = img.shape[:2]
        scale = min(input_size / iw, input_size / ih)
        nw, nh = max(1, round(iw * scale)), max(1, round(ih * scale))
        resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((input_size, input_size, 3), 114, dtype=np.uint8)
        top = (input_size - nh) // 2
        left = (input_size - nw) // 2
        canvas[top:top + nh, left:left + nw] = resized
        batch[i] = (canvas.transpose(2, 0, 1).astype(np.float32) * (1.0 / 255.0)).astype(np.float16)
    return batch


def _has_mosaic_in_outputs(pred_batch: np.ndarray, conf_threshold: float) -> list[bool]:
    """YOLO v4-fast 输出为 (B, 38, N)，其中通道 4..5 为各类遮挡置信度。"""
    scores = pred_batch[:, 4:6, :].max(axis=(1, 2))
    return [bool(float(s) >= conf_threshold) for s in scores]


def create_detector_session(model_file: Path) -> Any:
    import onnxruntime as ort

    providers = ["CPUExecutionProvider"]
    available = ort.get_available_providers()
    if "CUDAExecutionProvider" in available:
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    return ort.InferenceSession(str(model_file), providers=providers)


def scan_mosaic_segments(
    media_path: Path,
    model_dir: Path,
    ctx: TaskContext,
    *,
    sample_interval_s: float = DEFAULT_SCAN_INTERVAL_S,
    conf_threshold: float = DEFAULT_CONF_THRESHOLD,
    input_size: int = DEFAULT_INPUT_SIZE,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> tuple[list[MosaicSegment], VideoProbeInfo]:
    """抽帧扫描视频并返回合并后的有码片段与视频元数据。"""
    import av

    model_file = model_dir / DETECTOR_FILENAME
    if not model_file.is_file():
        raise FileNotFoundError(f"缺少马赛克检测模型文件: {model_file}")

    ctx.report(0.0, "准备检测模型...")
    probe = probe_video(media_path)
    if probe.duration <= 0:  # 以前直接当作"没有马赛克"跳过，用户会误以为片子是干净的
        raise RuntimeError("读不到视频时长（常见于直播录制或缺少元数据的文件），无法智能分段；请改用「全片扫描去码」")

    sess = create_detector_session(model_file)
    input_name = sess.get_inputs()[0].name
    interval = max(0.25, float(sample_interval_s))
    hit_times: list[float] = []
    buf_frames: list[np.ndarray] = []
    buf_times: list[float] = []

    def flush_batch() -> None:
        if not buf_frames:
            return
        tensor = prepare_yolo_batch(buf_frames, input_size=input_size)
        outputs = sess.run(None, {input_name: tensor})[0]
        for ts, hit in zip(buf_times, _has_mosaic_in_outputs(outputs, conf_threshold)):
            if hit:
                hit_times.append(ts)
        buf_frames.clear()
        buf_times.clear()

    next_sample = 0.0
    with av.open(str(media_path)) as container:
        vs = container.streams.video[0]
        vs.thread_type = "AUTO"
        vs.codec_context.skip_frame = "NONREF"
        container_start_s = (container.start_time or 0) / av.time_base  # 容器起点，单位微秒
        for frame in container.decode(video=0):
            if ctx.cancel_event.is_set():
                raise TaskCancelled()
            if frame.pts is None:
                ts = next_sample
            else:
                ts = seconds_from_file_start(frame.pts, frame.time_base, container_start_s)
            if ts + 1e-4 < next_sample:
                continue
            buf_frames.append(frame.to_ndarray(format="rgb24"))
            buf_times.append(ts)
            next_sample = ts + interval
            if len(buf_frames) >= batch_size:
                flush_batch()
                frac = min(0.99, ts / probe.duration)
                ctx.report(frac, f"扫描 {frac:.0%}（命中 {len(hit_times)} 处）")
        flush_batch()

    ctx.report(1.0, f"扫描完成，命中 {len(hit_times)} 处")
    segments = merge_hit_timestamps(hit_times, probe.duration)
    logger.info("快速扫描完成 file=%s duration=%.1fs hits=%d segments=%d",
                media_path.name, probe.duration, len(hit_times), len(segments))
    return segments, probe

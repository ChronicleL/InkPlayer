"""三步智能分段去马赛克：快速扫描定位有码段 -> 仅对有码段去码 -> 音画同步打包导出。"""

from __future__ import annotations

import logging
import os
import re
import shutil
import sys
import threading
import uuid
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from inkplayer.core import model_manager
from inkplayer.core.cancellation import TaskCancelled, TaskContext
from inkplayer.core.gpu import detect_nvidia_gpu
from inkplayer.features.demosaic.lada_runner import (
    _terminate_on_cancel, forget_process, output_path_for, resolve_executable, run_demosaic, spawn_process,
)
from inkplayer.features.demosaic.scanner import (
    DEFAULT_SCAN_INTERVAL_S, MosaicSegment, VideoProbeInfo, probe_video, scan_mosaic_segments,
)

logger = logging.getLogger(__name__)

SMART_FULL_FALLBACK_RATIO = 0.75
MIN_CHUNK_DURATION_S = 0.08
MAX_CONCAT_INPUTS = 20
MP4_FAMILY_EXTS = (".mp4", ".mov")
# 只把真正的错误打到 stderr，进度以 key=value 行输出到 stdout，便于解析进度和给出可读的错误
FFMPEG_QUIET_PROGRESS = ["-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1"]
FFMPEG_ERROR_TAIL_LINES = 20
FFMPEG_ERROR_PREVIEW_CHARS = 800
_FFMPEG_PROGRESS_KEY = re.compile(r"[a-z0-9_]+")
STEP2_START, STEP2_SPAN = 0.25, 0.55
STEP3_START = 0.82
MODE_SMART = "smart"
MODE_FULL = "full"


@dataclass(frozen=True)
class DemosaicOutcome:
    status: str  # exported | no_mosaic
    output: Path | None
    segments_count: int = 0
    message: str = "已完成"


def resolve_ffmpeg() -> str:
    found = resolve_executable("ffmpeg")
    if Path(found).is_file():
        return found
    if sys.platform == "win32":
        for drive in ("D:", "C:"):
            candidate = Path(f"{drive}\\tools\\ffmpeg\\ffmpeg.exe")
            if candidate.is_file():
                return str(candidate)
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    raise RuntimeError("找不到 ffmpeg，请确认已安装或配置到 PATH / D:\\tools\\ffmpeg")


def build_timeline(segments: list[MosaicSegment], duration: float) -> list[tuple[bool, float, float]]:
    """把整片时间轴拆分为交替的 (是否有码, start, end) 片段列表。"""
    if not segments or duration <= 0:
        return []
    chunks: list[tuple[bool, float, float]] = []
    cursor = 0.0
    for seg in segments:
        start = max(cursor, min(duration, seg.start))
        end = max(start, min(duration, seg.end))
        if start - cursor >= MIN_CHUNK_DURATION_S:
            chunks.append((False, cursor, start))
        if end - start >= MIN_CHUNK_DURATION_S:
            chunks.append((True, start, end))
        cursor = end
    if duration - cursor >= MIN_CHUNK_DURATION_S:
        chunks.append((False, cursor, duration))
    return chunks


def _report_ffmpeg_progress(ctx: TaskContext, out_time_us: str, duration_s: float) -> None:
    if not out_time_us.isdigit():  # 开头几行可能是 N/A
        return
    fraction = min(1.0, int(out_time_us) / 1_000_000 / duration_s)
    ctx.report(fraction, f"编码 {fraction:.0%}")


def _run_ffmpeg(args: list[str], ctx: TaskContext, duration_s: float | None = None) -> None:
    """args 应包含 FFMPEG_QUIET_PROGRESS：stdout 输出 key=value 进度行，stderr 只有真正的错误。
    给了 duration_s 时按已编码时长上报进度，否则长时间编码期间进度条一动不动。"""
    if ctx.cancel_event.is_set():
        raise TaskCancelled()
    proc = spawn_process(args)
    errors: deque[str] = deque(maxlen=FFMPEG_ERROR_TAIL_LINES)
    try:
        watcher = threading.Thread(target=_terminate_on_cancel, args=(proc, ctx.cancel_event), daemon=True)
        watcher.start()
        if proc.stdout is not None:
            for line in proc.stdout:
                stripped = line.strip()
                key, sep, value = stripped.partition("=")
                if sep and _FFMPEG_PROGRESS_KEY.fullmatch(key):
                    if key == "out_time_us" and duration_s:
                        _report_ffmpeg_progress(ctx, value, duration_s)
                elif stripped:
                    errors.append(stripped)
        code = proc.wait()
    finally:
        forget_process(proc)
    if ctx.cancel_event.is_set():
        raise TaskCancelled()
    if code != 0:
        raise RuntimeError(f"ffmpeg 执行失败（退出码 {code}）:\n" + "\n".join(errors)[-FFMPEG_ERROR_PREVIEW_CHARS:])


def _pick_encoder(codec_name: str, has_gpu: bool, quality_qp: int = 20) -> tuple[str, list[str]]:
    if codec_name == "hevc":
        if has_gpu:
            return "hevc_nvenc", ["-preset", "p4", "-qp", str(quality_qp)]
        return "libx265", ["-preset", "veryfast", "-crf", str(quality_qp)]
    if has_gpu:
        return "h264_nvenc", ["-preset", "p4", "-qp", str(quality_qp)]
    return "libx264", ["-preset", "veryfast", "-crf", str(quality_qp)]


def _sub_context(parent_ctx: TaskContext, base: float, span: float, prefix: str) -> TaskContext:
    def report(frac: float | None, msg: str) -> None:
        mapped = base + max(0.0, min(1.0, frac or 0.0)) * span if frac is not None else None
        parent_ctx.report(mapped, f"{prefix}{msg}" if prefix else msg)

    return TaskContext(report_callback=report, cancel_event=parent_ctx.cancel_event)


def _concat_filter_chunk(
    ffmpeg: str,
    inputs: list[tuple[Path, float | None, float | None]],
    ref_probe: VideoProbeInfo,
    work_dir: Path,
    out_file: Path,
    encode_codec: str,
    encode_opts: list[str],
    ctx: TaskContext,
    *,
    audio_source: Path | None = None,
    duration_s: float | None = None,
) -> None:
    """通过 FFmpeg concat 滤镜独立解码各片段后统一单遍重编码，彻底避免不同编码器直拷拼接花屏。"""
    cmd: list[str] = [ffmpeg, *FFMPEG_QUIET_PROGRESS, "-y"]
    filter_lines: list[str] = []
    fps_expr = f"{ref_probe.fps.numerator}/{ref_probe.fps.denominator}"
    for idx, (path, ss, dur) in enumerate(inputs):
        if ss is not None and dur is not None:
            cmd += ["-ss", f"{ss:.6f}", "-t", f"{dur:.6f}"]
        cmd += ["-i", str(path)]
        filter_lines.append(
            f"[{idx}:v]scale={ref_probe.width}:{ref_probe.height}:force_original_aspect_ratio=disable,"
            f"setsar=1,fps={fps_expr},format={ref_probe.pix_fmt},setpts=PTS-STARTPTS[v{idx}]"
        )

    joined_inputs = "".join(f"[v{i}]" for i in range(len(inputs)))
    filter_lines.append(f"{joined_inputs}concat=n={len(inputs)}:v=1:a=0[vout]")
    filter_graph = ";".join(filter_lines)

    audio_idx: int | None = None
    if audio_source is not None:
        audio_idx = len(inputs)
        cmd += ["-i", str(audio_source)]

    cmd += ["-filter_complex", filter_graph, "-map", "[vout]"]
    if audio_idx is not None:
        cmd += ["-map", f"{audio_idx}:a?", "-c:a", "copy"]
    cmd += ["-c:v", encode_codec, *encode_opts, "-pix_fmt", ref_probe.pix_fmt]
    if out_file.suffix.lower() in MP4_FAMILY_EXTS:  # faststart 是 mp4/mov 封装专用参数
        cmd += ["-movflags", "+faststart"]
    cmd.append(str(out_file))
    _run_ffmpeg(cmd, ctx, duration_s=duration_s)


def run_smart_demosaic(
    media_path: Path,
    command_template: list[str],
    ctx: TaskContext,
    *,
    mode: str = MODE_SMART,
    scan_interval_s: float = DEFAULT_SCAN_INTERVAL_S,
    hf_endpoint: str = "",
    output_path: Path | None = None,
) -> DemosaicOutcome:
    """根据 mode 运行全片或三步智能分段去马赛克，返回导出结果。"""
    target = output_path or output_path_for(media_path)
    if mode == MODE_FULL:
        out = run_demosaic(media_path, command_template, ctx, output_path=target)
        return DemosaicOutcome(status="exported", output=out, segments_count=1, message="已完成")

    ctx.report(0.02, "第 1 步 · 准备检测模型")
    model_dir = model_manager.ensure_model("demosaic-detector-v4-fast", hf_endpoint)
    scan_ctx = _sub_context(ctx, 0.05, 0.20, "第 1 步 · ")
    segments, orig_probe = scan_mosaic_segments(
        media_path, model_dir, scan_ctx, sample_interval_s=scan_interval_s,
    )
    if not segments:
        ctx.report(1.0, "未检测到马赛克")
        return DemosaicOutcome(status="no_mosaic", output=None, segments_count=0, message="未检测到马赛克，已跳过")

    mosaic_dur = sum(s.duration for s in segments)
    coverage = mosaic_dur / orig_probe.duration if orig_probe.duration > 0 else 1.0
    if coverage >= SMART_FULL_FALLBACK_RATIO:
        ctx.report(0.25, f"有码占比 {coverage:.0%}，切换整片去码")
        full_ctx = _sub_context(ctx, 0.25, 0.75, "")
        out = run_demosaic(media_path, command_template, full_ctx, output_path=target)
        return DemosaicOutcome(status="exported", output=out, segments_count=len(segments), message="已完成")

    ffmpeg = resolve_ffmpeg()
    has_gpu = detect_nvidia_gpu() is not None
    timeline = build_timeline(segments, orig_probe.duration)
    target.parent.mkdir(parents=True, exist_ok=True)
    work_dir = target.parent / f".demosaic_work_{uuid.uuid4().hex[:6]}"
    work_dir.mkdir(parents=True, exist_ok=True)

    try:
        mosaic_indices = [idx for idx, (is_m, _, _) in enumerate(timeline) if is_m]
        total_mosaic = len(mosaic_indices)
        part_files: dict[int, Path] = {}
        trim_codec, trim_opts = _pick_encoder("h264", has_gpu, quality_qp=15)

        # 第 2 步：裁剪有码片段并调用 lada-cli 去码。进度按片段时长分配（3 秒和 5 分钟的片段不能各占一样多）
        total_mosaic_dur = sum(timeline[i][2] - timeline[i][1] for i in mosaic_indices) or 1.0
        base_frac = STEP2_START
        for m_idx, tl_idx in enumerate(mosaic_indices):
            _, seg_start, seg_end = timeline[tl_idx]
            seg_dur = seg_end - seg_start
            seg_span = STEP2_SPAN * seg_dur / total_mosaic_dur
            ctx.report(base_frac, f"第 2 步 · 截取片段 {m_idx + 1}/{total_mosaic}")

            seg_in = work_dir / f"mosaic_{tl_idx}_in.mp4"
            seg_out = work_dir / f"mosaic_{tl_idx}_out.mp4"
            _run_ffmpeg(
                [
                    ffmpeg, *FFMPEG_QUIET_PROGRESS, "-y", "-ss", f"{seg_start:.6f}", "-i", str(media_path),
                    "-t", f"{seg_dur:.6f}", "-an",
                    "-c:v", trim_codec, *trim_opts,
                    "-pix_fmt", "yuv420p", str(seg_in),
                ],
                ctx,
            )
            seg_ctx = _sub_context(ctx, base_frac, seg_span, f"第 2 步 · 片段 {m_idx + 1}/{total_mosaic} ")
            part_files[tl_idx] = run_demosaic(seg_in, command_template, seg_ctx, output_path=seg_out)
            seg_in.unlink(missing_ok=True)
            base_frac += seg_span

        # 第 3 步：使用 concat 滤镜统一重编码打包，消除跨编码器切片花屏并完整保留原音轨
        ref_probe: VideoProbeInfo = probe_video(part_files[mosaic_indices[0]])
        out_codec, out_opts = _pick_encoder(ref_probe.codec_name, has_gpu, quality_qp=18)

        timeline_inputs: list[tuple[Path, float | None, float | None]] = []
        for idx, (is_m, s_t, e_t) in enumerate(timeline):
            if is_m:
                timeline_inputs.append((part_files[idx], None, None))
            else:
                timeline_inputs.append((media_path, s_t, e_t - s_t))

        ext = target.suffix or ".mp4"
        partial = target.with_name(f".{target.stem}.{uuid.uuid4().hex[:6]}.partial{ext}")
        ctx.report(STEP3_START, "第 3 步 · 统一编码并合并原音轨")
        try:
            if len(timeline_inputs) <= MAX_CONCAT_INPUTS:
                _concat_filter_chunk(
                    ffmpeg, timeline_inputs, ref_probe, work_dir, partial,
                    out_codec, out_opts, _sub_context(ctx, STEP3_START, 1.0 - STEP3_START, "第 3 步 · "),
                    audio_source=media_path if orig_probe.has_audio else None,
                    duration_s=orig_probe.duration,
                )
            else:
                # 片段极多时分批汇总成少数大段，再终合单遍输出（避免超长命令与过多句柄）
                batches: list[tuple[Path, float | None, float | None]] = []
                total_batches = (len(timeline_inputs) + MAX_CONCAT_INPUTS - 1) // MAX_CONCAT_INPUTS
                for b_idx, start_i in enumerate(range(0, len(timeline_inputs), MAX_CONCAT_INPUTS)):
                    ctx.report(0.82 + 0.12 * (b_idx / total_batches), f"第 3 步 · 合并批次 {b_idx + 1}/{total_batches}")
                    batch_out = work_dir / f"batch_{b_idx}.mp4"
                    _concat_filter_chunk(
                        ffmpeg, timeline_inputs[start_i:start_i + MAX_CONCAT_INPUTS],
                        ref_probe, work_dir, batch_out, out_codec, out_opts, ctx,
                    )
                    batches.append((batch_out, None, None))
                ctx.report(0.95, "第 3 步 · 封装最终视频与原音轨")
                _concat_filter_chunk(
                    ffmpeg, batches, ref_probe, work_dir, partial,
                    out_codec, out_opts, _sub_context(ctx, 0.95, 0.05, "第 3 步 · "),
                    audio_source=media_path if orig_probe.has_audio else None,
                    duration_s=orig_probe.duration,
                )
            partial.replace(target)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise

        ctx.report(1.0, f"已完成（处理 {total_mosaic} 段有码片段）")
        return DemosaicOutcome(
            status="exported",
            output=target,
            segments_count=total_mosaic,
            message=f"已完成（{total_mosaic} 段）",
        )
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

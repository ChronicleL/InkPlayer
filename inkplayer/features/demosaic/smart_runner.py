"""三步智能分段去马赛克：快速扫描定位有码段 -> 仅对有码段去码 -> 音画同步打包导出。"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

from inkplayer.core import model_manager
from inkplayer.core.cancellation import TaskCancelled, TaskContext
from inkplayer.core.gpu import detect_nvidia_gpu
from inkplayer.features.demosaic.lada_runner import (
    _terminate_on_cancel, output_path_for, resolve_executable, run_demosaic,
)
from inkplayer.features.demosaic.scanner import (
    DEFAULT_SCAN_INTERVAL_S, MosaicSegment, VideoProbeInfo, probe_video, scan_mosaic_segments,
)

logger = logging.getLogger(__name__)

SMART_FULL_FALLBACK_RATIO = 0.75
MIN_CHUNK_DURATION_S = 0.08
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


def _run_ffmpeg(args: list[str], ctx: TaskContext) -> None:
    if ctx.cancel_event.is_set():
        raise TaskCancelled()
    proc = subprocess.Popen(
        args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    watcher = threading.Thread(target=_terminate_on_cancel, args=(proc, ctx.cancel_event), daemon=True)
    watcher.start()
    out_tail = proc.stdout.read()[-600:] if proc.stdout is not None else ""
    code = proc.wait()
    if ctx.cancel_event.is_set():
        raise TaskCancelled()
    if code != 0:
        raise RuntimeError(f"ffmpeg 执行失败（退出码 {code}）:\n{out_tail}")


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

        # 第 2 步：裁剪有码片段并调用 lada-cli 去码
        per_seg_span = 0.55 / max(1, total_mosaic)
        for m_idx, tl_idx in enumerate(mosaic_indices):
            _, seg_start, seg_end = timeline[tl_idx]
            seg_dur = seg_end - seg_start
            base_frac = 0.25 + m_idx * per_seg_span
            ctx.report(base_frac, f"第 2 步 · 截取片段 {m_idx + 1}/{total_mosaic}")

            seg_in = work_dir / f"mosaic_{tl_idx}_in.mp4"
            seg_out = work_dir / f"mosaic_{tl_idx}_out.mp4"
            _run_ffmpeg(
                [
                    ffmpeg, "-y", "-ss", f"{seg_start:.6f}", "-i", str(media_path),
                    "-t", f"{seg_dur:.6f}", "-an",
                    "-c:v", trim_codec, *trim_opts,
                    "-pix_fmt", "yuv420p", str(seg_in),
                ],
                ctx,
            )
            seg_ctx = _sub_context(ctx, base_frac, per_seg_span, f"第 2 步 · 片段 {m_idx + 1}/{total_mosaic} ")
            part_files[tl_idx] = run_demosaic(seg_in, command_template, seg_ctx, output_path=seg_out)
            seg_in.unlink(missing_ok=True)

        # 第 3 步：按去码段编码参数导出无码段，拼合并保留原视频音轨
        ref_probe: VideoProbeInfo = probe_video(part_files[mosaic_indices[0]])
        clean_codec, clean_opts = _pick_encoder(ref_probe.codec_name, has_gpu, quality_qp=20)
        clean_indices = [idx for idx, (is_m, _, _) in enumerate(timeline) if not is_m]
        clean_span = 0.14 / max(1, len(clean_indices))

        for c_idx, tl_idx in enumerate(clean_indices):
            _, c_start, c_end = timeline[tl_idx]
            c_dur = c_end - c_start
            ctx.report(0.80 + c_idx * clean_span, f"第 3 步 · 准备无码段 {c_idx + 1}/{len(clean_indices)}")
            clean_file = work_dir / f"clean_{tl_idx}.mp4"
            _run_ffmpeg(
                [
                    ffmpeg, "-y", "-ss", f"{c_start:.6f}", "-i", str(media_path),
                    "-t", f"{c_dur:.6f}", "-an",
                    "-c:v", clean_codec, *clean_opts,
                    "-pix_fmt", ref_probe.pix_fmt,
                    "-r", f"{ref_probe.fps.numerator}/{ref_probe.fps.denominator}",
                    "-video_track_timescale", str(ref_probe.timescale),
                    str(clean_file),
                ],
                ctx,
            )
            part_files[tl_idx] = clean_file

        ctx.report(0.95, "第 3 步 · 合并片段并复用原音轨")
        concat_txt = work_dir / "concat.txt"
        lines = [f"file '{part_files[idx].name}'" for idx in range(len(timeline))]
        concat_txt.write_text("\n".join(lines), encoding="utf-8")

        ext = target.suffix or ".mp4"
        partial = target.with_name(f".{target.stem}.{uuid.uuid4().hex[:6]}.partial{ext}")
        mux_cmd = [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt)]
        if orig_probe.has_audio:
            mux_cmd += ["-i", str(media_path), "-map", "0:v:0", "-map", "1:a?", "-c:v", "copy", "-c:a", "copy"]
        else:
            mux_cmd += ["-map", "0:v:0", "-c:v", "copy"]
        mux_cmd += ["-movflags", "+faststart", str(partial)]

        try:
            _run_ffmpeg(mux_cmd, ctx)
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

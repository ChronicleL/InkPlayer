"""去马赛克：以子进程调用 lada（AGPL-3.0，独立安装），离线处理并导出到原视频同目录。

命令行由配置 demosaic.command 决定，其中 {input} / {output} 为占位符；
已核实 lada-cli v0.11.0 进度输出含百分比，可被 _PROGRESS_RE 正常解析，解析不到时显示为"进度未知"。
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from collections import deque
from pathlib import Path

from inkplayer.core.cancellation import TaskCancelled, TaskContext

logger = logging.getLogger(__name__)

INPUT_PLACEHOLDER = "{input}"
OUTPUT_PLACEHOLDER = "{output}"
DEFAULT_EXPORT_SUFFIX = "_demosaic"
KEEP_CONTAINER_EXTS = (".mp4", ".mkv", ".mov")  # 能装 H.264/HEVC 与常见音频的容器，保留源扩展名
FALLBACK_CONTAINER_EXT = ".mkv"
OUTPUT_TAIL_LINES = 20
ERROR_PREVIEW_CHARS = 800
CANCEL_POLL_S = 0.5
TERMINATE_TIMEOUT_S = 10
_PROGRESS_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# 正在运行的 lada / ffmpeg 子进程。程序退出时要逐个结束：Windows 上父进程退出不会连带结束子进程
_active_procs: set[subprocess.Popen] = set()
_active_lock = threading.Lock()


def spawn_process(command: list[str]) -> subprocess.Popen:
    """启动子进程（合并 stdout/stderr 为文本流）并登记，结束后须调用 forget_process。"""
    proc = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW,
    )
    with _active_lock:
        _active_procs.add(proc)
    return proc


def forget_process(proc: subprocess.Popen) -> None:
    with _active_lock:
        _active_procs.discard(proc)


def kill_process_tree(proc: subprocess.Popen) -> None:
    """连同子进程派生的进程一起结束（lada 可能再启动 ffmpeg 等进程）。"""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
            capture_output=True, creationflags=_NO_WINDOW, timeout=TERMINATE_TIMEOUT_S,
        )
    else:
        proc.kill()
    try:
        proc.wait(timeout=TERMINATE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        proc.kill()


def terminate_active_processes() -> None:
    with _active_lock:
        procs = list(_active_procs)
    for proc in procs:
        kill_process_tree(proc)


def _extra_search_paths() -> list[str]:
    """收集尚未同步到当前进程 PATH 的用户环境变量路径与常见安装目录。"""
    paths: list[str] = []
    if sys.platform == "win32":
        try:
            import winreg

            for root, subkey in (
                (winreg.HKEY_CURRENT_USER, "Environment"),
                (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
            ):
                try:
                    with winreg.OpenKey(root, subkey) as key:
                        val, _ = winreg.QueryValueEx(key, "Path")
                        if isinstance(val, str):
                            paths.extend(os.path.expandvars(p) for p in val.split(";") if p.strip())
                except OSError:
                    pass
        except ImportError:
            pass
        for drive in ("D:", "C:"):
            paths.extend([f"{drive}\\tools\\lada\\lada", f"{drive}\\tools\\lada"])
    return paths


def resolve_executable(executable: str) -> str:
    """解析可执行程序：优先 PATH，找不到时补充读取 Windows 注册表 Path 与常见目录。"""
    if Path(executable).parent != Path("."):
        return executable
    found = shutil.which(executable)
    if found:
        return found
    extra = _extra_search_paths()
    if extra:
        search_path = os.pathsep.join(extra)
        found = shutil.which(executable, path=search_path)
        if found:
            return found
    return executable


def build_command(template: list[str], input_path: Path, output_path: Path) -> list[str]:
    joined = " ".join(template)
    if INPUT_PLACEHOLDER not in joined or OUTPUT_PLACEHOLDER not in joined:
        raise ValueError("去马赛克命令必须包含 {input} 和 {output} 占位符")
    cmd = [
        arg.replace(INPUT_PLACEHOLDER, str(input_path)).replace(OUTPUT_PLACEHOLDER, str(output_path))
        for arg in template
    ]
    cmd[0] = resolve_executable(cmd[0])
    return cmd


def parse_progress(line: str) -> float | None:
    matches = _PROGRESS_RE.findall(line)
    if not matches:
        return None
    value = float(matches[-1])
    return value / 100 if 0 <= value <= 100 else None


def output_path_for(
    media_path: Path,
    suffix: str = DEFAULT_EXPORT_SUFFIX,
    reserved: set[Path] | None = None,
) -> Path:
    """在原视频所在文件夹生成带后缀的导出路径，避免覆盖已存在或排队中的目标文件。

    输出是 H.264/HEVC 视频 + 原样复制的音频，webm（只收 VP8/VP9/AV1）、rmvb 等容器装不下，
    会在全部处理完后的最后一步才失败，所以这些格式统一改为 mkv。
    """
    ext = media_path.suffix.lower()
    if ext not in KEEP_CONTAINER_EXTS:
        ext = FALLBACK_CONTAINER_EXT
    taken = reserved or set()
    candidate = media_path.with_name(f"{media_path.stem}{suffix}{ext}")
    if not candidate.exists() and candidate not in taken:
        return candidate
    index = 2
    while True:
        alt = media_path.with_name(f"{media_path.stem}{suffix}_{index}{ext}")
        if not alt.exists() and alt not in taken:
            return alt
        index += 1


def _terminate_on_cancel(proc: subprocess.Popen, cancel_event: threading.Event) -> None:
    while proc.poll() is None:
        if cancel_event.wait(CANCEL_POLL_S):
            kill_process_tree(proc)
            return


def run_demosaic(
    media_path: Path,
    command_template: list[str],
    ctx: TaskContext,
    output_path: Path | None = None,
) -> Path:
    output = output_path or output_path_for(media_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    ext = output.suffix or ".mp4"
    partial = output.with_name(f".{output.stem}.{uuid.uuid4().hex[:6]}.partial{ext}")
    command = build_command(command_template, media_path, partial)

    ctx.report(None, "启动去马赛克")
    try:
        proc = spawn_process(command)
    except FileNotFoundError as exc:
        raise RuntimeError(f"找不到去马赛克程序 {command[0]!r}，请先安装 lada 并在设置中配置命令") from exc

    try:
        watcher = threading.Thread(target=_terminate_on_cancel, args=(proc, ctx.cancel_event), daemon=True)
        watcher.start()
        tail: deque[str] = deque(maxlen=OUTPUT_TAIL_LINES)
        if proc.stdout is not None:
            for line in proc.stdout:  # 文本模式会把 \r 进度刷新也当作换行
                tail.append(line)
                progress = parse_progress(line)
                if progress is not None:
                    ctx.report(progress, f"处理中 {progress:.0%}")
        return_code = proc.wait()
    finally:
        forget_process(proc)

    if ctx.cancel_event.is_set():
        partial.unlink(missing_ok=True)
        raise TaskCancelled()
    if return_code != 0:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"去马赛克失败（退出码 {return_code}）:\n{''.join(tail)[-ERROR_PREVIEW_CHARS:]}")
    if not partial.is_file() or partial.stat().st_size == 0:  # 否则下面 replace 只会报看不懂的 WinError 2
        partial.unlink(missing_ok=True)
        raise RuntimeError(
            "lada 已正常结束，但没有生成输出文件（可能是命令参数不对）。lada 的输出：\n"
            + "".join(tail)[-ERROR_PREVIEW_CHARS:]
        )
    partial.replace(output)
    return output

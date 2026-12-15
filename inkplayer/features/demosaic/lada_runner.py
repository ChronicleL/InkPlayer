"""去马赛克：以子进程调用 lada（AGPL-3.0，独立安装），离线处理后输出缓存文件。

命令行由配置 demosaic.command 决定，其中 {input} / {output} 为占位符；
已核实 lada-cli v0.11.0 进度输出含百分比，可被 _PROGRESS_RE 正常解析，解析不到时显示为"进度未知"。
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

from inkplayer.core.cancellation import TaskCancelled, TaskContext
from inkplayer.core.config import cache_dir

logger = logging.getLogger(__name__)

INPUT_PLACEHOLDER = "{input}"
OUTPUT_PLACEHOLDER = "{output}"
CACHE_KEY_CHARS = 10
OUTPUT_TAIL_LINES = 20
ERROR_PREVIEW_CHARS = 800
CANCEL_POLL_S = 0.5
TERMINATE_TIMEOUT_S = 10
_PROGRESS_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")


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


def output_path_for(media_path: Path) -> Path:
    """缓存文件名包含源文件路径 + 修改时间的哈希，源文件变化后不会误用旧结果。"""
    resolved = media_path.resolve()
    key = f"{resolved}|{resolved.stat().st_mtime_ns}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:CACHE_KEY_CHARS]
    return cache_dir() / "demosaic" / f"{media_path.stem}.{digest}.mp4"


def _terminate_on_cancel(proc: subprocess.Popen, cancel_event: threading.Event) -> None:
    while proc.poll() is None:
        if cancel_event.wait(CANCEL_POLL_S):
            proc.terminate()
            try:
                proc.wait(timeout=TERMINATE_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                proc.kill()
            return


def run_demosaic(media_path: Path, command_template: list[str], ctx: TaskContext) -> Path:
    output = output_path_for(media_path)
    if output.exists():
        logger.info("复用去马赛克缓存 path=%s", output)
        return output
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_name(output.stem + ".partial.mp4")
    command = build_command(command_template, media_path, partial)

    ctx.report(None, "启动去马赛克")
    try:
        proc = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"找不到去马赛克程序 {command[0]!r}，请先安装 lada 并在设置中配置命令") from exc

    watcher = threading.Thread(target=_terminate_on_cancel, args=(proc, ctx.cancel_event), daemon=True)
    watcher.start()
    tail: deque[str] = deque(maxlen=OUTPUT_TAIL_LINES)
    for line in proc.stdout:  # 文本模式会把 \r 进度刷新也当作换行
        tail.append(line)
        progress = parse_progress(line)
        if progress is not None:
            ctx.report(progress, f"去马赛克 {progress:.0%}")
    return_code = proc.wait()

    if ctx.cancel_event.is_set():
        partial.unlink(missing_ok=True)
        raise TaskCancelled()
    if return_code != 0:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"去马赛克失败（退出码 {return_code}）:\n{''.join(tail)[-ERROR_PREVIEW_CHARS:]}")
    partial.replace(output)
    return output

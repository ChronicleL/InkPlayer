import subprocess
import sys
import threading
import time

import pytest

from inkplayer.core.cancellation import TaskCancelled, TaskContext
from inkplayer.features.demosaic import lada_runner
from inkplayer.features.demosaic.lada_runner import (
    build_command, output_path_for, parse_progress, resolve_executable, run_demosaic,
)
from inkplayer.features.demosaic.queue import STATUS_COMPLETED, DemosaicQueue

# 模拟 lada-cli：打印进度并把输入复制到输出
FAKE_OK = (
    "import shutil, sys\n"
    "for p in (10, 55.5, 100): print(f'progress {p}%', flush=True)\n"
    "shutil.copyfile(sys.argv[1], sys.argv[2])\n"
)
FAKE_FAIL = "import sys; print('model not found', flush=True); sys.exit(3)"
FAKE_SLOW = "import time\nprint('1%', flush=True)\ntime.sleep(30)\n"


def _template(script):
    return [sys.executable, "-c", script, "{input}", "{output}"]


@pytest.fixture
def media(tmp_path):
    path = tmp_path / "video.mp4"
    path.write_bytes(b"fake video")
    return path


def test_build_command_requires_both_placeholders():
    with pytest.raises(ValueError):
        build_command(["lada-cli", "{input}"], "a", "b")


def test_build_command_substitutes_inside_args(tmp_path):
    cmd = build_command(["x", "--in={input}", "{output}"], tmp_path / "a.mp4", tmp_path / "b.mp4")
    assert cmd == ["x", f"--in={tmp_path / 'a.mp4'}", str(tmp_path / "b.mp4")]


def test_parse_progress_takes_last_percentage_and_ignores_garbage():
    assert parse_progress("frame 10% ... total 42.5%") == pytest.approx(0.425)
    assert parse_progress("no numbers here") is None
    assert parse_progress("ratio 250%") is None


def test_output_path_adds_suffix_in_source_dir_and_avoids_overwrite(media):
    first = output_path_for(media)
    assert first == media.parent / "video_demosaic.mp4"
    first.write_bytes(b"existing")
    second = output_path_for(media)
    assert second == media.parent / "video_demosaic_2.mp4"


@pytest.mark.parametrize("source, expected", [
    ("clip.webm", "clip_demosaic.mkv"),  # webm 只收 VP8/VP9/AV1，装不下 H.264/HEVC
    ("clip.rmvb", "clip_demosaic.mkv"),
    ("clip.AVI", "clip_demosaic.mkv"),
    ("clip.ts", "clip_demosaic.mkv"),
    ("clip.mov", "clip_demosaic.mov"),
    ("clip.mkv", "clip_demosaic.mkv"),
])
def test_output_container_can_hold_reencoded_video(tmp_path, source, expected):
    # 回归：沿用源扩展名时，webm/rmvb 要等扫描和 lada 全部跑完，在最后一步才失败
    assert output_path_for(tmp_path / source).name == expected


def test_success_reports_progress_and_exports_next_to_source(media):
    reports = []
    ctx = TaskContext(report_callback=lambda f, m: reports.append(f))
    out = run_demosaic(media, _template(FAKE_OK), ctx)
    assert out == media.parent / "video_demosaic.mp4"
    assert out.read_bytes() == b"fake video"
    assert 1.0 in reports
    assert not list(media.parent.glob("*.partial.*"))


def test_second_run_writes_incremented_suffix_without_clobbering(media):
    first = run_demosaic(media, _template(FAKE_OK), TaskContext())
    second = run_demosaic(media, _template(FAKE_OK), TaskContext())
    assert first.name == "video_demosaic.mp4"
    assert second.name == "video_demosaic_2.mp4"


def test_failure_raises_with_tool_output_and_leaves_no_partial(media):
    with pytest.raises(RuntimeError, match="model not found"):
        run_demosaic(media, _template(FAKE_FAIL), TaskContext())
    assert not list(media.parent.glob("*.partial.*"))
    assert not (media.parent / "video_demosaic.mp4").exists()


def test_lada_exiting_without_output_gives_readable_error(media):
    # 回归：退出码为 0 但没写文件时，只报 [WinError 2] ... .partial.mp4，用户看不懂
    no_output = "print('nothing to do', flush=True)"
    with pytest.raises(RuntimeError, match="没有生成输出文件") as info:
        run_demosaic(media, _template(no_output), TaskContext())
    assert "nothing to do" in str(info.value)


def test_missing_executable_gives_actionable_error(media):
    with pytest.raises(RuntimeError, match="lada"):
        run_demosaic(media, ["definitely-not-a-real-exe-xyz", "{input}", "{output}"], TaskContext())


def test_cancel_terminates_process_and_cleans_up(media):
    cancel = threading.Event()
    ctx = TaskContext(report_callback=lambda f, m: f > 0 and cancel.set(), cancel_event=cancel)
    with pytest.raises(TaskCancelled):
        run_demosaic(media, _template(FAKE_SLOW), ctx)
    assert not list(media.parent.glob("*.partial.*"))


def test_demosaic_queue_runs_sequentially_with_suffix(monkeypatch, media):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    queue = DemosaicQueue(runner=run_demosaic)
    finished = []
    queue.job_finished.connect(finished.append)
    jobs = queue.enqueue([media, media], _template(FAKE_OK))
    assert len(jobs) == 2
    assert jobs[0].output.name == "video_demosaic.mp4"
    assert jobs[1].output.name == "video_demosaic_2.mp4"

    timer = QTimer()
    timer.timeout.connect(lambda: len(finished) >= 2 and app.quit())
    timer.start(30)
    QTimer.singleShot(4000, app.quit)
    app.exec()
    timer.stop()

    assert len(finished) == 2
    assert all(j.status == STATUS_COMPLETED and j.output.exists() for j in queue.jobs())


def _wait_until(predicate, timeout_s=10.0):
    deadline = time.monotonic() + timeout_s
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("等待超时")
        time.sleep(0.02)


def _pid_alive(pid: int) -> bool:
    out = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, errors="replace",
    ).stdout
    return str(pid) in out


def test_queue_shutdown_stops_running_lada_and_removes_partial(monkeypatch, media):
    # 回归：关闭播放器时只发取消信号不等待，守护线程随解释器退出被杀，lada 在后台继续跑并留下半成品
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication(sys.argv)
    queue = DemosaicQueue(runner=run_demosaic)
    queue.enqueue([media], _template(FAKE_SLOW))
    _wait_until(lambda: bool(lada_runner._active_procs))
    proc = next(iter(lada_runner._active_procs))

    started = time.monotonic()
    assert queue.shutdown(timeout_s=10) is True
    assert time.monotonic() - started < 5  # 不能等到假 lada 自己睡完 30 秒
    assert proc.poll() is not None
    assert not lada_runner._active_procs
    assert not list(media.parent.glob("*.partial.*"))
    assert not (media.parent / "video_demosaic.mp4").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="进程树结束只在 Windows 上用 taskkill 实现")
def test_cancel_also_kills_processes_spawned_by_lada(monkeypatch, media):
    # lada 可能再启动 ffmpeg 等子进程；只结束 lada 本身时它们会继续运行、占着工作目录，
    # 而且它们继承了输出管道，读输出的循环要等它们自己退出，取消会卡住很久
    spawns_child = (
        "import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "print(f'child={child.pid}', flush=True)\n"
        "print('1%', flush=True)\n"
        "time.sleep(60)\n"
    )
    child_pids = []
    original_parse = lada_runner.parse_progress

    def capture_child_pid(line):
        if line.startswith("child="):
            child_pids.append(int(line.split("=")[1]))
        return original_parse(line)

    monkeypatch.setattr(lada_runner, "parse_progress", capture_child_pid)
    cancel = threading.Event()
    ctx = TaskContext(report_callback=lambda f, m: f > 0 and cancel.set(), cancel_event=cancel)
    started = time.monotonic()
    with pytest.raises(TaskCancelled):
        run_demosaic(media, _template(spawns_child), ctx)
    assert time.monotonic() - started < 10
    assert child_pids and not _pid_alive(child_pids[0])


def test_resolve_executable_falls_back_to_extra_paths(monkeypatch, tmp_path):
    exe = tmp_path / "lada-cli.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(lada_runner, "_extra_search_paths", lambda: [str(tmp_path)])
    resolved = resolve_executable("lada-cli")
    assert resolved.lower() == str(exe).lower()

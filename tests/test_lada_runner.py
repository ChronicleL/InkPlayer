import sys
import threading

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


def test_resolve_executable_falls_back_to_extra_paths(monkeypatch, tmp_path):
    exe = tmp_path / "lada-cli.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(lada_runner, "_extra_search_paths", lambda: [str(tmp_path)])
    resolved = resolve_executable("lada-cli")
    assert resolved.lower() == str(exe).lower()

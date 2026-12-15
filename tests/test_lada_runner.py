import sys
import threading

import pytest

from inkplayer.core.cancellation import TaskCancelled, TaskContext
from inkplayer.features.demosaic import lada_runner
from inkplayer.features.demosaic.lada_runner import build_command, parse_progress, resolve_executable, run_demosaic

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
def media(tmp_path, monkeypatch):
    monkeypatch.setattr(lada_runner, "cache_dir", lambda: tmp_path / "cache")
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


def test_success_reports_progress_and_produces_output(media):
    reports = []
    ctx = TaskContext(report_callback=lambda f, m: reports.append(f))
    out = run_demosaic(media, _template(FAKE_OK), ctx)
    assert out.read_bytes() == b"fake video"
    assert 1.0 in reports
    assert not list(out.parent.glob("*.partial.*"))


def test_second_run_reuses_cache_without_rerunning(media):
    first = run_demosaic(media, _template(FAKE_OK), TaskContext())
    # 第二次用一个会失败的命令，若真的重跑就会报错
    assert run_demosaic(media, _template(FAKE_FAIL), TaskContext()) == first


def test_failure_raises_with_tool_output_and_leaves_no_partial(media):
    with pytest.raises(RuntimeError, match="model not found"):
        run_demosaic(media, _template(FAKE_FAIL), TaskContext())
    assert not list((media.parent / "cache").rglob("*.mp4"))


def test_missing_executable_gives_actionable_error(media):
    with pytest.raises(RuntimeError, match="lada"):
        run_demosaic(media, ["definitely-not-a-real-exe-xyz", "{input}", "{output}"], TaskContext())


def test_cancel_terminates_process_and_cleans_up(media):
    cancel = threading.Event()
    ctx = TaskContext(report_callback=lambda f, m: f > 0 and cancel.set(), cancel_event=cancel)
    with pytest.raises(TaskCancelled):
        run_demosaic(media, _template(FAKE_SLOW), ctx)
    assert not list((media.parent / "cache").rglob("*.mp4"))


def test_resolve_executable_falls_back_to_extra_paths(monkeypatch, tmp_path):
    exe = tmp_path / "lada-cli.exe"
    exe.write_bytes(b"")
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(lada_runner, "_extra_search_paths", lambda: [str(tmp_path)])
    resolved = resolve_executable("lada-cli")
    assert resolved.lower() == str(exe).lower()

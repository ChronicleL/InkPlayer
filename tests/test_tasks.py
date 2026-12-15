import threading
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication  # noqa: E402

from inkplayer.core.tasks import TaskManager  # noqa: E402

WAIT_TIMEOUT_S = 5


@pytest.fixture(scope="module")
def qapp():
    return QCoreApplication.instance() or QCoreApplication([])


def _wait_for(qapp, predicate):
    deadline = time.monotonic() + WAIT_TIMEOUT_S
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("等待信号超时")
        qapp.processEvents()
        time.sleep(0.005)


def _run(qapp, fn):
    events = []
    handle = TaskManager().create("t", fn)
    handle.finished.connect(lambda r: events.append(("finished", r, threading.current_thread())))
    handle.failed.connect(lambda e: events.append(("failed", e, threading.current_thread())))
    handle.cancelled.connect(lambda: events.append(("cancelled", None, threading.current_thread())))
    handle.start()
    return handle, events


def test_instant_task_result_is_not_lost(qapp):
    # 回归：任务比信号连接更快结束时，结果曾经丢失
    _, events = _run(qapp, lambda ctx: 42)
    _wait_for(qapp, lambda: events)
    kind, result, thread = events[0]
    assert (kind, result) == ("finished", 42)
    assert thread is threading.main_thread()  # UI 回调必须在主线程执行


def test_exception_reported_as_failure_message(qapp):
    def boom(ctx):
        raise RuntimeError("disk full")

    _, events = _run(qapp, boom)
    _wait_for(qapp, lambda: events)
    assert events[0][0] == "failed" and "disk full" in events[0][1]


def test_cancel_reaches_running_task(qapp):
    started = threading.Event()

    def loop(ctx):
        started.set()
        while True:
            ctx.check_cancelled()
            time.sleep(0.01)

    handle, events = _run(qapp, loop)
    started.wait(WAIT_TIMEOUT_S)
    handle.cancel()
    _wait_for(qapp, lambda: events)
    assert events[0][0] == "cancelled"

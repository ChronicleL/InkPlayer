"""后台任务队列：在工作线程执行耗时操作，通过 Qt 信号把进度和结果送回 UI 线程。

用法：handle = manager.create(name, fn)；连接 handle 的信号；最后 handle.start()。
必须先连接再启动，否则任务很快结束时信号会在连接之前发出而丢失。
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal

from inkplayer.core.cancellation import TaskCancelled, TaskContext

logger = logging.getLogger(__name__)


class TaskHandle(QObject):
    progress = Signal(float, str)  # fraction（-1 表示未知）, 说明文字
    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, name: str, fn: Callable[[TaskContext], Any], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.name = name
        self.cancel_event = threading.Event()
        self._fn = fn

    def start(self) -> None:
        threading.Thread(target=self._run, name=f"task-{self.name}", daemon=True).start()

    def cancel(self) -> None:
        self.cancel_event.set()

    def _run(self) -> None:
        ctx = TaskContext(report_callback=self.progress.emit, cancel_event=self.cancel_event)
        logger.info("任务开始 name=%s", self.name)
        try:
            result = self._fn(ctx)
        except TaskCancelled:
            logger.info("任务取消 name=%s", self.name)
            self.cancelled.emit()
        except Exception as exc:  # 边界：任何失败都要回报给 UI
            logger.exception("任务失败 name=%s", self.name)
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            logger.info("任务完成 name=%s", self.name)
            self.finished.emit(result)


class TaskManager(QObject):
    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._active: set[TaskHandle] = set()

    def create(self, name: str, fn: Callable[[TaskContext], Any]) -> TaskHandle:
        handle = TaskHandle(name, fn, parent=self)
        self._active.add(handle)
        for signal in (handle.finished, handle.failed, handle.cancelled):
            signal.connect(lambda *_: self._active.discard(handle))
        return handle

    def cancel_all(self) -> None:
        for handle in list(self._active):
            handle.cancel()

"""后台任务的进度上报与取消（不依赖 Qt，便于在功能模块和测试中使用）。"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field

# 进度未知时上报的 fraction
INDETERMINATE = -1.0


class TaskCancelled(Exception):
    """任务被用户取消。"""


@dataclass
class TaskContext:
    report_callback: Callable[[float, str], None] = lambda fraction, message: None
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def report(self, fraction: float | None, message: str = "") -> None:
        value = INDETERMINATE if fraction is None else max(0.0, min(1.0, fraction))
        self.report_callback(value, message)

    def check_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise TaskCancelled()

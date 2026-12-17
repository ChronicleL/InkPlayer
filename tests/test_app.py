"""程序入口：未捕获异常的处理。"""

import logging
import sys

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from inkplayer.app import install_exception_hook  # noqa: E402


class Emitter(QObject):
    fired = Signal()


def test_exception_in_qt_slot_is_logged_and_shown(monkeypatch, caplog):
    # 回归：用 pythonw 启动时 stderr 为 None，槽函数里的异常既不显示也不进日志，用户只觉得"点了没反应"
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)  # 测试结束后还原
    monkeypatch.setattr(sys, "stderr", None)
    QApplication.instance() or QApplication([])
    shown = []
    install_exception_hook(shown.append)

    def broken_slot():
        raise RuntimeError("截图目录不可写")

    emitter = Emitter()
    emitter.fired.connect(broken_slot)
    with caplog.at_level(logging.CRITICAL, logger="inkplayer.app"):
        emitter.fired.emit()

    assert shown and "截图目录不可写" in shown[0] and "inkplayer.log" in shown[0]
    assert any(r.exc_info and r.exc_info[0] is RuntimeError for r in caplog.records)


def test_dialog_failure_does_not_escape_the_hook(monkeypatch, caplog):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)

    def failing_dialog(text):
        raise RuntimeError("no display")

    install_exception_hook(failing_dialog)
    with caplog.at_level(logging.ERROR, logger="inkplayer.app"):
        sys.excepthook(ValueError, ValueError("boom"), None)
    assert any("显示错误对话框失败" in r.message for r in caplog.records)

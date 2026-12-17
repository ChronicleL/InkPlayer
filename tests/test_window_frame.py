"""无边框主窗口的边缘缩放（用假播放内核在离屏模式下构建真实的 MainWindow）。"""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, Qt, Signal  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from inkplayer.core.config import AppConfig  # noqa: E402


class FakeMpv(QWidget):
    time_pos_changed = Signal(float)
    duration_changed = Signal(float)
    pause_changed = Signal(bool)
    file_loaded = Signal()
    end_reached = Signal()
    load_failed = Signal(str)

    def __init__(self, parent=None, **_options):
        super().__init__(parent)
        self.current_path: Path | None = None
        self.props = {"hwdec": "auto-safe"}

    def get_property(self, name):
        return self.props.get(name)

    def set_property(self, name, value):
        self.props[name] = value

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.fixture
def window(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    from inkplayer.ui import main_window

    monkeypatch.setattr(main_window, "MpvWidget", FakeMpv)
    win = main_window.MainWindow(AppConfig())
    opened = []
    monkeypatch.setattr(win, "_open_files_dialog", lambda: opened.append(1))
    win._watermark._on_open = lambda: opened.append(1)
    win.resize(900, 600)
    win.show()
    app.processEvents()
    yield win, opened, app
    win._demosaic_queue.shutdown(1)
    win.close()


def _left_edge(win) -> QPoint:
    return QPoint(2, win.height() // 2)


def test_window_edges_belong_to_the_window_itself(window):
    # 回归：四条边都被子控件盖住，只有底边能缩放；左边缘是水印
    win, _, _ = window
    assert win.childAt(_left_edge(win)) is None
    assert win.childAt(QPoint(win.width() - 2, win.height() // 2)) is None
    assert win.childAt(QPoint(win.width() // 2, 2)) is None


def test_pressing_left_edge_resizes_instead_of_opening_file_dialog(window):
    win, opened, app = window
    width_before = win.width()
    target = win.childAt(_left_edge(win)) or win
    QTest.mousePress(target, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _left_edge(win))
    QTest.mouseMove(target, _left_edge(win) - QPoint(60, 0))
    QTest.mouseRelease(target, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _left_edge(win) - QPoint(60, 0))
    app.processEvents()
    assert opened == []
    assert win.width() > width_before


def test_no_border_when_maximized(window):
    win, _, app = window
    assert win.contentsMargins().left() > 0
    win.showMaximized()
    app.processEvents()
    assert win.contentsMargins().left() == 0

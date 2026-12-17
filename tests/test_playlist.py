"""播放列表的键盘操作：列表有焦点时，方向键 / 回车 / Delete 归列表，不触发主窗口的全局快捷键。"""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QAction, QKeySequence  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget  # noqa: E402

from inkplayer.ui.playlist import PlaylistDock  # noqa: E402

PATHS = [Path(f"D:/videos/{i}.mp4") for i in range(3)]


@pytest.fixture
def window(monkeypatch):
    """模拟主窗口：上下键绑成音量快捷键（和 MainWindow 一样挂在窗口上）。"""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    win = QWidget()
    volume_changes = []
    for key, step in (("Up", 5), ("Down", -5)):
        action = QAction(win)
        action.setShortcut(QKeySequence(key))
        action.triggered.connect(lambda _=False, s=step: volume_changes.append(s))
        win.addAction(action)
    playlist = PlaylistDock(win)
    QVBoxLayout(win).addWidget(playlist)
    playlist.add_paths(PATHS)
    win.show()
    win.activateWindow()
    playlist._list.setFocus()
    playlist._list.setCurrentRow(0)
    app.processEvents()
    yield playlist, volume_changes, app
    win.close()


def test_arrow_keys_move_selection_instead_of_changing_volume(window):
    # 回归：焦点在播放列表时按 ↓ 调的是音量，选中项不动
    playlist, volume_changes, _ = window
    QTest.keyClick(playlist._list, Qt.Key.Key_Down)
    assert volume_changes == []
    assert playlist._list.currentRow() == 1


def test_enter_plays_selected_item(window):
    playlist, _, _ = window
    played = []
    playlist.play_requested.connect(played.append)
    playlist._list.setCurrentRow(2)
    QTest.keyClick(playlist._list, Qt.Key.Key_Return)
    assert played == [PATHS[2]]


def test_delete_removes_selected_item(window):
    playlist, _, _ = window
    playlist._list.setCurrentRow(1)
    QTest.keyClick(playlist._list, Qt.Key.Key_Delete)
    assert playlist.paths() == [PATHS[0], PATHS[2]]

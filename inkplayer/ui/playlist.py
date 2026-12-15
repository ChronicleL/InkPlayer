"""播放列表停靠栏。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDockWidget, QListWidget, QListWidgetItem, QWidget

PATH_ROLE = Qt.ItemDataRole.UserRole


class PlaylistDock(QDockWidget):
    play_requested = Signal(Path)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("播放列表", parent)
        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(lambda item: self.play_requested.emit(item.data(PATH_ROLE)))
        self.setWidget(self._list)

    def add_paths(self, paths: list[Path]) -> None:
        for path in paths:
            item = QListWidgetItem(path.name)
            item.setData(PATH_ROLE, path)
            item.setToolTip(str(path))
            self._list.addItem(item)

    def mark_current(self, path: Path) -> None:
        for row in range(self._list.count()):
            if self._list.item(row).data(PATH_ROLE) == path:
                self._list.setCurrentRow(row)
                return

    def next_after(self, path: Path) -> Path | None:
        for row in range(self._list.count() - 1):
            if self._list.item(row).data(PATH_ROLE) == path:
                return self._list.item(row + 1).data(PATH_ROLE)
        return None

    def prev_before(self, path: Path) -> Path | None:
        for row in range(1, self._list.count()):
            if self._list.item(row).data(PATH_ROLE) == path:
                return self._list.item(row - 1).data(PATH_ROLE)
        return None

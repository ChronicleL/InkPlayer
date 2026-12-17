"""一体化右侧播放列表面板（参考 PotPlayer：无多余边框、列表自动省略、悬停全名、持久化保存）。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QToolButton,
    QVBoxLayout, QWidget,
)

from inkplayer.ui.theme import palette_for, svg_icon

PATH_ROLE = Qt.ItemDataRole.UserRole
SIDEBAR_WIDTH = 260
# 列表有焦点时这些键归列表（选择、回车播放、Delete 删除），不交给主窗口的全局快捷键（↑↓ 是音量）
LIST_OWNED_KEYS = frozenset({
    Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
    Qt.Key.Key_Home, Qt.Key.Key_End, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Delete,
})


class _PlaylistView(QListWidget):
    delete_pressed = Signal()

    def event(self, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and event.key() in LIST_OWNED_KEYS
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            event.accept()  # 接受 ShortcutOverride 后，Qt 会把按键交给本控件而不是触发快捷键
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Delete:
            self.delete_pressed.emit()
            return
        super().keyPressEvent(event)


class PlaylistDock(QWidget):
    play_requested = Signal(Path)
    add_files_clicked = Signal()
    playlist_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("playlistPanel")
        self.setFixedWidth(SIDEBAR_WIDTH)

        header = QWidget()
        header.setObjectName("playlistHeader")
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(10, 6, 10, 6)
        self._title_lbl = QLabel("播放列表")
        self._count_lbl = QLabel("0 项")
        self._count_lbl.setObjectName("hintLabel")
        h_lay.addWidget(self._title_lbl)
        h_lay.addStretch(1)
        h_lay.addWidget(self._count_lbl)

        self._list = _PlaylistView()
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._list.setWordWrap(False)
        self._list.setUniformItemSizes(True)
        # itemActivated 同时覆盖双击和回车
        self._list.itemActivated.connect(lambda item: self.play_requested.emit(item.data(PATH_ROLE)))
        self._list.delete_pressed.connect(self._remove_selected)

        footer = QWidget()
        footer.setObjectName("playlistFooter")
        f_lay = QHBoxLayout(footer)
        f_lay.setContentsMargins(6, 4, 6, 4)
        f_lay.setSpacing(2)
        self._add_btn = self._footer_btn("添加文件", self.add_files_clicked)
        self._del_btn = self._footer_btn("移除选中项", self._remove_selected)
        self._clear_btn = self._footer_btn("清空列表", self._clear_all)
        self._search = QLineEdit()
        self._search.setPlaceholderText("搜索...")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._apply_filter)
        f_lay.addWidget(self._add_btn)
        f_lay.addWidget(self._del_btn)
        f_lay.addWidget(self._clear_btn)
        f_lay.addWidget(self._search, 1)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(header)
        root.addWidget(self._list, 1)
        root.addWidget(footer)

        self.apply_theme("dark")

    def _footer_btn(self, tip: str, slot) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("flatIconBtn")
        btn.setToolTip(tip)
        btn.clicked.connect(slot)
        return btn

    def apply_theme(self, theme: str) -> None:
        fg = palette_for(theme)["text"]
        self._add_btn.setIcon(svg_icon("plus", fg, 15))
        self._del_btn.setIcon(svg_icon("minus", fg, 15))
        self._clear_btn.setIcon(svg_icon("trash", fg, 15))

    def _update_count(self) -> None:
        self._count_lbl.setText(f"{self._list.count()} 项")

    def _renumber(self) -> None:
        for row in range(self._list.count()):
            item = self._list.item(row)
            path = item.data(PATH_ROLE)
            if isinstance(path, Path):
                item.setText(f"{row + 1}. {path.name}")

    def _remove_selected(self) -> None:
        selected = self._list.selectedItems()
        if not selected:
            return
        for item in selected:
            self._list.takeItem(self._list.row(item))
        self._renumber()
        self._update_count()
        self.playlist_changed.emit()

    def _clear_all(self) -> None:
        if self._list.count() == 0:
            return
        self._list.clear()
        self._update_count()
        self.playlist_changed.emit()

    def _apply_filter(self, keyword: str) -> None:
        needle = keyword.strip().lower()
        for row in range(self._list.count()):
            item = self._list.item(row)
            path = item.data(PATH_ROLE)
            haystack = (path.name if isinstance(path, Path) else item.text()).lower()
            item.setHidden(bool(needle) and needle not in haystack)

    def paths(self) -> list[Path]:
        result: list[Path] = []
        for row in range(self._list.count()):
            path = self._list.item(row).data(PATH_ROLE)
            if isinstance(path, Path):
                result.append(path)
        return result

    def set_paths(self, paths: list[Path]) -> None:
        self._list.clear()
        self.add_paths(paths, notify=False)

    def add_paths(self, paths: list[Path], notify: bool = True) -> None:
        existing = set(self.paths())
        added = False
        for path in paths:
            if path in existing:
                continue
            existing.add(path)
            idx = self._list.count() + 1
            item = QListWidgetItem(f"{idx}. {path.name}")
            item.setData(PATH_ROLE, path)
            item.setToolTip(f"{path.name}\n{path}")
            self._list.addItem(item)
            added = True
        self._apply_filter(self._search.text())
        self._update_count()
        if added and notify:
            self.playlist_changed.emit()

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

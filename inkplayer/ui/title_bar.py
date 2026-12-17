"""无边框一体化顶栏（参考 PotPlayer：左上角品牌下拉菜单 + 中间可拖动 + 右上角控制按钮）。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QWidget

from inkplayer.ui.theme import palette_for, svg_icon

TITLE_BAR_HEIGHT = 30


class TitleBar(QWidget):
    pin_toggled = Signal(bool)
    theme_clicked = Signal()
    minimize_clicked = Signal()
    maximize_clicked = Signal()
    close_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("titleBar")
        self.setFixedHeight(TITLE_BAR_HEIGHT)
        self._drag_offset: QPoint | None = None

        self._brand_btn = QPushButton("InkPlayer")
        self._brand_btn.setObjectName("brandMenuBtn")
        self._brand_btn.setToolTip("打开主菜单")

        self._title_lbl = QLabel("")
        self._title_lbl.setObjectName("titleText")

        self._pin_btn = self._win_btn("置顶窗口", checkable=True)
        self._pin_btn.toggled.connect(self.pin_toggled)
        self._theme_btn = self._win_btn("切换深色 / 浅色主题", slot=self.theme_clicked)
        self._min_btn = self._win_btn("最小化", slot=self.minimize_clicked)
        self._max_btn = self._win_btn("最大化 / 还原", slot=self.maximize_clicked)
        self._close_btn = self._win_btn("关闭", slot=self.close_clicked, is_close=True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._brand_btn)
        layout.addSpacing(8)
        layout.addWidget(self._title_lbl, 1)
        for btn in (self._pin_btn, self._theme_btn, self._min_btn, self._max_btn, self._close_btn):
            layout.addWidget(btn)

        self.apply_theme("dark")

    def _win_btn(self, tip: str, slot=None, checkable: bool = False, is_close: bool = False) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("winCloseBtn" if is_close else "winCtrlBtn")
        btn.setToolTip(tip)
        btn.setCheckable(checkable)
        if slot is not None:
            btn.clicked.connect(slot)
        return btn

    def set_main_menu(self, menu: QMenu) -> None:
        self._brand_btn.setMenu(menu)

    def set_title(self, title: str) -> None:
        self._title_lbl.setText(title)

    def apply_theme(self, theme: str) -> None:
        p = palette_for(theme)
        fg = p["text"]
        pin_fg = p["accent"] if self._pin_btn.isChecked() else fg
        self._pin_btn.setIcon(svg_icon("pin", pin_fg, 14))
        self._theme_btn.setIcon(svg_icon("theme", fg, 14))
        self._min_btn.setIcon(svg_icon("minimize", fg, 14))
        self._max_btn.setIcon(svg_icon("maximize", fg, 14))
        self._close_btn.setIcon(svg_icon("close", fg, 14))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            win = self.window()
            if win and not win.isMaximized() and not win.isFullScreen():
                handle = win.windowHandle()
                if handle is not None and handle.startSystemMove():
                    event.accept()  # 交给系统移动：支持贴边分屏，跨不同 DPI 的显示器也不跳位
                    return
                self._drag_offset = event.globalPosition().toPoint() - win.frameGeometry().topLeft()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            win = self.window()
            if win and not win.isMaximized() and not win.isFullScreen():
                win.move(event.globalPosition().toPoint() - self._drag_offset)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.maximize_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

"""PotPlayer 风格极简底栏：贴顶细长进度条 + 单色紧凑图标播控 + 右侧音频与 AI 快捷按钮。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QMenu, QSlider, QToolButton, QToolTip,
    QVBoxLayout, QWidget,
)

from inkplayer.ui.theme import palette_for, svg_icon

SLIDER_STEPS = 1000
SPEEDS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
DEFAULT_SPEED_INDEX = SPEEDS.index(1.0)
VOLUME_SLIDER_WIDTH = 74


def format_time(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


class SeekSlider(QSlider):
    """贴顶细长进度条：支持点击任意位置秒跳与悬停预览时间。"""

    seek_triggered = Signal(float)  # 0.0 - 1.0 比例

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setObjectName("seekSlider")
        self.setRange(0, SLIDER_STEPS)
        self.setFixedHeight(10)
        self.setMouseTracking(True)
        self._duration = 0.0
        self._press_ratio = 0.0

    def set_duration(self, duration: float) -> None:
        self._duration = max(0.0, duration)

    def _ratio_at(self, x: float) -> float:
        w = max(1, self.width())
        return max(0.0, min(1.0, x / w))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            ratio = self._ratio_at(event.position().x())
            self._press_ratio = ratio
            self.setSliderDown(True)  # 拖动期间 ControlBar.set_position 不再把滑块拉回播放位置
            self.setValue(round(ratio * SLIDER_STEPS))
            self.seek_triggered.emit(ratio)  # 点击即跳
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        ratio = self._ratio_at(event.position().x())
        if self.isSliderDown():
            self.setValue(round(ratio * SLIDER_STEPS))
        if self._duration > 0:
            QToolTip.showText(event.globalPosition().toPoint(), format_time(ratio * self._duration), self)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isSliderDown():
            ratio = self._ratio_at(event.position().x())
            self.setValue(round(ratio * SLIDER_STEPS))
            self.setSliderDown(False)
            if round(ratio * SLIDER_STEPS) != round(self._press_ratio * SLIDER_STEPS):  # 拖动过才再跳一次
                self.seek_triggered.emit(ratio)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class ControlBar(QWidget):
    play_pause_clicked = Signal()
    prev_clicked = Signal()
    next_clicked = Signal()
    stop_clicked = Signal()
    open_clicked = Signal()
    seek_requested = Signal(float)
    volume_changed = Signal(int)
    mute_toggled = Signal()
    speed_changed = Signal(float)
    beauty_toggled = Signal(bool)
    beauty_panel_clicked = Signal()
    interp_toggled = Signal(bool)
    demosaic_clicked = Signal()
    settings_clicked = Signal()
    playlist_toggled = Signal(bool)
    fullscreen_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("controlBar")
        self._duration = 0.0
        self._position = 0.0
        self._paused = True
        self._muted = False
        self._theme = "dark"

        self._slider = SeekSlider()
        self._slider.seek_triggered.connect(self._emit_seek_ratio)

        # 左侧：PotPlayer 经典播控序列
        self._play_button = self._flat_btn("播放 / 暂停 (空格)", self.play_pause_clicked)
        self._stop_btn = self._flat_btn("停止播放", self.stop_clicked)
        self._prev_btn = self._flat_btn("上一项", self.prev_clicked)
        self._next_btn = self._flat_btn("下一项", self.next_clicked)
        self._open_btn = self._flat_btn("打开文件 (Ctrl+O)", self.open_clicked)

        self._time_label = QLabel(self._time_text())
        self._time_label.setObjectName("timeLabel")

        # 右侧：音频、轨道、轻巧 AI 按钮、视图与设置
        self._mute_btn = self._flat_btn("静音切换 (M)", self.mute_toggled)
        self._volume = QSlider(Qt.Orientation.Horizontal)
        self._volume.setRange(0, 100)
        self._volume.setFixedWidth(VOLUME_SLIDER_WIDTH)
        self._volume.setToolTip("音量 (↑/↓)")
        self._volume.valueChanged.connect(self.volume_changed)

        self._speed = QComboBox()
        self._speed.setObjectName("speedCombo")
        self._speed.addItems([f"{s}x" for s in SPEEDS])
        self._speed.setCurrentIndex(DEFAULT_SPEED_INDEX)
        self._speed.setToolTip("播放倍速")
        self._speed.currentIndexChanged.connect(lambda i: self.speed_changed.emit(SPEEDS[i]))

        self._audio_btn = self._menu_btn("音轨选择")
        self._sub_btn = self._menu_btn("字幕选择与生成")

        self._beauty_btn = self._compact_btn("美颜", "开关轻美颜", checkable=True)
        self._beauty_btn.toggled.connect(self.beauty_toggled)
        self._beauty_panel_btn = self._flat_btn("美颜参数与预设", self.beauty_panel_clicked)

        self._interp_btn = self._compact_btn("插帧", "开关 AI 插帧", checkable=True)
        self._interp_btn.toggled.connect(self.interp_toggled)

        self._demosaic_btn = self._compact_btn("去码", "打开去马赛克后台任务窗口（独立导出到原视频目录）", checkable=False)
        self._demosaic_btn.clicked.connect(self.demosaic_clicked)

        self._playlist_btn = self._flat_btn("显示 / 隐藏播放列表", checkable=True)
        self._playlist_btn.setChecked(True)
        self._playlist_btn.toggled.connect(self.playlist_toggled)
        self._settings_btn = self._flat_btn("设置", self.settings_clicked)
        self._full_btn = self._flat_btn("全屏 (F)", self.fullscreen_clicked)

        row = QHBoxLayout()
        row.setContentsMargins(6, 1, 6, 4)
        row.setSpacing(2)
        for w in (
            self._play_button, self._stop_btn, self._prev_btn, self._next_btn, self._open_btn,
            self._time_label,
        ):
            row.addWidget(w)
        row.addStretch(1)
        for w in (
            self._mute_btn, self._volume, self._speed,
            self._audio_btn, self._sub_btn,
            self._beauty_btn, self._beauty_panel_btn,
            self._interp_btn, self._demosaic_btn,
            self._playlist_btn, self._settings_btn, self._full_btn,
        ):
            row.addWidget(w)

        root = QVBoxLayout(self)
        root.setContentsMargins(4, 2, 4, 2)
        root.setSpacing(1)
        root.addWidget(self._slider)
        root.addLayout(row)

        self.apply_theme("dark")

    def _flat_btn(self, tooltip: str, slot=None, checkable: bool = False) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("flatIconBtn")
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        if slot is not None:
            btn.clicked.connect(slot)
        return btn

    def _menu_btn(self, tooltip: str) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("flatIconBtn")
        btn.setToolTip(tooltip)
        btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        return btn

    def _compact_btn(self, text: str, tooltip: str, checkable: bool) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("compactTextBtn")
        btn.setText(text)
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        return btn

    def bind_menus(self, audio_menu: QMenu, sub_menu: QMenu) -> None:
        self._audio_btn.setMenu(audio_menu)
        self._sub_btn.setMenu(sub_menu)

    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        p = palette_for(theme)
        fg = p["text"]
        accent = p["accent"]
        self._play_button.setIcon(svg_icon("play" if self._paused else "pause", fg, 16))
        self._stop_btn.setIcon(svg_icon("stop", fg, 16))
        self._prev_btn.setIcon(svg_icon("prev", fg, 16))
        self._next_btn.setIcon(svg_icon("next", fg, 16))
        self._open_btn.setIcon(svg_icon("open", fg, 16))
        self._mute_btn.setIcon(svg_icon("mute" if self._muted else "volume", fg, 16))
        self._audio_btn.setIcon(svg_icon("audio", fg, 16))
        self._sub_btn.setIcon(svg_icon("subtitle", fg, 16))
        self._beauty_btn.setIcon(svg_icon("beauty", accent if self._beauty_btn.isChecked() else fg, 15))
        self._beauty_panel_btn.setIcon(svg_icon("sliders", fg, 15))
        self._interp_btn.setIcon(svg_icon("interp", accent if self._interp_btn.isChecked() else fg, 15))
        demosaic_color = accent if self._demosaic_btn.property("active") else fg
        self._demosaic_btn.setIcon(svg_icon("demosaic", demosaic_color, 15))
        self._playlist_btn.setIcon(svg_icon("playlist", fg, 16))
        self._settings_btn.setIcon(svg_icon("settings", fg, 16))
        self._full_btn.setIcon(svg_icon("fullscreen", fg, 16))

    def _time_text(self) -> str:
        return f"{format_time(self._position)} / {format_time(self._duration)}"

    def _emit_seek_ratio(self, ratio: float) -> None:
        if self._duration > 0:
            self.seek_requested.emit(ratio * self._duration)

    def set_duration(self, duration: float) -> None:
        self._duration = duration
        self._slider.set_duration(duration)
        self._time_label.setText(self._time_text())

    def set_position(self, position: float) -> None:
        self._position = position
        self._time_label.setText(self._time_text())
        if self._duration > 0 and not self._slider.isSliderDown():
            self._slider.setValue(int(position / self._duration * SLIDER_STEPS))

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        fg = palette_for(self._theme)["text"]
        self._play_button.setIcon(svg_icon("play" if paused else "pause", fg, 16))

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        fg = palette_for(self._theme)["text"]
        self._mute_btn.setIcon(svg_icon("mute" if muted else "volume", fg, 16))

    def set_volume(self, volume: int) -> None:
        self._volume.setValue(volume)

    def volume(self) -> int:
        return self._volume.value()

    def set_beauty_checked(self, checked: bool) -> None:
        self._beauty_btn.blockSignals(True)
        self._beauty_btn.setChecked(checked)
        self._beauty_btn.blockSignals(False)
        p = palette_for(self._theme)
        self._beauty_btn.setIcon(svg_icon("beauty", p["accent"] if checked else p["text"], 15))

    def set_interp_checked(self, checked: bool) -> None:
        self._interp_btn.blockSignals(True)
        self._interp_btn.setChecked(checked)
        self._interp_btn.blockSignals(False)
        p = palette_for(self._theme)
        self._interp_btn.setIcon(svg_icon("interp", p["accent"] if checked else p["text"], 15))

    def set_playlist_checked(self, checked: bool) -> None:
        self._playlist_btn.blockSignals(True)
        self._playlist_btn.setChecked(checked)
        self._playlist_btn.blockSignals(False)

    def set_demosaic_status(self, active_count: int, progress: float | None = None) -> None:
        active = active_count > 0
        self._demosaic_btn.setProperty("active", active)
        if not active:
            self._demosaic_btn.setText("去码")
        elif progress is not None:
            pct = round(progress * 100)
            self._demosaic_btn.setText(f"去码 {pct}%" if active_count == 1 else f"去码({active_count}) {pct}%")
        else:
            self._demosaic_btn.setText(f"去码({active_count})")
        p = palette_for(self._theme)
        self._demosaic_btn.setIcon(svg_icon("demosaic", p["accent"] if active else p["text"], 15))

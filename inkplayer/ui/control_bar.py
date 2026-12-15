"""播放控制栏（现代 mpv 风格：点击秒跳进度条、多键位播控、AI 快捷开关）。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QMenu, QPushButton, QSlider, QToolButton, QToolTip,
    QVBoxLayout, QWidget,
)

from inkplayer.ui.theme import palette_for, svg_icon

SLIDER_STEPS = 1000
SPEEDS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
DEFAULT_SPEED_INDEX = SPEEDS.index(1.0)
VOLUME_SLIDER_WIDTH = 84


def format_time(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:d}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


class SeekSlider(QSlider):
    """支持点击任意位置直接跳转并悬浮预览时间的进度条。"""

    seek_triggered = Signal(float)  # 0.0 - 1.0 比例

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(0, SLIDER_STEPS)
        self.setMouseTracking(True)
        self._duration = 0.0

    def set_duration(self, duration: float) -> None:
        self._duration = max(0.0, duration)

    def _ratio_at(self, x: float) -> float:
        w = max(1, self.width())
        return max(0.0, min(1.0, x / w))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            ratio = self._ratio_at(event.position().x())
            self.setValue(round(ratio * SLIDER_STEPS))
            self.seek_triggered.emit(ratio)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._duration > 0:
            ratio = self._ratio_at(event.position().x())
            QToolTip.showText(event.globalPosition().toPoint(), format_time(ratio * self._duration), self)
        super().mouseMoveEvent(event)


class ControlBar(QWidget):
    play_pause_clicked = Signal()
    prev_clicked = Signal()
    next_clicked = Signal()
    stop_clicked = Signal()
    rewind_clicked = Signal()
    forward_clicked = Signal()
    seek_requested = Signal(float)
    volume_changed = Signal(int)
    mute_toggled = Signal()
    speed_changed = Signal(float)
    beauty_toggled = Signal(bool)
    beauty_panel_clicked = Signal()
    interp_toggled = Signal(bool)
    demosaic_clicked = Signal()
    screenshot_clicked = Signal()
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

        # 上排：全宽进度条
        self._slider = SeekSlider()
        self._slider.seek_triggered.connect(self._emit_seek_ratio)
        self._slider.sliderReleased.connect(self._emit_seek)

        # 下排左侧：播控组
        self._prev_btn = self._icon_btn("上一项", self.prev_clicked)
        self._rewind_btn = self._icon_btn("快退 5 秒 (←)", self.rewind_clicked)
        self._play_button = QPushButton()
        self._play_button.setObjectName("playPrimaryBtn")
        self._play_button.setToolTip("播放 / 暂停 (空格)")
        self._play_button.clicked.connect(self.play_pause_clicked)
        self._forward_btn = self._icon_btn("快进 5 秒 (→)", self.forward_clicked)
        self._next_btn = self._icon_btn("下一项", self.next_clicked)
        self._stop_btn = self._icon_btn("停止播放", self.stop_clicked)

        self._time_label = QLabel(self._time_text())
        self._time_label.setObjectName("timeLabel")

        # 下排右侧：音频、轨道、AI 功能与视图
        self._mute_btn = self._icon_btn("静音切换", self.mute_toggled)
        self._volume = QSlider(Qt.Orientation.Horizontal)
        self._volume.setRange(0, 100)
        self._volume.setFixedWidth(VOLUME_SLIDER_WIDTH)
        self._volume.setToolTip("音量 (↑/↓)")
        self._volume.valueChanged.connect(self.volume_changed)

        self._speed = QComboBox()
        self._speed.addItems([f"{s}x" for s in SPEEDS])
        self._speed.setCurrentIndex(DEFAULT_SPEED_INDEX)
        self._speed.setToolTip("播放倍速")
        self._speed.currentIndexChanged.connect(lambda i: self.speed_changed.emit(SPEEDS[i]))

        self._audio_btn = self._menu_btn("音轨")
        self._sub_btn = self._menu_btn("字幕")

        self._beauty_btn = self._action_btn("美颜", "开关实时美颜", checkable=True)
        self._beauty_btn.toggled.connect(self.beauty_toggled)
        self._beauty_panel_btn = self._icon_btn("美颜参数与预设", self.beauty_panel_clicked)

        self._interp_btn = self._action_btn("插帧", "开关 AI / MVTools 实时插帧", checkable=True)
        self._interp_btn.toggled.connect(self.interp_toggled)

        self._demosaic_btn = self._action_btn("去马赛克", "后台运行 lada 去马赛克", checkable=False)
        self._demosaic_btn.clicked.connect(self.demosaic_clicked)

        self._shot_btn = self._icon_btn("截图 (S)", self.screenshot_clicked)
        self._playlist_btn = self._icon_btn("显示 / 隐藏播放列表", checkable=True)
        self._playlist_btn.setChecked(True)
        self._playlist_btn.toggled.connect(self.playlist_toggled)
        self._full_btn = self._icon_btn("全屏 (F)", self.fullscreen_clicked)

        row = QHBoxLayout()
        row.setContentsMargins(10, 2, 10, 6)
        row.setSpacing(6)
        for w in (
            self._prev_btn, self._rewind_btn, self._play_button, self._forward_btn, self._next_btn, self._stop_btn,
            self._time_label,
        ):
            row.addWidget(w)
        row.addStretch(1)
        for w in (
            self._mute_btn, self._volume, self._speed,
            self._audio_btn, self._sub_btn,
            self._beauty_btn, self._beauty_panel_btn,
            self._interp_btn, self._demosaic_btn,
            self._shot_btn, self._playlist_btn, self._full_btn,
        ):
            row.addWidget(w)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 4, 10, 4)
        root.setSpacing(2)
        root.addWidget(self._slider)
        root.addLayout(row)

        self.apply_theme("dark")

    def _icon_btn(self, tooltip: str, slot=None, checkable: bool = False) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("iconBtn")
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        if slot is not None:
            btn.clicked.connect(slot)
        return btn

    def _menu_btn(self, tooltip: str) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("iconBtn")
        btn.setToolTip(tooltip)
        btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        return btn

    def _action_btn(self, text: str, tooltip: str, checkable: bool) -> QToolButton:
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        return btn

    def bind_track_menus(self, audio_menu: QMenu, sub_menu: QMenu) -> None:
        self._audio_btn.setMenu(audio_menu)
        self._sub_btn.setMenu(sub_menu)

    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        p = palette_for(theme)
        fg, accent_fg = p["text"], p["accent_text"]
        self._prev_btn.setIcon(svg_icon("prev", fg))
        self._rewind_btn.setIcon(svg_icon("rewind", fg))
        self._play_button.setIcon(svg_icon("play" if self._paused else "pause", accent_fg, 18))
        self._forward_btn.setIcon(svg_icon("forward", fg))
        self._next_btn.setIcon(svg_icon("next", fg))
        self._stop_btn.setIcon(svg_icon("stop", fg))
        self._mute_btn.setIcon(svg_icon("mute" if self._muted else "volume", fg))
        self._audio_btn.setIcon(svg_icon("audio", fg))
        self._sub_btn.setIcon(svg_icon("subtitle", fg))
        self._beauty_btn.setIcon(svg_icon("beauty", fg))
        self._beauty_panel_btn.setIcon(svg_icon("sliders", fg))
        self._interp_btn.setIcon(svg_icon("interp", fg))
        self._demosaic_btn.setIcon(svg_icon("demosaic", fg))
        self._shot_btn.setIcon(svg_icon("screenshot", fg))
        self._playlist_btn.setIcon(svg_icon("playlist", fg))
        self._full_btn.setIcon(svg_icon("fullscreen", fg))

    def _time_text(self) -> str:
        return f"{format_time(self._position)} / {format_time(self._duration)}"

    def _emit_seek(self) -> None:
        if self._duration > 0:
            self.seek_requested.emit(self._slider.value() / SLIDER_STEPS * self._duration)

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
        p = palette_for(self._theme)
        self._play_button.setIcon(svg_icon("play" if paused else "pause", p["accent_text"], 18))

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        p = palette_for(self._theme)
        self._mute_btn.setIcon(svg_icon("mute" if muted else "volume", p["text"]))

    def set_volume(self, volume: int) -> None:
        self._volume.setValue(volume)

    def volume(self) -> int:
        return self._volume.value()

    def set_beauty_checked(self, checked: bool) -> None:
        self._beauty_btn.blockSignals(True)
        self._beauty_btn.setChecked(checked)
        self._beauty_btn.blockSignals(False)

    def set_interp_checked(self, checked: bool) -> None:
        self._interp_btn.blockSignals(True)
        self._interp_btn.setChecked(checked)
        self._interp_btn.blockSignals(False)

    def set_playlist_checked(self, checked: bool) -> None:
        self._playlist_btn.blockSignals(True)
        self._playlist_btn.setChecked(checked)
        self._playlist_btn.blockSignals(False)

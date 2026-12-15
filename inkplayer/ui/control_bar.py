"""播放控制栏：播放/暂停、进度、时间、音量、倍速。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider, QWidget

SLIDER_STEPS = 1000
SPEEDS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
DEFAULT_SPEED_INDEX = SPEEDS.index(1.0)
VOLUME_SLIDER_WIDTH = 100


def format_time(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:d}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


class ControlBar(QWidget):
    play_pause_clicked = Signal()
    seek_requested = Signal(float)
    volume_changed = Signal(int)
    speed_changed = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._duration = 0.0
        self._position = 0.0

        self._play_button = QPushButton("播放")
        self._play_button.clicked.connect(self.play_pause_clicked)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(0, SLIDER_STEPS)
        self._slider.sliderReleased.connect(self._emit_seek)

        self._time_label = QLabel(self._time_text())

        self._volume = QSlider(Qt.Orientation.Horizontal)
        self._volume.setRange(0, 100)
        self._volume.setFixedWidth(VOLUME_SLIDER_WIDTH)
        self._volume.valueChanged.connect(self.volume_changed)

        self._speed = QComboBox()
        self._speed.addItems([f"{s}x" for s in SPEEDS])
        self._speed.setCurrentIndex(DEFAULT_SPEED_INDEX)
        self._speed.currentIndexChanged.connect(lambda i: self.speed_changed.emit(SPEEDS[i]))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 6, 2)
        for widget in (self._play_button, self._slider, self._time_label, QLabel("音量"), self._volume, self._speed):
            layout.addWidget(widget)
        layout.setStretch(1, 1)

    def _time_text(self) -> str:
        return f"{format_time(self._position)} / {format_time(self._duration)}"

    def _emit_seek(self) -> None:
        if self._duration > 0:
            self.seek_requested.emit(self._slider.value() / SLIDER_STEPS * self._duration)

    def set_duration(self, duration: float) -> None:
        self._duration = duration
        self._time_label.setText(self._time_text())

    def set_position(self, position: float) -> None:
        self._position = position
        self._time_label.setText(self._time_text())
        if self._duration > 0 and not self._slider.isSliderDown():
            self._slider.setValue(int(position / self._duration * SLIDER_STEPS))

    def set_paused(self, paused: bool) -> None:
        self._play_button.setText("播放" if paused else "暂停")

    def set_volume(self, volume: int) -> None:
        self._volume.setValue(volume)

    def volume(self) -> int:
        return self._volume.value()

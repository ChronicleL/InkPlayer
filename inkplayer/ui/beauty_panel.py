"""美颜参数面板（非模态，拖动滑杆实时生效）。"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QFormLayout, QSlider, QWidget

from inkplayer.core.config import BeautyConfig

SLIDER_MAX = 100
FIELDS = (("smooth", "磨皮"), ("whiten", "美白"), ("sharpen", "锐化"))


class BeautyPanel(QDialog):
    params_changed = Signal(object)  # BeautyConfig

    def __init__(self, params: BeautyConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("美颜参数")
        self._params = params
        layout = QFormLayout(self)
        for name, label in FIELDS:
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, SLIDER_MAX)
            slider.setValue(round(getattr(params, name) * SLIDER_MAX))
            slider.valueChanged.connect(lambda value, n=name: self._on_change(n, value))
            layout.addRow(label, slider)

    def _on_change(self, name: str, value: int) -> None:
        self._params = replace(self._params, **{name: value / SLIDER_MAX})
        self.params_changed.emit(self._params)

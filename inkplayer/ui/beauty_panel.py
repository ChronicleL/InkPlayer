"""美颜参数面板（非模态）：一键网红风预设 + 肤质光影 / 五官塑形分组实时调参。"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget,
)

from inkplayer.core.config import BeautyConfig
from inkplayer.features.beauty.presets import PRESETS, SHAPE_FIELDS, SKIN_FIELDS, BeautyPreset

SLIDER_MAX = 100


class BeautyPanel(QDialog):
    params_changed = Signal(object)  # BeautyConfig

    def __init__(self, params: BeautyConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("美颜与五官塑形")
        self.setMinimumWidth(420)
        self._params = params
        self._sliders: dict[str, QSlider] = {}
        self._value_labels: dict[str, QLabel] = {}

        root = QVBoxLayout(self)
        root.setSpacing(10)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        for preset in PRESETS:
            btn = QPushButton(preset.label)
            btn.setObjectName("presetBtn")
            btn.setToolTip(preset.tooltip)
            btn.clicked.connect(lambda _=False, p=preset: self.apply_preset(p))
            preset_row.addWidget(btn)
        root.addLayout(preset_row)

        root.addWidget(self._section_label("肤质与光影（GPU 着色器 · 零开销实时）"))
        root.addLayout(self._build_group(SKIN_FIELDS))

        root.addWidget(self._section_label("五官塑形（人脸识别 · 实时微调）"))
        root.addLayout(self._build_group(SHAPE_FIELDS))

        hint = QLabel("提示：首次把瘦脸/大眼调到大于 0 时，将自动加载约 3.6 MB 人脸关键点模型。")
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

    def _section_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("sectionTitle")
        return lbl

    def _build_group(self, fields: tuple[tuple[str, str, str], ...]) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        for row, (name, label, tip) in enumerate(fields):
            name_lbl = QLabel(label)
            name_lbl.setToolTip(tip)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, SLIDER_MAX)
            slider.setToolTip(tip)
            val = round(getattr(self._params, name) * SLIDER_MAX)
            slider.setValue(val)
            val_lbl = QLabel(f"{val:3d}%")
            val_lbl.setObjectName("timeLabel")
            val_lbl.setMinimumWidth(42)
            slider.valueChanged.connect(lambda v, n=name: self._on_change(n, v))
            self._sliders[name] = slider
            self._value_labels[name] = val_lbl
            grid.addWidget(name_lbl, row, 0)
            grid.addWidget(slider, row, 1)
            grid.addWidget(val_lbl, row, 2)
        grid.setColumnStretch(1, 1)
        return grid

    def apply_preset(self, preset: BeautyPreset) -> None:
        self._params = preset.config
        for name, slider in self._sliders.items():
            val = round(getattr(self._params, name) * SLIDER_MAX)
            slider.blockSignals(True)
            slider.setValue(val)
            slider.blockSignals(False)
            self._value_labels[name].setText(f"{val:3d}%")
        self.params_changed.emit(self._params)

    def _on_change(self, name: str, value: int) -> None:
        self._value_labels[name].setText(f"{value:3d}%")
        self._params = replace(self._params, **{name: value / SLIDER_MAX})
        self.params_changed.emit(self._params)

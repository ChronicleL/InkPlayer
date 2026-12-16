"""轻美颜参数面板（非模态）：自然轻美颜预设 + 肤质光影 / 克制五官微调分组滑杆。"""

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
        self.setWindowTitle("轻美颜与自然微调")
        self.setMinimumWidth(460)
        self._params = params
        self._sliders: dict[str, QSlider] = {}
        self._value_labels: dict[str, QLabel] = {}

        root = QVBoxLayout(self)
        root.setSpacing(8)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(5)
        for preset in PRESETS:
            btn = QPushButton(preset.label)
            btn.setObjectName("presetBtn")
            btn.setToolTip(preset.tooltip)
            btn.clicked.connect(lambda _=False, p=preset: self.apply_preset(p))
            preset_row.addWidget(btn)
        root.addLayout(preset_row)

        root.addWidget(self._section_label("肤质、光影与对比度（GPU 着色器 · 推荐低中强度）"))
        root.addLayout(self._build_group(SKIN_FIELDS))

        root.addWidget(self._section_label("五官比例微调（人脸识别 · 建议 5%-18% 自然区间）"))
        root.addLayout(self._build_group(SHAPE_FIELDS))

        hint = QLabel("提示：各项参数已做防夸张限幅；首次开启五官微调时将自动加载人脸关键点模型。")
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
        grid.setVerticalSpacing(5)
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
            val_lbl.setMinimumWidth(40)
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

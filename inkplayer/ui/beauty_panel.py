"""轻美颜参数面板（非模态）：护背景预设 + 自定义存档槽 + 仅人物开关 + 肤质/轻妆容/五官分组滑杆。"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget,
)

from inkplayer.core.config import BeautyConfig
from inkplayer.features.beauty.presets import PRESETS, SHAPE_FIELDS, SKIN_FIELDS, BeautyPreset

SLIDER_MAX = 100


class BeautyPanel(QDialog):
    params_changed = Signal(object)  # BeautyConfig
    custom_saved = Signal(object)  # BeautyConfig

    def __init__(
        self,
        params: BeautyConfig,
        custom_params: BeautyConfig | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("轻美颜、轻妆容与自然微调")
        self.setMinimumWidth(560)
        self._params = params
        self._custom_params = custom_params if custom_params is not None else replace(params)
        self._sliders: dict[str, QSlider] = {}
        self._value_labels: dict[str, QLabel] = {}

        root = QVBoxLayout(self)
        root.setSpacing(8)

        # 第一行：5 套内置轻美颜预设
        builtin_row = QHBoxLayout()
        builtin_row.setSpacing(6)
        reset_preset: BeautyPreset | None = None
        for preset in PRESETS:
            if preset.key == "reset":
                reset_preset = preset
                continue
            btn = QPushButton(preset.label)
            btn.setObjectName("presetBtn")
            btn.setToolTip(preset.tooltip)
            btn.clicked.connect(lambda _=False, p=preset: self.apply_preset(p))
            builtin_row.addWidget(btn)
        root.addLayout(builtin_row)

        # 第二行：自定义组操作（加载自定义 / 存为自定义） + 复位
        custom_row = QHBoxLayout()
        custom_row.setSpacing(6)
        self._custom_btn = QPushButton("自定义")
        self._custom_btn.setObjectName("presetBtn")
        self._custom_btn.setToolTip("加载你保存的专属调试参数")
        self._custom_btn.clicked.connect(self.apply_custom)

        self._save_custom_btn = QPushButton("存为自定义")
        self._save_custom_btn.setObjectName("presetBtn")
        self._save_custom_btn.setToolTip("将当前全部参数（含护背景开关与轻妆容）保存到「自定义」组并持久记忆")
        self._save_custom_btn.clicked.connect(self.save_as_custom)

        custom_row.addWidget(self._custom_btn, 1)
        custom_row.addWidget(self._save_custom_btn, 1)
        if reset_preset is not None:
            reset_btn = QPushButton(reset_preset.label)
            reset_btn.setObjectName("presetBtn")
            reset_btn.setToolTip(reset_preset.tooltip)
            reset_btn.clicked.connect(lambda _=False, p=reset_preset: self.apply_preset(p))
            custom_row.addWidget(reset_btn)
        root.addLayout(custom_row)

        self._person_only_chk = QCheckBox("仅美颜人物 · 护背景（使用前景抠图只提亮人物皮肤，墙面与环境保持原画，默认开启）")
        self._person_only_chk.setChecked(bool(self._params.person_only))
        self._person_only_chk.setToolTip("开启后由实时人物分割屏蔽背景墙/衣物；关闭则切回纯 GPU 极速模式")
        self._person_only_chk.toggled.connect(self._on_person_only_toggled)
        root.addWidget(self._person_only_chk)

        root.addWidget(self._section_label("肤质、美白与立体光影（推荐低中强度）"))
        root.addLayout(self._build_group(SKIN_FIELDS))

        root.addWidget(self._section_label("轻妆容与五官比例（人脸定位 · 眼下腮红 / 唇釉 / 自然微调）"))
        root.addLayout(self._build_group(SHAPE_FIELDS))

        hint = QLabel("提示：想要参考视频“背景不变亮、冷白带眼下粉腮红+唇釉”效果，可直接点「纯欲 · 仅美颜人物」，调好后点「存为自定义」。")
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

    def _sync_sliders(self, cfg: BeautyConfig) -> None:
        self._params = cfg
        self._person_only_chk.blockSignals(True)
        self._person_only_chk.setChecked(bool(cfg.person_only))
        self._person_only_chk.blockSignals(False)
        for name, slider in self._sliders.items():
            val = round(getattr(cfg, name) * SLIDER_MAX)
            slider.blockSignals(True)
            slider.setValue(val)
            slider.blockSignals(False)
            self._value_labels[name].setText(f"{val:3d}%")

    def apply_preset(self, preset: BeautyPreset) -> None:
        self._sync_sliders(preset.config)
        self.params_changed.emit(self._params)

    def apply_custom(self) -> None:
        self._sync_sliders(self._custom_params)
        self.params_changed.emit(self._params)

    def save_as_custom(self) -> None:
        self._custom_params = replace(self._params)
        self.custom_saved.emit(self._custom_params)
        self._save_custom_btn.setText("已保存 ✓")
        QTimer.singleShot(1500, lambda: self._save_custom_btn.setText("存为自定义"))

    def _on_person_only_toggled(self, checked: bool) -> None:
        self._params = replace(self._params, person_only=checked)
        self.params_changed.emit(self._params)

    def _on_change(self, name: str, value: int) -> None:
        self._value_labels[name].setText(f"{value:3d}%")
        self._params = replace(self._params, **{name: value / SLIDER_MAX})
        self.params_changed.emit(self._params)

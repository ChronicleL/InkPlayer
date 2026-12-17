"""设置对话框：编辑 AppConfig 的副本，确定后由调用方保存。"""

from __future__ import annotations

import copy

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox,
    QTabWidget, QVBoxLayout, QWidget,
)

from inkplayer.core import model_manager
from inkplayer.core.config import AppConfig
from inkplayer.core.gpu import VALID_DEVICE_PREFERENCES
from inkplayer.features.interpolation.controller import BACKENDS, MAX_MULTIPLIER, MIN_MULTIPLIER
from inkplayer.ui.theme import THEMES

HWDEC_CHOICES = ("auto-safe", "no", "nvdec", "d3d11va")
TRANSLATE_BACKENDS = ("offline", "online")
THEME_LABELS = {"dark": "深色（默认护眼）", "light": "浅色"}
DEMOSAIC_SPEED_PROFILES: tuple[tuple[str, list[str]], ...] = (
    ("高画质推荐（HEVC NVENC HQ）", ["--encoding-preset", "hevc-nvidia-gpu-hq"]),
    ("均衡提速（HEVC NVENC Balanced）", ["--encoding-preset", "hevc-nvidia-gpu-balanced"]),
    ("极速导出（H.264 NVENC Fast）", ["--encoding-preset", "h264-nvidia-gpu-fast"]),
    (
        "轻量修复（DeepMosaics + H.264 Fast，画质略降但更快）",
        ["--mosaic-restoration-model", "deepmosaics", "--encoding-preset", "h264-nvidia-gpu-fast"],
    ),
)


def _combo(choices: tuple[str, ...] | list[str], current: str) -> QComboBox:
    box = QComboBox()
    box.addItems(list(choices))
    if current in choices:
        box.setCurrentText(current)
    return box


class SettingsDialog(QDialog):
    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置")
        self._config = copy.deepcopy(config)
        tabs = QTabWidget()
        tabs.addTab(self._general_tab(), "通用")
        tabs.addTab(self._subtitle_tab(), "字幕")
        tabs.addTab(self._interpolation_tab(), "插帧")
        tabs.addTab(self._demosaic_tab(), "去马赛克")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(buttons)

    def _general_tab(self) -> QWidget:
        page, form = QWidget(), QFormLayout()
        page.setLayout(form)
        self._theme = QComboBox()
        for key in THEMES:
            self._theme.addItem(THEME_LABELS[key], key)
        idx = self._theme.findData(self._config.theme)
        if idx >= 0:
            self._theme.setCurrentIndex(idx)
        self._hf_endpoint = QLineEdit(self._config.hf_endpoint)
        self._hf_endpoint.setPlaceholderText("留空使用官方，如 https://hf-mirror.com")
        self._hwdec = _combo(HWDEC_CHOICES, self._config.player.hwdec)
        self._screenshot_dir = QLineEdit(self._config.player.screenshot_dir)
        self._screenshot_dir.setPlaceholderText("留空使用 图片/Inkplayer")
        form.addRow("界面主题", self._theme)
        form.addRow("模型下载地址", self._hf_endpoint)
        form.addRow("硬件解码", self._hwdec)
        form.addRow("截图目录", self._screenshot_dir)
        return page

    def _subtitle_tab(self) -> QWidget:
        page, form = QWidget(), QFormLayout()
        page.setLayout(form)
        asr, tr = self._config.asr, self._config.translate
        self._asr_model = _combo(model_manager.whisper_model_keys(), asr.model)
        self._asr_device = _combo(VALID_DEVICE_PREFERENCES, asr.device)
        self._asr_language = QLineEdit(asr.language)
        self._asr_language.setPlaceholderText("留空自动检测，如 ja / en")
        self._tr_backend = _combo(TRANSLATE_BACKENDS, tr.backend)
        self._tr_target = QLineEdit(tr.target_language)
        self._api_base = QLineEdit(tr.api_base_url)
        self._api_key = QLineEdit(tr.api_key)
        self._api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._api_model = QLineEdit(tr.api_model)
        for label, widget in (
            ("识别模型", self._asr_model), ("识别设备", self._asr_device), ("音频语言", self._asr_language),
            ("翻译方式", self._tr_backend), ("目标语言", self._tr_target), ("在线 API 地址", self._api_base),
            ("在线 API Key", self._api_key), ("在线模型名", self._api_model),
        ):
            form.addRow(label, widget)
        return page

    def _interpolation_tab(self) -> QWidget:
        page, form = QWidget(), QFormLayout()
        page.setLayout(form)
        cfg = self._config.interpolation
        self._interp_backend = _combo(("auto",) + BACKENDS, cfg.backend)
        self._interp_multiplier = QSpinBox()
        self._interp_multiplier.setRange(MIN_MULTIPLIER, MAX_MULTIPLIER)
        self._interp_multiplier.setValue(cfg.multiplier)
        form.addRow("后端", self._interp_backend)
        form.addRow("帧率倍数", self._interp_multiplier)
        return page

    def _demosaic_tab(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        form = QFormLayout()

        self._demosaic_mode = QComboBox()
        self._demosaic_mode.addItem("智能分段（先扫描有码段再处理，推荐）", "smart")
        self._demosaic_mode.addItem("全片扫描去码（逐帧完整处理）", "full")
        mode_idx = self._demosaic_mode.findData(self._config.demosaic.mode)
        if mode_idx >= 0:
            self._demosaic_mode.setCurrentIndex(mode_idx)
        form.addRow("处理模式", self._demosaic_mode)

        self._scan_interval = QDoubleSpinBox()
        self._scan_interval.setRange(0.5, 5.0)
        self._scan_interval.setSingleStep(0.5)
        self._scan_interval.setSuffix(" 秒")
        self._scan_interval.setValue(float(self._config.demosaic.scan_interval_s))
        form.addRow("扫描步长", self._scan_interval)

        self._demosaic_profile = QComboBox()
        for label, _ in DEMOSAIC_SPEED_PROFILES:
            self._demosaic_profile.addItem(label)
        apply_profile_btn = QPushButton("应用预设")
        apply_profile_btn.clicked.connect(self._apply_demosaic_profile)
        profile_row = QHBoxLayout()
        profile_row.addWidget(self._demosaic_profile, 1)
        profile_row.addWidget(apply_profile_btn)
        form.addRow("速度预设", profile_row)

        self._fast_start_chk = QCheckBox("启用 --mp4-fast-start（支持边导边播）")
        self._fast_start_chk.setChecked("--mp4-fast-start" in self._config.demosaic.command)
        self._fast_start_chk.toggled.connect(self._toggle_fast_start_arg)
        form.addRow("", self._fast_start_chk)

        self._demosaic_command = QPlainTextEdit("\n".join(self._config.demosaic.command))
        self._demosaic_command.setPlaceholderText("每行一个参数，{input} / {output} 为占位符")
        form.addRow("处理命令", self._demosaic_command)
        root.addLayout(form)

        tip = QLabel("注：lada 主要耗时在神经网络推理，切换为 H.264 Fast 可减少编码开销。")
        tip.setObjectName("hintLabel")
        tip.setWordWrap(True)
        root.addWidget(tip)

        btn_row = QHBoxLayout()
        browse_btn = QPushButton("选择 lada-cli.exe...")
        browse_btn.clicked.connect(self._browse_lada_exe)
        btn_row.addStretch(1)
        btn_row.addWidget(browse_btn)
        root.addLayout(btn_row)
        return page

    def _apply_demosaic_profile(self) -> None:
        idx = self._demosaic_profile.currentIndex()
        if not (0 <= idx < len(DEMOSAIC_SPEED_PROFILES)):
            return
        extra = DEMOSAIC_SPEED_PROFILES[idx][1]
        lines = [line.strip() for line in self._demosaic_command.toPlainText().splitlines() if line.strip()]
        exe = lines[0] if lines else "lada-cli"
        new_lines = [exe, "--input", "{input}", "--output", "{output}", *extra]
        if self._fast_start_chk.isChecked():
            new_lines.append("--mp4-fast-start")
        self._demosaic_command.setPlainText("\n".join(new_lines))

    def _toggle_fast_start_arg(self, checked: bool) -> None:
        lines = [line.strip() for line in self._demosaic_command.toPlainText().splitlines() if line.strip()]
        lines = [l for l in lines if l != "--mp4-fast-start"]
        if checked:
            lines.append("--mp4-fast-start")
        self._demosaic_command.setPlainText("\n".join(lines))

    def _browse_lada_exe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择 lada-cli 可执行文件", "", "可执行文件 (*.exe);;所有文件 (*)")
        if not path:
            return
        lines = [line.strip() for line in self._demosaic_command.toPlainText().splitlines() if line.strip()]
        if lines:
            lines[0] = path
        else:
            lines = [path, "--input", "{input}", "--output", "{output}"]
        self._demosaic_command.setPlainText("\n".join(lines))

    def result_config(self, target: AppConfig | None = None) -> AppConfig:
        """把对话框里的设置写到 target（默认是打开对话框时的副本）并返回。

        主窗口应传入当前的配置对象：对话框打开期间播放列表连播、美颜面板等仍会修改配置，
        整份换成打开时的副本会把这些改动覆盖掉。
        """
        cfg = target if target is not None else self._config
        cfg.theme = self._theme.currentData() or "dark"
        cfg.hf_endpoint = self._hf_endpoint.text().strip()
        cfg.player.hwdec = self._hwdec.currentText()
        cfg.player.screenshot_dir = self._screenshot_dir.text().strip()
        cfg.asr.model = self._asr_model.currentText()
        cfg.asr.device = self._asr_device.currentText()
        cfg.asr.language = self._asr_language.text().strip()
        cfg.translate.backend = self._tr_backend.currentText()
        cfg.translate.target_language = self._tr_target.text().strip()
        cfg.translate.api_base_url = self._api_base.text().strip()
        cfg.translate.api_key = self._api_key.text().strip()
        cfg.translate.api_model = self._api_model.text().strip()
        cfg.interpolation.backend = self._interp_backend.currentText()
        cfg.interpolation.multiplier = self._interp_multiplier.value()
        lines = self._demosaic_command.toPlainText().splitlines()
        cfg.demosaic.command = [line.strip() for line in lines if line.strip()]
        cfg.demosaic.mode = self._demosaic_mode.currentData() or "smart"
        cfg.demosaic.scan_interval_s = float(self._scan_interval.value())
        return cfg

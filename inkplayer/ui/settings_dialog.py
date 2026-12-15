"""设置对话框：编辑 AppConfig 的副本，确定后由调用方保存。"""

from __future__ import annotations

import copy

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit, QPlainTextEdit,
    QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from inkplayer.core import model_manager
from inkplayer.core.config import AppConfig
from inkplayer.core.gpu import VALID_DEVICE_PREFERENCES
from inkplayer.features.interpolation.controller import BACKENDS, MAX_MULTIPLIER, MIN_MULTIPLIER

HWDEC_CHOICES = ("auto-safe", "no", "nvdec", "d3d11va")
TRANSLATE_BACKENDS = ("offline", "online")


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
        self._hf_endpoint = QLineEdit(self._config.hf_endpoint)
        self._hf_endpoint.setPlaceholderText("留空使用官方，如 https://hf-mirror.com")
        self._hwdec = _combo(HWDEC_CHOICES, self._config.player.hwdec)
        self._screenshot_dir = QLineEdit(self._config.player.screenshot_dir)
        self._screenshot_dir.setPlaceholderText("留空使用 图片/Inkplayer")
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
        page, form = QWidget(), QFormLayout()
        page.setLayout(form)
        self._demosaic_command = QPlainTextEdit("\n".join(self._config.demosaic.command))
        self._demosaic_command.setPlaceholderText("每行一个参数，{input} / {output} 为占位符")
        form.addRow("处理命令", self._demosaic_command)
        return page

    def result_config(self) -> AppConfig:
        cfg = self._config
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
        return cfg

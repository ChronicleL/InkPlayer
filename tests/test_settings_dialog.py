"""设置对话框把编辑结果写回配置。"""

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication  # noqa: E402

from inkplayer.core.config import AppConfig  # noqa: E402
from inkplayer.ui.settings_dialog import SettingsDialog  # noqa: E402


def test_applying_settings_keeps_changes_made_while_dialog_was_open(monkeypatch):
    # 回归：主窗口用打开对话框时的整份副本替换配置，期间连播写入的「上次播放」等改动被覆盖
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QApplication.instance() or QApplication([])
    live = AppConfig()
    live.last_played = "D:/videos/a.mp4"
    dialog = SettingsDialog(live)
    dialog._screenshot_dir.setText("D:/shots")

    live.last_played = "D:/videos/b.mp4"  # 对话框打开期间自动连播到下一集
    live.playlist = ["D:/videos/a.mp4", "D:/videos/b.mp4"]
    result = dialog.result_config(live)

    assert result is live
    assert live.player.screenshot_dir == "D:/shots"  # 对话框里的修改生效
    assert live.last_played == "D:/videos/b.mp4"
    assert live.playlist == ["D:/videos/a.mp4", "D:/videos/b.mp4"]
    dialog.close()

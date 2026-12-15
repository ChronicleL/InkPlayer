"""程序入口。"""

from __future__ import annotations

import locale
import logging
import sys
from pathlib import Path

from inkplayer.core.config import ConfigError, app_data_dir, load_config

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def configure_logging() -> None:
    log_dir = app_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(LOG_FORMAT)
    pkg_logger = logging.getLogger("inkplayer")
    pkg_logger.setLevel(logging.INFO)
    # VapourSynth 会在 root logger 挂载缺少 parent 属性的日志桥接器，隔离命名空间避免冒泡触发崩溃
    pkg_logger.propagate = False
    if not pkg_logger.handlers:
        for handler in (logging.StreamHandler(), logging.FileHandler(log_dir / "inkplayer.log", encoding="utf-8")):
            handler.setFormatter(formatter)
            pkg_logger.addHandler(handler)


def main() -> int:
    configure_logging()
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication(sys.argv)
    locale.setlocale(locale.LC_NUMERIC, "C")  # libmpv 要求，QApplication 创建后会被改掉
    try:
        config = load_config()
    except ConfigError as exc:
        QMessageBox.critical(None, "Inkplayer", str(exc))
        return 1

    from inkplayer.ui.main_window import MainWindow

    try:
        window = MainWindow(config)
    except OSError as exc:  # python-mpv 找不到 libmpv-2.dll 时抛 OSError
        logging.getLogger(__name__).exception("初始化播放内核失败")
        QMessageBox.critical(None, "Inkplayer", f"无法加载 libmpv，请参考 third_party/mpv/README.md 放置 libmpv-2.dll。\n\n{exc}")
        return 1
    window.show()
    window.open_paths([Path(arg) for arg in sys.argv[1:]])
    return app.exec()

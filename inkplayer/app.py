"""程序入口。"""

from __future__ import annotations

import locale
import logging
import sys
from collections.abc import Callable
from pathlib import Path

from inkplayer.core.config import ConfigError, app_data_dir, load_config

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
logger = logging.getLogger(__name__)


def log_file_path() -> Path:
    return app_data_dir() / "logs" / "inkplayer.log"


def configure_logging() -> None:
    log_file = log_file_path()
    log_file.parent.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(LOG_FORMAT)
    pkg_logger = logging.getLogger("inkplayer")
    pkg_logger.setLevel(logging.INFO)
    # VapourSynth 会在 root logger 挂载缺少 parent 属性的日志桥接器，隔离命名空间避免冒泡触发崩溃
    pkg_logger.propagate = False
    if not pkg_logger.handlers:
        for handler in (logging.StreamHandler(), logging.FileHandler(log_file, encoding="utf-8")):
            handler.setFormatter(formatter)
            pkg_logger.addHandler(handler)


def install_exception_hook(show_error: Callable[[str], None]) -> None:
    """界面回调里没被捕获的异常，PySide6 只会打印到 stderr；用 InkPlayer.bat（pythonw）启动时没有 stderr，
    异常会悄无声息地消失。统一写进日志并弹窗提示。"""

    def hook(exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        logger.critical("未处理的异常", exc_info=(exc_type, exc, tb))
        try:
            show_error(f"{exc_type.__name__}: {exc}\n\n详细信息已写入日志：{log_file_path()}")
        except Exception:
            logger.exception("显示错误对话框失败")

    sys.excepthook = hook


def main() -> int:
    configure_logging()
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication(sys.argv)
    locale.setlocale(locale.LC_NUMERIC, "C")  # libmpv 要求，QApplication 创建后会被改掉
    install_exception_hook(lambda text: QMessageBox.critical(None, "InkPlayer 出错", text))
    try:
        config = load_config()
    except ConfigError as exc:
        QMessageBox.critical(None, "Inkplayer", str(exc))
        return 1

    from inkplayer.ui.main_window import MainWindow

    try:
        window = MainWindow(config)
    except OSError as exc:  # python-mpv 找不到 libmpv-2.dll 时抛 OSError
        logger.exception("初始化播放内核失败")
        QMessageBox.critical(None, "Inkplayer", f"无法加载 libmpv，请参考 third_party/mpv/README.md 放置 libmpv-2.dll。\n\n{exc}")
        return 1
    window.show()
    window.open_paths([Path(arg) for arg in sys.argv[1:]])
    return app.exec()

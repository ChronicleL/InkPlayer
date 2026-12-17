"""把 libmpv 嵌入 Qt 窗口，并把 mpv 的属性变化/事件转成 Qt 信号。

mpv 的回调运行在 mpv 事件线程，这里只发射信号，由 Qt 排队投递到 UI 线程。
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QWidget

from inkplayer.core.config import app_data_dir

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MPV_DIR = PROJECT_ROOT / "third_party" / "mpv"
MPV_DIR_ENV = "INKPLAYER_MPV_DIR"
MIN_WIDTH, MIN_HEIGHT = 320, 180
# libmpv 的 MPV_END_FILE_REASON_ERROR（python-mpv 1.0.8 中为 MpvEventEndFile.ERROR）
END_FILE_REASON_ERROR = 4


def _read_user_env(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    try:
        import sys
        if sys.platform == "win32":
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                val, _ = winreg.QueryValueEx(key, name)
                if isinstance(val, str) and val.strip():
                    os.environ[name] = os.path.expandvars(val.strip())
                    return os.environ[name]
    except OSError:
        pass
    return ""


def _prepend_libmpv_dir() -> None:
    """python-mpv 在 PATH 中查找 libmpv-2.dll，同时确保嵌入式 VapourSynth 与 vs-mlrt DLL 可被找到。"""
    dirs: list[Path] = [Path(os.environ.get(MPV_DIR_ENV) or DEFAULT_MPV_DIR)]
    vsmlrt_dir = _read_user_env("INKPLAYER_VSMLRT_DIR")
    if vsmlrt_dir:
        base = Path(vsmlrt_dir)
        dirs.extend([base, base / "vsmlrt-cuda", base / "vsort"])
    try:
        import importlib.util
        spec = importlib.util.find_spec("vapoursynth")
        if spec and spec.origin:
            dirs.append(Path(spec.origin).parent)
    except Exception:
        pass

    current_path = os.environ.get("PATH", "")
    prepend = [str(d) for d in dirs if d.is_dir() and str(d) not in current_path]
    if prepend:
        os.environ["PATH"] = os.pathsep.join(prepend) + (os.pathsep + current_path if current_path else "")


class MpvWidget(QWidget):
    time_pos_changed = Signal(float)
    duration_changed = Signal(float)
    pause_changed = Signal(bool)
    file_loaded = Signal()
    end_reached = Signal()
    load_failed = Signal(str)  # 文件打不开或无法解码；参数是给用户看的原因

    def __init__(self, parent: QWidget | None = None, **mpv_options: Any) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)

        _prepend_libmpv_dir()
        import mpv  # 延迟导入：找不到 libmpv 时错误信息更明确

        watch_later = app_data_dir() / "watch_later"
        watch_later.mkdir(parents=True, exist_ok=True)
        self._mpv = mpv.MPV(
            wid=str(int(self.winId())),
            input_default_bindings=False,
            input_vo_keyboard=False,
            keep_open="yes",
            pause=True,
            watch_later_dir=str(watch_later),
            watch_later_options="start,aid,sid",
            log_handler=self._on_mpv_log,
            loglevel="warn",
            **mpv_options,
        )
        self._observe()
        self.current_path: Path | None = None

    def _observe(self) -> None:
        def forward(signal: Signal, cast: type):
            return lambda _name, value: value is not None and signal.emit(cast(value))

        self._mpv.observe_property("time-pos", forward(self.time_pos_changed, float))
        self._mpv.observe_property("duration", forward(self.duration_changed, float))
        self._mpv.observe_property("pause", forward(self.pause_changed, bool))
        self._mpv.observe_property("eof-reached", lambda _n, v: v and self.end_reached.emit())
        self._mpv.event_callback("file-loaded")(self._on_file_loaded)
        self._mpv.event_callback("end-file")(self._on_end_file)

    def _on_end_file(self, event: Any) -> None:
        # event.data 指向 mpv 的内存，只在回调期间有效，必须当场读出
        data = event.data
        if data is not None and data.reason == END_FILE_REASON_ERROR:
            self.load_failed.emit(f"mpv 错误码 {data.error}")

    def _on_file_loaded(self, _event: Any) -> None:
        self.pause_changed.emit(bool(self._mpv.pause))
        self.file_loaded.emit()

    @staticmethod
    def _on_mpv_log(level: str, component: str, message: str) -> None:
        logger.warning("mpv level=%s component=%s msg=%s", level, component, message.strip())

    # ---- 播放控制 ----
    def play(self, path: Path, start: float | None = None) -> None:
        self.save_position()
        options = {"start": f"{start:.3f}"} if start is not None else {}
        self._mpv.loadfile(str(path), **options)
        self._mpv.pause = False
        self.current_path = path
        self.pause_changed.emit(False)

    def save_position(self) -> None:
        """写入 mpv 的 watch-later 记录，下次打开同一文件自动续播。"""
        if self.current_path is not None:
            self._mpv.command("write-watch-later-config")

    def toggle_pause(self) -> None:
        if self.current_path is None:
            return
        self._mpv.pause = not self._mpv.pause

    def stop(self) -> None:
        self.save_position()
        self._mpv.command("stop")
        self._mpv.pause = True
        self.current_path = None
        self.pause_changed.emit(True)

    def toggle_mute(self) -> bool:
        muted = not bool(self.get_property("mute"))
        self.set_property("mute", muted)
        return muted

    def seek(self, seconds: float, relative: bool = False) -> None:
        self._mpv.seek(seconds, reference="relative" if relative else "absolute")

    def set_volume(self, volume: int) -> None:
        self._mpv.volume = volume

    def set_speed(self, speed: float) -> None:
        self._mpv.speed = speed

    def add_subtitle(self, path: Path) -> None:
        self._mpv.command("sub-add", str(path), "select")

    def tracks(self, kind: str) -> list[dict]:
        """kind: video | audio | sub"""
        return [t for t in (self.get_property("track-list") or []) if t.get("type") == kind]

    def select_track(self, kind: str, track_id: int | str) -> None:
        prop = {"video": "vid", "audio": "aid", "sub": "sid"}[kind]
        self.set_property(prop, track_id)

    def screenshot(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.set_property("screenshot-directory", str(directory))
        self._mpv.command("screenshot")

    # ---- 给功能模块用的底层访问 ----
    def command(self, *args: Any) -> Any:
        return self._mpv.command(*args)

    def get_property(self, name: str) -> Any:
        return getattr(self._mpv, name.replace("-", "_"))

    def set_property(self, name: str, value: Any) -> None:
        self._mpv._set_property(name, value)

    def shutdown(self) -> None:
        self.save_position()
        self._mpv.terminate()

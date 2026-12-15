"""主窗口：组装播放器、现代控制栏、播放列表、菜单、主题与后台任务状态。"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QStandardPaths, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QDragEnterEvent, QDropEvent, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog, QLabel, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from inkplayer.core import model_manager
from inkplayer.core.config import AppConfig, BeautyConfig, InterpolationConfig, save_config
from inkplayer.core.gpu import detect_nvidia_gpu
from inkplayer.core.tasks import TaskHandle, TaskManager
from inkplayer.features.beauty.controller import BeautyController, warp_params_path
from inkplayer.features.beauty.presets import has_face_shaping
from inkplayer.features.demosaic.lada_runner import run_demosaic
from inkplayer.features.subtitles.service import generate_subtitles
from inkplayer.features.video_pipeline import VideoPipelineController
from inkplayer.player.mpv_widget import MpvWidget
from inkplayer.ui.beauty_panel import BeautyPanel
from inkplayer.ui.control_bar import ControlBar
from inkplayer.ui.playlist import PlaylistDock
from inkplayer.ui.settings_dialog import SettingsDialog
from inkplayer.ui.theme import build_stylesheet

logger = logging.getLogger(__name__)

MEDIA_FILTER = (
    "媒体文件 (*.mp4 *.mkv *.avi *.mov *.flv *.webm *.wmv *.ts *.m2ts *.rmvb "
    "*.mp3 *.flac *.aac *.m4a *.opus *.ogg *.wav *.ape);;所有文件 (*)"
)
SUBTITLE_FILTER = "字幕 (*.srt *.ass *.ssa *.vtt);;所有文件 (*)"
SEEK_STEP_S = 5
VOLUME_STEP = 5
STATS_INTERVAL_MS = 1000
STATUS_MESSAGE_MS = 5000
TRACK_REBUILD_DELAY_MS = 150
DEFAULT_SIZE = (1280, 760)


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.setWindowTitle("Inkplayer")
        self.resize(*DEFAULT_SIZE)
        self.setAcceptDrops(True)
        self._config = config
        self._position = 0.0
        self._tasks = TaskManager(self)
        self._current_task: TaskHandle | None = None
        self._playlist_source_map: dict[Path, Path] = {}
        self._gpu = detect_nvidia_gpu()
        logger.info("显卡探测 gpu=%s", self._gpu)

        self._player = MpvWidget(self, hwdec=config.player.hwdec)
        self._controls = ControlBar(self)
        self._playlist = PlaylistDock(self)
        self._beauty = BeautyController(self._player)
        self._pipeline = VideoPipelineController(self._player)
        self._beauty_panel: BeautyPanel | None = None
        self._stats_timer = QTimer(self, interval=STATS_INTERVAL_MS, timeout=self._update_interp_stats)

        self._build_layout()
        self._build_status_bar()
        self._build_menus()
        self._connect_signals()
        self._controls.bind_track_menus(self._audio_menu, self._sub_track_menu)
        self._controls.set_volume(config.player.volume)
        self._apply_theme(config.theme)

    # ---------- 构建与主题 ----------
    def _apply_theme(self, theme: str) -> None:
        self.setStyleSheet(build_stylesheet(theme))
        self._controls.apply_theme(theme)
        if self._beauty_panel is not None:
            self._beauty_panel.setStyleSheet(build_stylesheet(theme))

    def _toggle_theme(self) -> None:
        self._config.theme = "light" if self._config.theme == "dark" else "dark"
        self._apply_theme(self._config.theme)

    def _build_layout(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._player, 1)
        layout.addWidget(self._controls)
        self.setCentralWidget(central)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._playlist)

    def _build_status_bar(self) -> None:
        self._task_label = QLabel()
        self._task_progress = QProgressBar(maximumWidth=200, visible=False)
        self._task_cancel = QPushButton("取消", visible=False, clicked=self._cancel_current_task)
        self._interp_label = QLabel()
        bar = self.statusBar()
        for widget in (self._interp_label, self._task_label, self._task_progress, self._task_cancel):
            bar.addPermanentWidget(widget)

    def _action(self, menu: QMenu, text: str, slot: Callable, shortcut: str | None = None,
                checkable: bool = False) -> QAction:
        action = QAction(text, self, checkable=checkable)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(slot)
        menu.addAction(action)
        self.addAction(action)  # 菜单栏隐藏（全屏）时快捷键仍然有效
        return action

    def _build_menus(self) -> None:
        bar = self.menuBar()
        file_menu = bar.addMenu("文件")
        self._action(file_menu, "打开文件...", self._open_files_dialog, "Ctrl+O")
        self._action(file_menu, "设置...", self._open_settings)
        self._action(file_menu, "退出", self.close)

        play_menu = bar.addMenu("播放")
        self._action(play_menu, "播放/暂停", self._player.toggle_pause, "Space")
        self._action(play_menu, "停止", self._stop_playback)
        self._action(play_menu, "上一项", self._play_prev)
        self._action(play_menu, "下一项", self._play_next)
        self._action(play_menu, "快退", lambda: self._player.seek(-SEEK_STEP_S, relative=True), "Left")
        self._action(play_menu, "快进", lambda: self._player.seek(SEEK_STEP_S, relative=True), "Right")
        self._action(play_menu, "音量+", lambda: self._step_volume(VOLUME_STEP), "Up")
        self._action(play_menu, "音量-", lambda: self._step_volume(-VOLUME_STEP), "Down")
        self._action(play_menu, "静音", self._toggle_mute, "M")
        self._action(play_menu, "全屏", self._toggle_fullscreen, "F")
        self._action(play_menu, "退出全屏", self._exit_fullscreen, "Esc")
        self._action(play_menu, "截图", self._screenshot, "S")
        self._audio_menu = play_menu.addMenu("音轨")

        sub_menu = bar.addMenu("字幕")
        self._action(sub_menu, "加载字幕文件...", self._load_subtitle_dialog)
        self._action(sub_menu, "生成字幕", lambda: self._generate_subtitles(translate=False))
        self._action(sub_menu, "生成双语字幕（识别 + 翻译）", lambda: self._generate_subtitles(translate=True))
        self._sub_track_menu = sub_menu.addMenu("字幕轨")

        video_menu = bar.addMenu("画面")
        self._beauty_action = self._action(video_menu, "美颜", self._toggle_beauty, checkable=True)
        self._action(video_menu, "美颜参数与网红风预设...", self._open_beauty_panel)
        self._interp_action = self._action(video_menu, "插帧", self._toggle_interpolation, checkable=True)
        self._action(video_menu, "去马赛克（后台处理当前视频）", self._start_demosaic)
        video_menu.addSeparator()
        self._action(video_menu, "切换深色 / 浅色主题", self._toggle_theme)

    def _connect_signals(self) -> None:
        self._player.time_pos_changed.connect(self._on_time_pos)
        self._player.duration_changed.connect(self._controls.set_duration)
        self._player.pause_changed.connect(self._controls.set_paused)
        self._player.file_loaded.connect(self._rebuild_track_menus)
        self._player.end_reached.connect(self._play_next)

        self._controls.play_pause_clicked.connect(self._player.toggle_pause)
        self._controls.prev_clicked.connect(self._play_prev)
        self._controls.next_clicked.connect(self._play_next)
        self._controls.stop_clicked.connect(self._stop_playback)
        self._controls.rewind_clicked.connect(lambda: self._player.seek(-SEEK_STEP_S, relative=True))
        self._controls.forward_clicked.connect(lambda: self._player.seek(SEEK_STEP_S, relative=True))
        self._controls.seek_requested.connect(self._player.seek)
        self._controls.volume_changed.connect(self._player.set_volume)
        self._controls.mute_toggled.connect(self._toggle_mute)
        self._controls.speed_changed.connect(self._player.set_speed)
        self._controls.beauty_toggled.connect(self._toggle_beauty)
        self._controls.beauty_panel_clicked.connect(self._open_beauty_panel)
        self._controls.interp_toggled.connect(self._toggle_interpolation)
        self._controls.demosaic_clicked.connect(self._start_demosaic)
        self._controls.screenshot_clicked.connect(self._screenshot)
        self._controls.playlist_toggled.connect(self._playlist.setVisible)
        self._controls.fullscreen_clicked.connect(self._toggle_fullscreen)
        self._playlist.visibilityChanged.connect(self._controls.set_playlist_checked)
        self._playlist.play_requested.connect(self.play)

    # ---------- 播放 ----------
    def open_paths(self, paths: list[Path]) -> None:
        files = [p for p in paths if p.is_file()]
        if not files:
            return
        self._playlist.add_paths(files)
        self.play(files[0])

    def play(self, path: Path, start: float | None = None) -> None:
        self._player.play(path, start)
        self._playlist.mark_current(self._playlist_source_map.get(path, path))
        self.setWindowTitle(f"{path.name} - Inkplayer")

    def _stop_playback(self) -> None:
        self._player.stop()
        self._controls.set_position(0.0)
        self._controls.set_duration(0.0)
        self._controls.set_paused(True)
        self.setWindowTitle("Inkplayer")

    def _toggle_mute(self) -> None:
        muted = self._player.toggle_mute()
        self._controls.set_muted(muted)

    def _on_time_pos(self, position: float) -> None:
        self._position = position
        self._controls.set_position(position)

    def _current_playlist_anchor(self) -> Path | None:
        current = self._player.current_path
        return self._playlist_source_map.get(current, current) if current else None

    def _play_next(self) -> None:
        anchor = self._current_playlist_anchor()
        nxt = self._playlist.next_after(anchor) if anchor else None
        if nxt is not None:
            self.play(nxt)

    def _play_prev(self) -> None:
        anchor = self._current_playlist_anchor()
        prev = self._playlist.prev_before(anchor) if anchor else None
        if prev is not None:
            self.play(prev)

    def _step_volume(self, delta: int) -> None:
        self._controls.set_volume(max(0, min(100, self._controls.volume() + delta)))

    def _rebuild_track_menus(self) -> None:
        for menu, kind in ((self._audio_menu, "audio"), (self._sub_track_menu, "sub")):
            menu.clear()
            group = QActionGroup(menu)
            entries: list[tuple[Any, str, bool]] = [("no", "关闭", False)] if kind == "sub" else []
            for track in self._player.tracks(kind):
                label = " ".join(str(track[k]) for k in ("id", "lang", "title") if track.get(k))
                entries.append((track["id"], label, bool(track.get("selected"))))
            for track_id, label, selected in entries:
                action = QAction(label, menu, checkable=True, checked=selected)
                action.triggered.connect(lambda _=False, k=kind, t=track_id: self._player.select_track(k, t))
                group.addAction(action)
                menu.addAction(action)

    def _toggle_fullscreen(self) -> None:
        full = not self.isFullScreen()
        for widget in (self.menuBar(), self.statusBar(), self._controls, self._playlist):
            widget.setVisible(not full)
        self.showFullScreen() if full else self.showNormal()

    def _exit_fullscreen(self) -> None:
        if self.isFullScreen():
            self._toggle_fullscreen()

    def _screenshot(self) -> None:
        configured = self._config.player.screenshot_dir
        pictures = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        self._player.screenshot(Path(configured) if configured else Path(pictures) / "Inkplayer")

    # ---------- 文件对话框 / 拖放 ----------
    def _open_files_dialog(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "打开文件", "", MEDIA_FILTER)
        self.open_paths([Path(n) for n in names])

    def _load_subtitle_dialog(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "加载字幕", "", SUBTITLE_FILTER)
        if name:
            self._attach_subtitle(Path(name))

    def _attach_subtitle(self, sub_path: Path) -> None:
        self._player.add_subtitle(sub_path)
        QTimer.singleShot(TRACK_REBUILD_DELAY_MS, self._rebuild_track_menus)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        self.open_paths([Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()])

    # ---------- 画面功能（美颜 + 插帧统一管线） ----------
    def _sync_beauty_controls(self, checked: bool) -> None:
        self._beauty_action.blockSignals(True)
        self._beauty_action.setChecked(checked)
        self._beauty_action.blockSignals(False)
        self._controls.set_beauty_checked(checked)

    def _sync_interp_controls(self, checked: bool) -> None:
        self._interp_action.blockSignals(True)
        self._interp_action.setChecked(checked)
        self._interp_action.blockSignals(False)
        self._controls.set_interp_checked(checked)

    def _toggle_beauty(self, checked: bool) -> None:
        self._sync_beauty_controls(checked)
        if not checked:
            self._beauty.disable()
            self._pipeline.set_face_shaping(False, None, None)
            return
        self._beauty.enable(self._config.beauty)
        self._sync_face_shaping(self._config.beauty)

    def _open_beauty_panel(self) -> None:
        if self._beauty_panel is None:
            self._beauty_panel = BeautyPanel(self._config.beauty, self)
            self._beauty_panel.setStyleSheet(build_stylesheet(self._config.theme))
            self._beauty_panel.params_changed.connect(self._on_beauty_params)
        self._beauty_panel.show()
        self._beauty_panel.raise_()

    def _on_beauty_params(self, params: BeautyConfig) -> None:
        self._config.beauty = params
        if not self._beauty.enabled:
            self._sync_beauty_controls(True)
            self._beauty.enable(params)
        else:
            self._beauty.update(params)
        self._sync_face_shaping(params)

    def _sync_face_shaping(self, params: BeautyConfig) -> None:
        need_shape = self._beauty.enabled and has_face_shaping(params)
        if not need_shape:
            self._pipeline.set_face_shaping(False, None, None)
            return
        model_file = model_manager.models_dir() / "face-landmarker" / model_manager.FACE_LANDMARKER_FILENAME
        if model_file.is_file() and model_file.stat().st_size > 0:
            try:
                self._pipeline.set_face_shaping(True, model_file, warp_params_path())
            except Exception as exc:
                logger.exception("开启五官塑形失败")
                QMessageBox.warning(self, "五官塑形", f"开启失败：{exc}")
            return
        if self._current_task is None:
            self._run_task(
                "准备人脸模型",
                lambda ctx: (ctx.report(None, "下载人脸关键点模型"), model_manager.ensure_face_landmarker())[1],
                self._on_face_model_ready,
            )

    def _on_face_model_ready(self, model_path: Path) -> None:
        if self._beauty.enabled and has_face_shaping(self._config.beauty):
            try:
                self._pipeline.set_face_shaping(True, model_path, warp_params_path())
            except Exception as exc:
                logger.exception("开启五官塑形失败")
                QMessageBox.warning(self, "五官塑形", f"开启失败：{exc}")

    def _toggle_interpolation(self, checked: bool) -> None:
        if not checked:
            self._sync_interp_controls(False)
            self._pipeline.disable_interpolation()
            self._stats_timer.stop()
            self._interp_label.clear()
            return
        try:
            backend = self._pipeline.enable_interpolation(self._config.interpolation, has_nvidia=self._gpu is not None)
        except Exception as exc:  # mpv 命令或脚本写入失败
            logger.exception("开启插帧失败")
            self._sync_interp_controls(False)
            QMessageBox.warning(self, "插帧", f"开启插帧失败：{exc}")
            return
        self._sync_interp_controls(True)
        self.statusBar().showMessage(f"插帧已开启，后端 {backend}", STATUS_MESSAGE_MS)
        self._stats_timer.start()

    def _update_interp_stats(self) -> None:
        fps = self._player.get_property("estimated-vf-fps")
        drops = self._player.get_property("frame-drop-count")
        fps_text = f"{fps:.1f}" if isinstance(fps, (int, float)) else "-"
        self._interp_label.setText(f"插帧[{self._pipeline.interp_backend}] 输出 {fps_text} fps 掉帧 {drops or 0}")

    # ---------- 后台任务 ----------
    def _require_current_file(self) -> Path | None:
        path = self._player.current_path
        if path is None:
            QMessageBox.information(self, "Inkplayer", "请先打开一个文件")
        return path

    def _generate_subtitles(self, translate: bool) -> None:
        media = self._require_current_file()
        if media is None:
            return
        cfg = self._config
        translate_cfg = cfg.translate if translate else None
        self._run_task(
            "字幕生成",
            lambda ctx: generate_subtitles(media, cfg.asr, translate_cfg, cfg.hf_endpoint, ctx),
            self._attach_subtitle,
        )

    def _start_demosaic(self) -> None:
        media = self._require_current_file()
        if media is None:
            return
        command = list(self._config.demosaic.command)
        self._run_task(
            "去马赛克",
            lambda ctx: run_demosaic(media, command, ctx),
            lambda output, src=media: self._on_demosaic_done(src, output),
        )

    def _on_demosaic_done(self, source: Path, output: Path) -> None:
        anchor = self._playlist_source_map.get(source, source)
        self._playlist_source_map[output] = anchor
        self.play(output, start=self._position)
        self.statusBar().showMessage("去马赛克完成，已切换到处理后的视频", STATUS_MESSAGE_MS)

    def _run_task(self, name: str, fn: Callable, on_done: Callable[[Any], None]) -> None:
        if self._current_task is not None:
            QMessageBox.information(self, "Inkplayer", f"「{self._current_task.name}」正在进行，请等待或取消")
            return
        handle = self._tasks.create(name, fn)
        self._current_task = handle
        self._task_progress.setVisible(True)
        self._task_cancel.setVisible(True)
        handle.progress.connect(self._on_task_progress)
        handle.finished.connect(lambda result: (self._end_task(f"{name}完成"), on_done(result)))
        handle.failed.connect(lambda error: (self._end_task(f"{name}失败"), QMessageBox.warning(self, name, error)))
        handle.cancelled.connect(lambda: self._end_task(f"{name}已取消"))
        handle.start()

    def _on_task_progress(self, fraction: float, message: str) -> None:
        self._task_label.setText(message)
        if fraction < 0:
            self._task_progress.setRange(0, 0)  # 不确定进度
        else:
            self._task_progress.setRange(0, 100)
            self._task_progress.setValue(round(fraction * 100))

    def _end_task(self, message: str) -> None:
        self._current_task = None
        self._task_label.clear()
        self._task_progress.setVisible(False)
        self._task_cancel.setVisible(False)
        self.statusBar().showMessage(message, STATUS_MESSAGE_MS)

    def _cancel_current_task(self) -> None:
        if self._current_task is not None:
            self._current_task.cancel()
            self._task_label.setText("正在取消...")

    # ---------- 设置与退出 ----------
    def _open_settings(self) -> None:
        old_theme = self._config.theme
        old_interp = InterpolationConfig(
            backend=self._config.interpolation.backend,
            multiplier=self._config.interpolation.multiplier,
        )
        dialog = SettingsDialog(self._config, self)
        dialog.setStyleSheet(build_stylesheet(self._config.theme))
        if dialog.exec() != SettingsDialog.DialogCode.Accepted:
            return
        self._config = dialog.result_config()
        save_config(self._config)
        if self._config.theme != old_theme:
            self._apply_theme(self._config.theme)
        if not self._pipeline.interp_enabled and not self._pipeline.face_shaping:
            self._player.set_property("hwdec", self._config.player.hwdec)
        elif self._pipeline.interp_enabled and self._config.interpolation != old_interp:
            try:
                backend = self._pipeline.enable_interpolation(self._config.interpolation, has_nvidia=self._gpu is not None)
                self.statusBar().showMessage(f"插帧设置已更新，后端 {backend}", STATUS_MESSAGE_MS)
            except Exception as exc:
                logger.exception("更新插帧设置失败")
                QMessageBox.warning(self, "插帧", f"更新插帧设置失败：{exc}")

    def closeEvent(self, event: Any) -> None:
        self._config.player.volume = self._controls.volume()
        try:
            save_config(self._config)
        except OSError:
            logger.exception("保存配置失败")
        self._tasks.cancel_all()
        self._player.shutdown()
        super().closeEvent(event)

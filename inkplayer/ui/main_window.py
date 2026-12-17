"""主窗口：PotPlayer 风格无边框极简布局（一体化顶栏、纯黑视频区水印、右侧播放列表、细巧底栏）。"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QRect, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QDragEnterEvent, QDropEvent, QKeySequence, QMouseEvent
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox, QProgressBar,
    QPushButton, QStackedLayout, QVBoxLayout, QWidget,
)

from inkplayer.core import model_manager
from inkplayer.core.config import AppConfig, BeautyConfig, InterpolationConfig, save_config
from inkplayer.core.gpu import detect_nvidia_gpu
from inkplayer.core.tasks import TaskHandle, TaskManager
from inkplayer.features.beauty.controller import BeautyController, warp_params_path
from inkplayer.features.beauty.presets import needs_face_pipeline
from inkplayer.features.demosaic.queue import STATUS_SKIPPED, DemosaicJob, DemosaicQueue
from inkplayer.features.subtitles.service import SubtitleResult, generate_subtitles
from inkplayer.features.video_pipeline import VideoPipelineController
from inkplayer.player.mpv_widget import MpvWidget
from inkplayer.ui.beauty_panel import BeautyPanel
from inkplayer.ui.control_bar import ControlBar
from inkplayer.ui.demosaic_dialog import DemosaicDialog
from inkplayer.ui.playlist import PlaylistDock
from inkplayer.ui.settings_dialog import SettingsDialog
from inkplayer.ui.theme import build_stylesheet, palette_for, svg_icon
from inkplayer.ui.title_bar import TitleBar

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
RESIZE_MARGIN = 6
FACE_DETACH_DELAY_MS = 1500
# 退出时等待去码工作线程删除半成品的上限（结束子进程本身是立即的）
DEMOSAIC_SHUTDOWN_WAIT_S = 15


class _WatermarkOverlay(QWidget):
    """未播放时中央纯黑区展示的 InkPlayer 极简水印（参考 PotPlayer）。"""

    def __init__(self, on_open: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("videoHost")
        self._on_open = on_open
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._icon_lbl = QLabel()
        self._text_lbl = QLabel("InkPlayer")
        self._text_lbl.setObjectName("watermarkText")

        row = QHBoxLayout()
        row.setSpacing(10)
        row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self._icon_lbl)
        row.addWidget(self._text_lbl)

        root = QVBoxLayout(self)
        root.addStretch(1)
        root.addLayout(row)
        root.addStretch(1)

    def apply_theme(self, theme: str) -> None:
        muted = palette_for(theme)["muted"]
        self._icon_lbl.setPixmap(svg_icon("watermark_play", muted, 42).pixmap(42, 42))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_open()
            event.accept()
            return
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.setWindowTitle("InkPlayer")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.resize(*DEFAULT_SIZE)
        self.setMinimumSize(640, 420)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)

        self._config = config
        self._position = 0.0
        self._tasks = TaskManager(self)
        self._current_task: TaskHandle | None = None
        self._face_models_pending = False  # 人物美颜模型因有其他后台任务而推迟下载
        self._was_maximized = False  # 进入全屏前的窗口状态
        self._playlist_was_visible = True
        self._demosaic_queue = DemosaicQueue(
            self,
            scan_interval_getter=lambda: self._config.demosaic.scan_interval_s,
            hf_endpoint_getter=lambda: self._config.hf_endpoint,
        )
        self._resize_edges: Qt.Edge = Qt.Edge(0)
        self._resize_origin: QPoint | None = None
        self._resize_geom: QRect | None = None
        self._gpu = detect_nvidia_gpu()
        logger.info("显卡探测 gpu=%s", self._gpu)

        self._title_bar = TitleBar(self)
        self._player = MpvWidget(self, hwdec=config.player.hwdec)
        self._watermark = _WatermarkOverlay(self._open_files_dialog, self)
        self._controls = ControlBar(self)
        self._playlist = PlaylistDock(self)
        self._beauty = BeautyController(self._player)
        self._pipeline = VideoPipelineController(self._player)
        self._beauty_panel: BeautyPanel | None = None
        self._demosaic_dialog: DemosaicDialog | None = None
        self._stats_timer = QTimer(self, interval=STATS_INTERVAL_MS, timeout=self._update_interp_stats)
        self._face_detach_timer = QTimer(
            self, singleShot=True, interval=FACE_DETACH_DELAY_MS, timeout=self._detach_face_pipeline_if_unused,
        )

        self._build_layout()
        self._build_status_bar()
        self._build_menus()
        self._connect_signals()
        self._controls.set_volume(config.player.volume)
        self._controls.set_paused(True)
        self._restore_playlist()
        self._apply_theme(config.theme)
        self._apply_resize_border()

    # ---------- 布局与主题 ----------
    def _apply_theme(self, theme: str) -> None:
        self.setStyleSheet(build_stylesheet(theme))
        self._title_bar.apply_theme(theme)
        self._controls.apply_theme(theme)
        self._playlist.apply_theme(theme)
        self._watermark.apply_theme(theme)
        if self._beauty_panel is not None:
            self._beauty_panel.setStyleSheet(build_stylesheet(theme))
        if self._demosaic_dialog is not None:
            self._demosaic_dialog.setStyleSheet(build_stylesheet(theme))

    def _toggle_theme(self) -> None:
        self._config.theme = "light" if self._config.theme == "dark" else "dark"
        self._apply_theme(self._config.theme)

    def _build_layout(self) -> None:
        self._video_host = QWidget()
        self._video_host.setObjectName("videoHost")
        self._video_stack = QStackedLayout(self._video_host)
        self._video_stack.setContentsMargins(0, 0, 0, 0)
        self._video_stack.addWidget(self._watermark)
        self._video_stack.addWidget(self._player)
        self._video_stack.setCurrentWidget(self._watermark)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._video_host, 1)
        body.addWidget(self._playlist)

        central = QWidget()
        central.setMouseTracking(True)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._title_bar)
        root.addLayout(body, 1)
        root.addWidget(self._controls)
        self.setCentralWidget(central)

    def _build_status_bar(self) -> None:
        self._task_label = QLabel()
        self._task_progress = QProgressBar(maximumWidth=180, visible=False)
        self._task_cancel = QPushButton("取消", visible=False, clicked=self._cancel_current_task)
        self._interp_label = QLabel()
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        bar.hide()
        for widget in (self._interp_label, self._task_label, self._task_progress, self._task_cancel):
            bar.addPermanentWidget(widget)

    def _refresh_status_bar_visibility(self) -> None:
        bar = self.statusBar()
        need = (
            self._current_task is not None
            or self._pipeline.interp_enabled
            or bool(bar.currentMessage())
        )
        bar.setVisible(need and not self.isFullScreen())

    def _show_status_message(self, message: str, timeout_ms: int = STATUS_MESSAGE_MS) -> None:
        bar = self.statusBar()
        bar.showMessage(message, timeout_ms)
        self._refresh_status_bar_visibility()
        QTimer.singleShot(timeout_ms + 50, self._refresh_status_bar_visibility)

    def _action(self, menu: QMenu, text: str, slot: Callable, shortcut: str | None = None,
                checkable: bool = False) -> QAction:
        action = QAction(text, self, checkable=checkable)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(slot)
        menu.addAction(action)
        self.addAction(action)  # 全屏隐藏控件后快捷键依然有效
        return action

    def _build_menus(self) -> None:
        self._main_menu = QMenu(self)

        file_menu = self._main_menu.addMenu("文件")
        self._action(file_menu, "打开文件...", self._open_files_dialog, "Ctrl+O")
        self._action(file_menu, "设置...", self._open_settings)
        self._action(file_menu, "退出", self.close)

        play_menu = self._main_menu.addMenu("播放")
        self._action(play_menu, "播放 / 暂停", self._player.toggle_pause, "Space")
        self._action(play_menu, "停止", self._stop_playback)
        self._action(play_menu, "上一项", self._play_prev)
        self._action(play_menu, "下一项", self._play_next)
        self._action(play_menu, "快退 5 秒", lambda: self._player.seek(-SEEK_STEP_S, relative=True), "Left")
        self._action(play_menu, "快进 5 秒", lambda: self._player.seek(SEEK_STEP_S, relative=True), "Right")
        self._action(play_menu, "音量+", lambda: self._step_volume(VOLUME_STEP), "Up")
        self._action(play_menu, "音量-", lambda: self._step_volume(-VOLUME_STEP), "Down")
        self._action(play_menu, "静音", self._toggle_mute, "M")
        self._action(play_menu, "全屏", self._toggle_fullscreen, "F")
        self._action(play_menu, "退出全屏", self._exit_fullscreen, "Esc")
        self._action(play_menu, "截图", self._screenshot, "S")
        self._audio_menu = play_menu.addMenu("音轨")

        self._sub_menu = self._main_menu.addMenu("字幕")
        self._action(self._sub_menu, "加载字幕文件...", self._load_subtitle_dialog)
        self._action(self._sub_menu, "AI 生成字幕", lambda: self._generate_subtitles(translate=False))
        self._action(self._sub_menu, "AI 生成双语字幕（识别 + 翻译）", lambda: self._generate_subtitles(translate=True))
        self._sub_menu.addSeparator()
        self._sub_track_menu = self._sub_menu.addMenu("字幕轨")

        video_menu = self._main_menu.addMenu("画面与 AI")
        self._beauty_action = self._action(video_menu, "轻美颜", self._toggle_beauty, checkable=True)
        self._action(video_menu, "轻美颜参数与预设...", self._open_beauty_panel)
        self._interp_action = self._action(video_menu, "AI 插帧", self._toggle_interpolation, checkable=True)
        self._action(video_menu, "去马赛克任务队列（独立导出）...", self._open_demosaic_dialog)
        video_menu.addSeparator()
        self._action(video_menu, "切换深色 / 浅色主题", self._toggle_theme)

        self._main_menu.addSeparator()
        self._action(self._main_menu, "设置...", self._open_settings)

        self._title_bar.set_main_menu(self._main_menu)
        self._controls.bind_menus(self._audio_menu, self._sub_menu)

    def _connect_signals(self) -> None:
        self._title_bar.pin_toggled.connect(self._toggle_always_on_top)
        self._title_bar.theme_clicked.connect(self._toggle_theme)
        self._title_bar.minimize_clicked.connect(self.showMinimized)
        self._title_bar.maximize_clicked.connect(self._toggle_maximize)
        self._title_bar.close_clicked.connect(self.close)

        self._player.time_pos_changed.connect(self._on_time_pos)
        self._player.duration_changed.connect(self._controls.set_duration)
        self._player.pause_changed.connect(self._controls.set_paused)
        self._player.file_loaded.connect(self._rebuild_track_menus)
        self._player.end_reached.connect(self._play_next)
        self._player.load_failed.connect(self._on_load_failed)

        self._controls.play_pause_clicked.connect(self._player.toggle_pause)
        self._controls.stop_clicked.connect(self._stop_playback)
        self._controls.prev_clicked.connect(self._play_prev)
        self._controls.next_clicked.connect(self._play_next)
        self._controls.open_clicked.connect(self._open_files_dialog)
        self._controls.seek_requested.connect(self._player.seek)
        self._controls.volume_changed.connect(self._player.set_volume)
        self._controls.mute_toggled.connect(self._toggle_mute)
        self._controls.speed_changed.connect(self._player.set_speed)
        self._controls.beauty_toggled.connect(self._toggle_beauty)
        self._controls.beauty_panel_clicked.connect(self._open_beauty_panel)
        self._controls.interp_toggled.connect(self._toggle_interpolation)
        self._controls.demosaic_clicked.connect(self._open_demosaic_dialog)
        self._controls.playlist_toggled.connect(self._toggle_playlist)
        self._controls.settings_clicked.connect(self._open_settings)
        self._controls.fullscreen_clicked.connect(self._toggle_fullscreen)

        self._playlist.play_requested.connect(self.play)
        self._playlist.add_files_clicked.connect(self._open_files_dialog)
        self._playlist.playlist_changed.connect(self._save_playlist_config)

        self._demosaic_queue.jobs_changed.connect(self._sync_demosaic_button)
        self._demosaic_queue.job_updated.connect(lambda _id: self._sync_demosaic_button())
        self._demosaic_queue.job_finished.connect(self._on_demosaic_job_finished)
        self._demosaic_queue.job_failed.connect(self._on_demosaic_job_failed)

    # ---------- 窗口控制（置顶 / 最大化 / 边缘缩放） ----------
    def _toggle_always_on_top(self, checked: bool) -> None:
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
        self.show()
        self._title_bar.apply_theme(self._config.theme)

    def _toggle_maximize(self) -> None:
        if self.isFullScreen():
            self._toggle_fullscreen()
        elif self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _apply_resize_border(self) -> None:
        """窗口模式下四周留出 RESIZE_MARGIN 宽、只属于主窗口自身的一圈，用于拖拽缩放。

        不留的话四条边都被子控件盖住（标题栏、水印 / mpv 原生视频窗口、播放列表、控制栏），
        主窗口收不到边缘的鼠标事件，左边缘点击还会落到水印上打开文件对话框。最大化和全屏时不留。
        """
        margin = 0 if (self.isMaximized() or self.isFullScreen()) else RESIZE_MARGIN
        self.setContentsMargins(margin, margin, margin, margin)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            self._apply_resize_border()
        super().changeEvent(event)

    def _hit_edges(self, pos: QPoint) -> Qt.Edge:
        edges = Qt.Edge(0)
        if self.isMaximized() or self.isFullScreen():
            return edges
        if pos.x() <= RESIZE_MARGIN:
            edges |= Qt.Edge.LeftEdge
        elif pos.x() >= self.width() - RESIZE_MARGIN:
            edges |= Qt.Edge.RightEdge
        if pos.y() <= RESIZE_MARGIN:
            edges |= Qt.Edge.TopEdge
        elif pos.y() >= self.height() - RESIZE_MARGIN:
            edges |= Qt.Edge.BottomEdge
        return edges

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            edges = self._hit_edges(event.position().toPoint())
            if edges and self.windowHandle() is not None and self.windowHandle().startSystemResize(edges):
                event.accept()  # 交给系统缩放：支持 Windows 贴边，跨不同 DPI 的显示器也不跳位
                return
            if edges:  # 平台不支持系统缩放时手动处理
                self._resize_edges = edges
                self._resize_origin = event.globalPosition().toPoint()
                self._resize_geom = self.geometry()
                event.accept()
                return
        elif event.button() == Qt.MouseButton.RightButton:
            self._main_menu.popup(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._resize_origin is not None and self._resize_geom is not None:
            delta = event.globalPosition().toPoint() - self._resize_origin
            geom = QRect(self._resize_geom)
            min_w, min_h = self.minimumWidth(), self.minimumHeight()
            if self._resize_edges & Qt.Edge.LeftEdge:
                geom.setLeft(min(geom.right() - min_w, geom.left() + delta.x()))
            if self._resize_edges & Qt.Edge.RightEdge:
                geom.setRight(max(geom.left() + min_w, geom.right() + delta.x()))
            if self._resize_edges & Qt.Edge.TopEdge:
                geom.setTop(min(geom.bottom() - min_h, geom.top() + delta.y()))
            if self._resize_edges & Qt.Edge.BottomEdge:
                geom.setBottom(max(geom.top() + min_h, geom.bottom() + delta.y()))
            self.setGeometry(geom)
            event.accept()
            return

        edges = self._hit_edges(event.position().toPoint())
        if edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edges in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._resize_edges = Qt.Edge(0)
        self._resize_origin = None
        self._resize_geom = None
        super().mouseReleaseEvent(event)

    # ---------- 播放 ----------
    def _restore_playlist(self) -> None:
        valid = [Path(p) for p in self._config.playlist if Path(p).is_file()]
        if valid:
            self._playlist.set_paths(valid)
            if self._config.last_played:
                last = Path(self._config.last_played)
                if last in valid:
                    self._playlist.mark_current(last)
        if len(valid) != len(self._config.playlist):
            self._save_playlist_config()

    def _save_playlist_config(self) -> None:
        self._config.playlist = [str(p) for p in self._playlist.paths()]
        try:
            save_config(self._config)
        except OSError:
            logger.exception("保存播放列表失败")

    def open_paths(self, paths: list[Path]) -> None:
        files = [p for p in paths if p.is_file()]
        if not files:
            return
        self._playlist.add_paths(files)
        self.play(files[0])

    def play(self, path: Path, start: float | None = None) -> bool:
        """返回是否开始播放。播放列表是持久化的，里面的文件可能已被移走或删除。"""
        if not path.is_file():
            self._show_status_message(f"文件不存在或已被移动：{path}")
            return False
        self._video_stack.setCurrentWidget(self._player)
        self._player.play(path, start)
        self._playlist.mark_current(path)
        self._config.last_played = str(path)
        self._title_bar.set_title(path.name)
        self.setWindowTitle(f"{path.name} - InkPlayer")
        if self._demosaic_dialog is not None:
            self._demosaic_dialog.refresh_state()
        return True

    def _on_load_failed(self, reason: str) -> None:
        failed = self._player.current_path
        name = failed.name if failed else "当前文件"
        logger.warning("文件无法播放 path=%s reason=%s", failed, reason)
        self._show_status_message(f"无法播放「{name}」（{reason}），已跳到下一项")
        self._play_next()  # 自动连播不因一个坏文件中断

    def _stop_playback(self) -> None:
        self._player.stop()
        self._video_stack.setCurrentWidget(self._watermark)
        self._controls.set_position(0.0)
        self._controls.set_duration(0.0)
        self._controls.set_paused(True)
        self._title_bar.set_title("")
        self.setWindowTitle("InkPlayer")
        if self._demosaic_dialog is not None:
            self._demosaic_dialog.refresh_state()

    def _toggle_mute(self) -> None:
        muted = self._player.toggle_mute()
        self._controls.set_muted(muted)

    def _toggle_playlist(self, visible: bool) -> None:
        self._playlist.setVisible(visible)
        self._controls.set_playlist_checked(visible)

    def _on_time_pos(self, position: float) -> None:
        self._position = position
        self._controls.set_position(position)

    def _current_playlist_anchor(self) -> Path | None:
        return self._player.current_path

    def _play_next(self) -> None:
        anchor = self._current_playlist_anchor()
        candidate = self._playlist.next_after(anchor) if anchor else None
        while candidate is not None and not self.play(candidate):  # 跳过已不存在的文件
            candidate = self._playlist.next_after(candidate)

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
        if full:
            # 记下进入全屏前的状态，退出时原样恢复（以前总是回到普通大小，并强制显示播放列表）
            self._was_maximized = self.isMaximized()
            self._playlist_was_visible = self._playlist.isVisible()
        for widget in (self._title_bar, self._controls):
            widget.setVisible(not full)
        playlist_visible = False if full else self._playlist_was_visible
        self._playlist.setVisible(playlist_visible)
        if not full:
            self._controls.set_playlist_checked(playlist_visible)
        if full:
            self.showFullScreen()
        elif self._was_maximized:
            self.showMaximized()
        else:
            self.showNormal()
        self._refresh_status_bar_visibility()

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

    # ---------- 画面功能（轻美颜 + 插帧统一管线） ----------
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
        if self._person_pipeline_active():
            self._beauty.update(self._config.beauty, person_pipeline_active=True)

    def _open_beauty_panel(self) -> None:
        if self._beauty_panel is None:
            self._beauty_panel = BeautyPanel(self._config.beauty, self._config.custom_beauty, self)
            self._beauty_panel.setStyleSheet(build_stylesheet(self._config.theme))
            self._beauty_panel.params_changed.connect(self._on_beauty_params)
            self._beauty_panel.custom_saved.connect(self._on_custom_beauty_saved)
        self._beauty_panel.show()
        self._beauty_panel.raise_()

    def _on_custom_beauty_saved(self, params: BeautyConfig) -> None:
        self._config.custom_beauty = params
        try:
            save_config(self._config)
        except OSError:
            logger.exception("保存自定义美颜参数失败")
        self._show_status_message("已保存当前参数到「自定义」美颜组")

    def _on_beauty_params(self, params: BeautyConfig) -> None:
        self._config.beauty = params
        if not self._beauty.enabled:
            self._sync_beauty_controls(True)
            self._sync_face_shaping(params)
            self._beauty.enable(params, person_pipeline_active=self._person_pipeline_active())
        else:
            self._sync_face_shaping(params)
            self._beauty.update(params, person_pipeline_active=self._person_pipeline_active())

    def _person_pipeline_active(self) -> bool:
        """人物管线已挂上且分割模型已加载时，着色器才能把美白提亮交给它（只提亮人物）。
        分割模型还没就绪时由着色器继续全画面美白，避免只有脸变亮、脖子和手臂不亮。"""
        return self._pipeline.face_shaping and self._pipeline.segmenter_ready

    def _sync_face_shaping(self, params: BeautyConfig) -> None:
        need_pipe = self._beauty.enabled and needs_face_pipeline(params)
        if not need_pipe:
            if self._beauty.enabled and self._pipeline.face_shaping:
                # 滑杆拖回 0 时先不卸载：马上又拖回来就得重建管线（重新加载 MediaPipe，开着插帧时还要重载
                # TensorRT），画面会卡。参数全为 0 时处理器直接返回原帧，晚一点卸载没有副作用。
                self._face_detach_timer.start()
            else:
                self._pipeline.set_face_shaping(False, None, None)
            return
        self._face_detach_timer.stop()
        model_file = model_manager.models_dir() / "face-landmarker" / model_manager.FACE_LANDMARKER_FILENAME
        seg_file = model_manager.models_dir() / "face-landmarker" / model_manager.SELFIE_SEGMENTER_FILENAME
        face_ready = model_file.is_file() and model_file.stat().st_size > 0
        seg_ready = seg_file.is_file() and seg_file.stat().st_size > 0
        if face_ready:
            # 人脸模型就绪就先挂上，妆容和五官先生效；分割模型之后到位时会触发重建
            try:
                self._pipeline.set_face_shaping(True, model_file, warp_params_path(), segmenter_ready=seg_ready)
            except Exception as exc:
                logger.exception("开启人物美颜与微调失败")
                QMessageBox.warning(self, "轻美颜", f"开启人物美颜与微调失败：{exc}")
            if seg_ready or not params.person_only:
                return
        if self._current_task is None:
            self._run_task(
                "准备人脸与人物分割模型",
                lambda ctx: (
                    ctx.report(None, "下载人脸关键点与人物分割模型"),
                    model_manager.ensure_selfie_segmenter() if params.person_only else None,
                    model_manager.ensure_face_landmarker(),
                )[-1],
                self._on_face_model_ready,
            )
        elif not self._face_models_pending:
            # 同一时间只能跑一个后台任务；记下来，等当前任务结束后补做，而不是静默跳过
            self._face_models_pending = True
            self._show_status_message(f"「{self._current_task.name}」完成后会自动下载人物美颜模型")

    def _retry_pending_face_models(self) -> None:
        self._face_models_pending = False
        if self._beauty.enabled:
            self._sync_face_shaping(self._config.beauty)

    def _detach_face_pipeline_if_unused(self) -> None:
        if self._beauty.enabled and needs_face_pipeline(self._config.beauty):
            return
        self._pipeline.set_face_shaping(False, None, None)
        if self._beauty.enabled:
            self._beauty.update(self._config.beauty, person_pipeline_active=self._person_pipeline_active())

    def _on_face_model_ready(self, _model_path: Path) -> None:
        if self._beauty.enabled and needs_face_pipeline(self._config.beauty):
            self._sync_face_shaping(self._config.beauty)  # 重新检查两个模型，分割模型到位会触发重建
            self._beauty.update(self._config.beauty, person_pipeline_active=self._person_pipeline_active())

    def _toggle_interpolation(self, checked: bool) -> None:
        if not checked:
            self._sync_interp_controls(False)
            self._pipeline.disable_interpolation()
            self._stats_timer.stop()
            self._interp_label.clear()
            self._refresh_status_bar_visibility()
            return
        try:
            backend = self._pipeline.enable_interpolation(self._config.interpolation, has_nvidia=self._gpu is not None)
        except Exception as exc:
            logger.exception("开启插帧失败")
            self._sync_interp_controls(False)
            QMessageBox.warning(self, "插帧", f"开启插帧失败：{exc}")
            return
        self._sync_interp_controls(True)
        self._show_status_message(f"插帧已开启，后端 {backend}")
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
            QMessageBox.information(self, "InkPlayer", "请先打开一个视频或音频文件")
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
            lambda result: self._on_subtitles_ready(media, result),
        )

    def _on_subtitles_ready(self, media: Path, result: SubtitleResult) -> None:
        # 识别可能要几十分钟，期间用户可能已经切到别的视频，不能把字幕挂错
        if self._player.current_path == media:
            self._attach_subtitle(result.path)
        else:
            self._show_status_message(f"当前播放的已不是「{media.name}」，字幕未自动加载，已保存到 {result.path}")
        if result.warning:
            QMessageBox.warning(self, "字幕生成", result.warning)

    def _open_demosaic_dialog(self) -> None:
        if self._demosaic_dialog is None:
            self._demosaic_dialog = DemosaicDialog(
                self._demosaic_queue,
                current_media_getter=lambda: self._player.current_path,
                command_getter=lambda: list(self._config.demosaic.command),
                mode_getter=lambda: self._config.demosaic.mode,
                mode_setter=self._on_demosaic_mode_changed,
                parent=self,
            )
            self._demosaic_dialog.setStyleSheet(build_stylesheet(self._config.theme))
            self._demosaic_dialog.play_file_requested.connect(lambda p: self.open_paths([p]))
        self._demosaic_dialog.refresh_state()
        self._demosaic_dialog.show()
        self._demosaic_dialog.raise_()
        self._demosaic_dialog.activateWindow()

    def _on_demosaic_mode_changed(self, mode: str) -> None:
        self._config.demosaic.mode = mode
        try:
            save_config(self._config)
        except OSError:
            logger.exception("保存去马赛克模式失败")

    def _sync_demosaic_button(self) -> None:
        active = self._demosaic_queue.active_jobs()
        self._controls.set_demosaic_status(len(active), self._demosaic_queue.current_progress())

    def _on_demosaic_job_finished(self, job: DemosaicJob) -> None:
        if job.status == STATUS_SKIPPED:
            self._show_status_message(f"未检测到马赛克，已跳过：{job.source.name}")
        else:
            self._show_status_message(f"去马赛克导出完成：{job.output.name}")

    def _on_demosaic_job_failed(self, job: DemosaicJob) -> None:
        self._show_status_message(f"去马赛克失败：{job.source.name}")

    def _run_task(self, name: str, fn: Callable, on_done: Callable[[Any], None]) -> None:
        if self._current_task is not None:
            QMessageBox.information(self, "InkPlayer", f"「{self._current_task.name}」正在进行，请等待或取消")
            return
        handle = self._tasks.create(name, fn)
        self._current_task = handle
        self._task_progress.setVisible(True)
        self._task_cancel.setVisible(True)
        self._refresh_status_bar_visibility()
        handle.progress.connect(self._on_task_progress)
        handle.finished.connect(lambda result: (self._end_task(f"{name}完成"), on_done(result)))
        handle.failed.connect(lambda error: (self._end_task(f"{name}失败"), QMessageBox.warning(self, name, error)))
        handle.cancelled.connect(lambda: self._end_task(f"{name}已取消"))
        handle.start()

    def _on_task_progress(self, fraction: float, message: str) -> None:
        self._task_label.setText(message)
        if fraction < 0:
            self._task_progress.setRange(0, 0)
        else:
            self._task_progress.setRange(0, 100)
            self._task_progress.setValue(round(fraction * 100))

    def _end_task(self, message: str) -> None:
        self._current_task = None
        self._task_label.clear()
        self._task_progress.setVisible(False)
        self._task_cancel.setVisible(False)
        self._show_status_message(message)
        if self._face_models_pending:
            # 放到下一轮事件循环：此刻任务的完成回调还没执行
            QTimer.singleShot(0, self._retry_pending_face_models)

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
        dialog.result_config(self._config)
        try:
            save_config(self._config)
        except OSError as exc:
            logger.exception("保存设置失败")
            QMessageBox.warning(self, "设置", f"设置已生效，但保存到配置文件失败，重启后会丢失：\n{exc}")
        if self._config.theme != old_theme:
            self._apply_theme(self._config.theme)
        self._pipeline.set_user_hwdec(self._config.player.hwdec)
        if self._pipeline.interp_enabled and self._config.interpolation != old_interp:
            try:
                backend = self._pipeline.enable_interpolation(self._config.interpolation, has_nvidia=self._gpu is not None)
                self._show_status_message(f"插帧设置已更新，后端 {backend}")
            except Exception as exc:
                logger.exception("更新插帧设置失败")
                QMessageBox.warning(self, "插帧", f"更新插帧设置失败：{exc}")

    def _confirm_quit_with_demosaic_jobs(self) -> bool:
        pending = len(self._demosaic_queue.active_jobs())
        if pending == 0:
            return True
        answer = QMessageBox.question(
            self, "退出 InkPlayer",
            f"还有 {pending} 个去马赛克任务未完成（含排队中）。\n退出会取消这些任务，并删除未完成的导出文件。\n\n确定退出吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def closeEvent(self, event: Any) -> None:
        if not self._confirm_quit_with_demosaic_jobs():
            event.ignore()
            return
        self._config.player.volume = self._controls.volume()
        self._config.playlist = [str(p) for p in self._playlist.paths()]
        try:
            save_config(self._config)
        except OSError:
            logger.exception("保存配置失败")
        if not self._demosaic_queue.shutdown(DEMOSAIC_SHUTDOWN_WAIT_S):
            logger.warning("去马赛克任务未能在 %ss 内结束，可能残留未完成的导出文件", DEMOSAIC_SHUTDOWN_WAIT_S)
        self._tasks.cancel_all()
        self._player.shutdown()
        super().closeEvent(event)

"""独立去马赛克后台任务窗口：支持三步智能分段去码与全片模式，导出到原视频同目录。"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from inkplayer.features.demosaic.queue import (
    STATUS_CANCELLED, STATUS_COMPLETED, STATUS_FAILED, STATUS_QUEUED, STATUS_RUNNING, STATUS_SKIPPED,
    DemosaicJob, DemosaicQueue,
)
from inkplayer.features.demosaic.smart_runner import MODE_FULL, MODE_SMART

VIDEO_FILTER = "视频文件 (*.mp4 *.mkv *.avi *.mov *.flv *.webm *.wmv *.ts *.m2ts *.rmvb);;所有文件 (*)"
ROLE_JOB_ID = Qt.ItemDataRole.UserRole
MODE_ITEMS = (
    ("智能分段（推荐）", MODE_SMART),
    ("全片扫描去码", MODE_FULL),
)


def _reveal_in_explorer(path: Path) -> None:
    if sys.platform == "win32":
        if path.exists():
            subprocess.Popen(["explorer", "/select,", str(path)])
        else:
            subprocess.Popen(["explorer", str(path.parent)])


class DemosaicDialog(QDialog):
    """非模态独立去马赛克任务窗口，可随时查看队列、进度与打开导出目录。"""

    play_file_requested = Signal(Path)

    def __init__(
        self,
        queue: DemosaicQueue,
        current_media_getter: Callable[[], Path | None],
        command_getter: Callable[[], list[str]],
        mode_getter: Callable[[], str] | None = None,
        mode_setter: Callable[[str], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("去马赛克任务队列（独立导出）")
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setAcceptDrops(True)
        self.resize(840, 440)
        self.setMinimumSize(680, 340)

        self._queue = queue
        self._current_media_getter = current_media_getter
        self._command_getter = command_getter
        self._mode_getter = mode_getter or (lambda: MODE_SMART)
        self._mode_setter = mode_setter or (lambda _m: None)
        self._row_widgets: dict[str, tuple[QProgressBar, QLabel]] = {}

        top = QHBoxLayout()
        top.setSpacing(8)
        self._add_current_btn = QPushButton("添加当前播放视频", clicked=self._add_current)
        self._add_current_btn.setObjectName("presetBtn")
        self._add_files_btn = QPushButton("添加视频文件...", clicked=self._add_files)
        self._add_files_btn.setObjectName("presetBtn")

        self._mode_combo = QComboBox()
        for label, key in MODE_ITEMS:
            self._mode_combo.addItem(label, key)
        idx = self._mode_combo.findData(self._mode_getter())
        if idx >= 0:
            self._mode_combo.setCurrentIndex(idx)
        self._mode_combo.setToolTip("智能分段：先快速扫描有码区间再处理，省时；全片扫描：逐帧完整处理")
        self._mode_combo.currentIndexChanged.connect(self._on_mode_changed)

        self._clear_btn = QPushButton("清空已结束", clicked=self._queue.clear_finished)
        self._clear_btn.setObjectName("presetBtn")
        self._summary_lbl = QLabel("暂无任务")
        self._summary_lbl.setObjectName("hintLabel")
        top.addWidget(self._add_current_btn)
        top.addWidget(self._add_files_btn)
        top.addWidget(self._mode_combo)
        top.addWidget(self._clear_btn)
        top.addStretch(1)
        top.addWidget(self._summary_lbl)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["原视频", "导出文件（原目录追加后缀）", "进度与状态", "操作"])
        self._table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(38)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._table.setColumnWidth(2, 235)
        self._table.setColumnWidth(3, 156)

        hint = QLabel(
            "说明：智能分段模式会先快速扫描定位有码片段、仅对有码段去码，最后保留原视频音轨打包导出到原视频同目录（追加 _demosaic 后缀）。"
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 10)
        root.setSpacing(10)
        root.addLayout(top)
        root.addWidget(self._table, 1)
        root.addWidget(hint)

        self._queue.jobs_changed.connect(self._rebuild_table)
        self._queue.job_updated.connect(self._update_job_row)
        self.refresh_state()

    def _current_mode(self) -> str:
        return self._mode_combo.currentData() or MODE_SMART

    def _on_mode_changed(self) -> None:
        self._mode_setter(self._current_mode())

    def refresh_state(self) -> None:
        current = self._current_media_getter()
        self._add_current_btn.setEnabled(current is not None and current.is_file())
        self._add_current_btn.setToolTip(str(current) if current else "当前未打开视频")
        idx = self._mode_combo.findData(self._mode_getter())
        if idx >= 0 and idx != self._mode_combo.currentIndex():
            self._mode_combo.blockSignals(True)
            self._mode_combo.setCurrentIndex(idx)
            self._mode_combo.blockSignals(False)
        self._rebuild_table()

    def _add_current(self) -> None:
        current = self._current_media_getter()
        if current is not None and current.is_file():
            self._queue.enqueue([current], self._command_getter(), mode=self._current_mode())

    def _add_files(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "选择需要去马赛克的视频", "", VIDEO_FILTER)
        if names:
            self._queue.enqueue([Path(n) for n in names], self._command_getter(), mode=self._current_mode())

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        files = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if files:
            self._queue.enqueue(files, self._command_getter(), mode=self._current_mode())

    def _rebuild_table(self) -> None:
        jobs = self._queue.jobs()
        for row in range(self._table.rowCount()):
            for col in (2, 3):
                widget = self._table.cellWidget(row, col)
                self._table.removeCellWidget(row, col)
                if widget is not None:
                    widget.hide()
                    widget.setParent(None)
                    widget.deleteLater()
        self._row_widgets.clear()
        self._table.clearContents()
        self._table.setRowCount(0)
        self._table.setRowCount(len(jobs))
        for row, job in enumerate(jobs):
            self._populate_row(row, job)
        self._update_summary(jobs)

    def _update_summary(self, jobs: list[DemosaicJob]) -> None:
        if not jobs:
            self._summary_lbl.setText("暂无任务")
            return
        running = sum(1 for j in jobs if j.status == STATUS_RUNNING)
        queued = sum(1 for j in jobs if j.status == STATUS_QUEUED)
        done = sum(1 for j in jobs if j.status == STATUS_COMPLETED)
        self._summary_lbl.setText(f"进行中 {running} · 排队 {queued} · 已完成 {done}")

    def _populate_row(self, row: int, job: DemosaicJob) -> None:
        src_item = QTableWidgetItem(job.source.name)
        src_item.setData(ROLE_JOB_ID, job.job_id)
        src_item.setToolTip(str(job.source))
        self._table.setItem(row, 0, src_item)

        out_name = "-" if job.status == STATUS_SKIPPED else job.output.name
        out_item = QTableWidgetItem(out_name)
        out_item.setToolTip("无马赛克，未生成导出文件" if job.status == STATUS_SKIPPED else str(job.output))
        self._table.setItem(row, 1, out_item)

        progress_cell = QWidget()
        p_lay = QHBoxLayout(progress_cell)
        p_lay.setContentsMargins(6, 4, 6, 4)
        p_lay.setSpacing(6)
        bar = QProgressBar()
        bar.setFixedWidth(74)
        bar.setTextVisible(False)
        lbl = QLabel()
        lbl.setObjectName("hintLabel")
        p_lay.addWidget(bar)
        p_lay.addWidget(lbl, 1)
        self._row_widgets[job.job_id] = (bar, lbl)
        self._apply_progress(bar, lbl, job)
        self._table.setCellWidget(row, 2, progress_cell)

        ops = QWidget()
        o_lay = QHBoxLayout(ops)
        o_lay.setContentsMargins(4, 3, 4, 3)
        o_lay.setSpacing(4)
        if job.status in (STATUS_QUEUED, STATUS_RUNNING):
            cancel_btn = QPushButton("取消", clicked=lambda _=False, jid=job.job_id: self._queue.cancel(jid))
            cancel_btn.setObjectName("presetBtn")
            o_lay.addWidget(cancel_btn)
        elif job.status == STATUS_COMPLETED:
            dir_btn = QPushButton("打开目录", clicked=lambda _=False, out=job.output: _reveal_in_explorer(out))
            dir_btn.setObjectName("presetBtn")
            play_btn = QPushButton("播放", clicked=lambda _=False, out=job.output: self.play_file_requested.emit(out))
            play_btn.setObjectName("presetBtn")
            o_lay.addWidget(dir_btn)
            o_lay.addWidget(play_btn)
        elif job.status in (STATUS_FAILED, STATUS_CANCELLED, STATUS_SKIPPED):
            retry_btn = QPushButton(
                "重试",
                clicked=lambda _=False, jid=job.job_id: self._queue.retry(
                    jid, self._command_getter(), mode=self._current_mode(),
                ),
            )
            retry_btn.setObjectName("presetBtn")
            o_lay.addWidget(retry_btn)
        o_lay.addStretch(1)
        self._table.setCellWidget(row, 3, ops)

    def _update_job_row(self, job_id: str) -> None:
        pair = self._row_widgets.get(job_id)
        job = self._queue.get(job_id)
        if pair is None or job is None:
            return
        self._apply_progress(pair[0], pair[1], job)

    @staticmethod
    def _apply_progress(bar: QProgressBar, lbl: QLabel, job: DemosaicJob) -> None:
        if job.status == STATUS_RUNNING and job.progress is None:
            bar.setRange(0, 0)
        else:
            bar.setRange(0, 100)
            bar.setValue(round((job.progress or 0.0) * 100))
        lbl.setText(job.message)
        lbl.setToolTip(job.error or job.message)

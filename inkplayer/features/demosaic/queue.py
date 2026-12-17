"""去马赛克独立后台队列：按序调度离线导出任务，不干扰主播放器播放。"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from inkplayer.core.cancellation import TaskCancelled, TaskContext
from inkplayer.features.demosaic.lada_runner import output_path_for, terminate_active_processes
from inkplayer.features.demosaic.scanner import DEFAULT_SCAN_INTERVAL_S
from inkplayer.features.demosaic.smart_runner import MODE_SMART, DemosaicOutcome, run_smart_demosaic

logger = logging.getLogger(__name__)

STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_COMPLETED = "completed"
STATUS_SKIPPED = "skipped"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"
_DONE_STATUSES = {STATUS_COMPLETED, STATUS_SKIPPED, STATUS_FAILED, STATUS_CANCELLED}


@dataclass
class DemosaicJob:
    job_id: str
    source: Path
    output: Path
    mode: str = MODE_SMART
    status: str = STATUS_QUEUED
    progress: float | None = 0.0
    message: str = "排队中"
    error: str = ""
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False, compare=False)


class DemosaicQueue(QObject):
    """顺序执行的去马赛克后台队列，避免多任务并发占满显存。"""

    jobs_changed = Signal()
    job_updated = Signal(str)
    job_finished = Signal(object)
    job_failed = Signal(object)

    _worker_progress = Signal(str, float, str)
    _worker_done = Signal(str, str, str, str)

    def __init__(
        self,
        parent: QObject | None = None,
        runner: Callable = run_smart_demosaic,
        scan_interval_getter: Callable[[], float] | None = None,
        hf_endpoint_getter: Callable[[], str] | None = None,
    ) -> None:
        super().__init__(parent)
        self._runner = runner
        self._scan_interval_getter = scan_interval_getter or (lambda: DEFAULT_SCAN_INTERVAL_S)
        self._hf_endpoint_getter = hf_endpoint_getter or (lambda: "")
        self._jobs: list[DemosaicJob] = []
        self._command: list[str] = []
        self._running_id: str | None = None
        self._worker: threading.Thread | None = None
        self._worker_progress.connect(self._on_worker_progress)
        self._worker_done.connect(self._on_worker_done)

    def jobs(self) -> list[DemosaicJob]:
        return list(self._jobs)

    def get(self, job_id: str) -> DemosaicJob | None:
        return next((j for j in self._jobs if j.job_id == job_id), None)

    def active_jobs(self) -> list[DemosaicJob]:
        return [j for j in self._jobs if j.status in (STATUS_QUEUED, STATUS_RUNNING)]

    def current_progress(self) -> float | None:
        if self._running_id is None:
            return None
        job = self.get(self._running_id)
        return job.progress if job is not None else None

    def enqueue(self, paths: list[Path], command: list[str], mode: str = MODE_SMART) -> list[DemosaicJob]:
        self._command = list(command)
        reserved = {j.output for j in self._jobs if j.status not in _DONE_STATUSES}
        created: list[DemosaicJob] = []
        for path in paths:
            if not path.is_file():
                continue
            target = output_path_for(path, reserved=reserved)
            reserved.add(target)
            job = DemosaicJob(
                job_id=uuid.uuid4().hex[:8],
                source=path,
                output=target,
                mode=mode,
            )
            self._jobs.append(job)
            created.append(job)
        if created:
            self.jobs_changed.emit()
            self._start_next()
        return created

    def retry(self, job_id: str, command: list[str] | None = None, mode: str | None = None) -> DemosaicJob | None:
        job = self.get(job_id)
        if job is None or job.status not in (STATUS_FAILED, STATUS_CANCELLED, STATUS_SKIPPED):
            return None
        if command is not None:
            self._command = list(command)
        if mode is not None:
            job.mode = mode
        reserved = {j.output for j in self._jobs if j.job_id != job_id and j.status not in _DONE_STATUSES}
        job.output = output_path_for(job.source, reserved=reserved)
        job.status = STATUS_QUEUED
        job.progress = 0.0
        job.message = "排队中"
        job.error = ""
        job.cancel_event = threading.Event()
        self.jobs_changed.emit()
        self._start_next()
        return job

    def cancel(self, job_id: str) -> None:
        job = self.get(job_id)
        if job is None:
            return
        if job.status == STATUS_QUEUED:
            job.status = STATUS_CANCELLED
            job.message = "已取消"
            self.job_updated.emit(job_id)
            self.jobs_changed.emit()
        elif job.status == STATUS_RUNNING:
            job.cancel_event.set()
            job.message = "正在取消..."
            self.job_updated.emit(job_id)

    def clear_finished(self) -> None:
        before = len(self._jobs)
        self._jobs = [j for j in self._jobs if j.status not in _DONE_STATUSES]
        if len(self._jobs) != before:
            self.jobs_changed.emit()

    def cancel_all(self) -> None:
        changed = False
        for job in self._jobs:
            if job.status == STATUS_QUEUED:
                job.status = STATUS_CANCELLED
                job.message = "已取消"
                changed = True
            elif job.status == STATUS_RUNNING:
                job.cancel_event.set()
                job.message = "正在取消..."
        if changed:
            self.jobs_changed.emit()

    def shutdown(self, timeout_s: float) -> bool:
        """程序退出前调用：取消全部任务、立即结束运行中的子进程，并等待工作线程删除半成品。

        工作线程是守护线程，不等它的话解释器退出时会被直接杀掉，来不及清理。返回是否在超时内结束。
        """
        self.cancel_all()
        terminate_active_processes()
        worker = self._worker
        if worker is None:
            return True
        worker.join(timeout_s)
        return not worker.is_alive()

    def _start_next(self) -> None:
        if self._running_id is not None:
            return
        nxt = next((j for j in self._jobs if j.status == STATUS_QUEUED), None)
        if nxt is None:
            return
        nxt.status = STATUS_RUNNING
        nxt.progress = None
        nxt.message = "准备中..."
        self._running_id = nxt.job_id
        self.jobs_changed.emit()

        self._worker = threading.Thread(
            target=self._run_worker,
            args=(
                nxt.job_id, nxt.source, nxt.output, list(self._command),
                nxt.mode, self._scan_interval_getter(), self._hf_endpoint_getter(),
                nxt.cancel_event,
            ),
            name=f"demosaic-{nxt.job_id}",
            daemon=True,
        )
        self._worker.start()

    def _run_worker(
        self,
        job_id: str,
        source: Path,
        output: Path,
        command: list[str],
        mode: str,
        scan_interval_s: float,
        hf_endpoint: str,
        cancel_event: threading.Event,
    ) -> None:
        ctx = TaskContext(
            report_callback=lambda frac, msg: self._worker_progress.emit(
                job_id, -1.0 if frac is None else float(frac), msg
            ),
            cancel_event=cancel_event,
        )
        try:
            if self._runner is run_smart_demosaic:
                result = self._runner(
                    source, command, ctx,
                    mode=mode,
                    scan_interval_s=scan_interval_s,
                    hf_endpoint=hf_endpoint,
                    output_path=output,
                )
            else:
                result = self._runner(source, command, ctx, output_path=output)
        except TaskCancelled:
            self._worker_done.emit(job_id, STATUS_CANCELLED, "", "已取消")
        except Exception as exc:
            logger.exception("去马赛克任务失败 job=%s", job_id)
            self._worker_done.emit(job_id, STATUS_FAILED, str(exc), "失败")
        else:
            if isinstance(result, DemosaicOutcome):
                if result.status == "no_mosaic":
                    self._worker_done.emit(job_id, STATUS_SKIPPED, "", result.message)
                else:
                    self._worker_done.emit(job_id, STATUS_COMPLETED, str(result.output), result.message)
            else:
                self._worker_done.emit(job_id, STATUS_COMPLETED, str(result), "已完成")

    def _on_worker_progress(self, job_id: str, fraction: float, message: str) -> None:
        job = self.get(job_id)
        if job is None or job.status != STATUS_RUNNING:
            return
        job.progress = None if fraction < 0 else fraction
        job.message = message
        self.job_updated.emit(job_id)

    def _on_worker_done(self, job_id: str, status: str, payload: str, message: str) -> None:
        job = self.get(job_id)
        self._running_id = None
        if job is not None:
            job.status = status
            if status == STATUS_COMPLETED:
                job.output = Path(payload)
                job.progress = 1.0
                job.message = message or "已完成"
                self.job_finished.emit(job)
            elif status == STATUS_SKIPPED:
                job.progress = 1.0
                job.message = message or "未检测到马赛克"
                job.error = "若确认存在极微弱马赛克，可切换为「全片扫描去码」模式后点击重试"
                self.job_finished.emit(job)
            elif status == STATUS_CANCELLED:
                job.message = "已取消"
            else:
                job.error = payload
                job.message = "失败"
                self.job_failed.emit(job)
        self.jobs_changed.emit()
        self._start_next()

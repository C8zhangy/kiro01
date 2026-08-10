"""任务编排器：多文件队列，子进程隔离执行，强中止支持。"""
from __future__ import annotations

import logging
import multiprocessing
import os
import queue
import threading
import uuid
from pathlib import Path
from typing import Callable, Optional

from src.pipeline.progress_bus import EventType, ProgressBus, ProgressEvent
from src.pipeline.state_machine import InvalidTransitionError, StateMachine, TaskState

logger = logging.getLogger(__name__)

_CANCEL_TIMEOUT = 2.0  # 秒


def _worker_process(
    file_path: str,
    worker_fn: Callable[[str, multiprocessing.Queue], None],
    progress_queue: multiprocessing.Queue,
) -> None:
    """子进程入口：执行单文件 worker_fn，捕获异常后通过队列上报并以退出码1退出。

    Args:
        file_path: 待处理文件路径。
        worker_fn: 业务回调，签名 (file_path, progress_queue)。
        progress_queue: 进度事件队列。
    """
    try:
        worker_fn(file_path, progress_queue)
    except Exception as exc:  # noqa: BLE001
        try:
            progress_queue.put_nowait(
                ProgressEvent(
                    event_type=EventType.FILE_FAILED,
                    file_path=file_path,
                    error=str(exc),
                )
            )
        except Exception:  # noqa: BLE001
            pass
        os._exit(1)


def _try_create_task(db_path: str, file_path: str) -> Optional[int]:
    """调用 repo_task_history.create_task，失败时记录日志并返回 None。"""
    try:
        from src.persistence.repo_task_history import create_task
        return create_task(db_path=db_path, file_path=file_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning("create_task 调用失败（%s）: %s", file_path, exc)
        return None


def _try_finish_task(db_path: str, task_id: Optional[int], state: TaskState) -> None:
    """调用 repo_task_history.finish_task，失败时记录日志。"""
    if task_id is None:
        return
    try:
        from src.persistence.repo_task_history import finish_task
        finish_task(db_path=db_path, task_id=task_id, state=state.value)
    except Exception as exc:  # noqa: BLE001
        logger.warning("finish_task 调用失败（task_id=%s）: %s", task_id, exc)


class TaskOrchestrator:
    """多文件队列编排，子进程隔离执行。"""

    def __init__(self, progress_bus: ProgressBus, db_path: str) -> None:
        """初始化编排器。

        Args:
            progress_bus: 进度事件总线实例。
            db_path: SQLite 数据库路径（供 repo_task_history 使用）。
        """
        self._bus = progress_bus
        self._db_path = db_path
        self._state_machine: Optional[StateMachine] = None
        self._current_process: Optional[multiprocessing.Process] = None
        self._running = False
        self._batch_id: Optional[str] = None
        self._output_dir: Optional[str] = None

    def submit_batch(
        self,
        file_paths: list[str],
        worker_fn: Callable[[str, multiprocessing.Queue], None],
        output_dir: Optional[str] = None,
    ) -> str:
        """提交一批文件，返回 batch_id。

        Args:
            file_paths: 待处理文件路径列表。
            worker_fn: 业务回调，签名 (file_path, progress_queue)。
            output_dir: 输出目录，用于取消后清理 .tmp 文件。

        Returns:
            batch_id 字符串。

        Raises:
            RuntimeError: 已有批次正在运行时拒绝提交。
        """
        if self._running:
            raise RuntimeError("已有批次正在运行，请先取消或等待完成")

        batch_id = str(uuid.uuid4())
        self._batch_id = batch_id
        self._output_dir = output_dir
        self._state_machine = StateMachine(file_paths)
        self._running = True

        t = threading.Thread(
            target=self._run_queue,
            args=(file_paths, worker_fn),
            daemon=True,
        )
        t.start()
        return batch_id

    def _run_queue(
        self,
        file_paths: list[str],
        worker_fn: Callable[[str, multiprocessing.Queue], None],
    ) -> None:
        """后台线程：逐个文件处理，单文件失败隔离。"""
        assert self._state_machine is not None
        sm = self._state_machine

        for file_path in file_paths:
            if not self._running:
                break
            self._process_one_file(file_path, worker_fn, sm)

        self._finalize_batch(sm)

    def _process_one_file(
        self,
        file_path: str,
        worker_fn: Callable[[str, multiprocessing.Queue], None],
        sm: StateMachine,
    ) -> None:
        """处理单个文件：启动子进程，等待完成，转发事件，更新状态。"""
        per_file_q: multiprocessing.Queue = multiprocessing.Queue(maxsize=200)
        sm.transition(file_path, TaskState.RUNNING)
        self._bus.emit(ProgressEvent(event_type=EventType.FILE_START, file_path=file_path))
        task_id = _try_create_task(self._db_path, file_path)

        proc = multiprocessing.Process(
            target=_worker_process,
            args=(file_path, worker_fn, per_file_q),
            daemon=True,
        )
        self._current_process = proc
        proc.start()
        proc.join()
        self._current_process = None

        if not self._running:
            return

        self._forward_events(per_file_q)
        self._update_file_state(file_path, proc.exitcode, sm, task_id)

    def _forward_events(self, per_file_q: multiprocessing.Queue) -> None:
        """将子进程队列中的事件转发到主 bus。"""
        while True:
            try:
                self._bus.emit(per_file_q.get_nowait())
            except queue.Empty:
                break

    def _update_file_state(
        self,
        file_path: str,
        exit_code: Optional[int],
        sm: StateMachine,
        task_id: Optional[int],
    ) -> None:
        """根据子进程退出码更新状态机并发送结果事件。"""
        current_state = sm.get_task(file_path).state
        if exit_code == 0 and current_state == TaskState.RUNNING:
            sm.transition(file_path, TaskState.DONE)
            self._bus.emit(
                ProgressEvent(event_type=EventType.FILE_DONE, file_path=file_path, progress_pct=100)
            )
            _try_finish_task(self._db_path, task_id, TaskState.DONE)
        elif current_state == TaskState.RUNNING:
            sm.transition(file_path, TaskState.FAILED, error_msg=f"子进程退出码: {exit_code}")
            self._bus.emit(
                ProgressEvent(event_type=EventType.FILE_FAILED, file_path=file_path, error=f"子进程退出码: {exit_code}")
            )
            _try_finish_task(self._db_path, task_id, TaskState.FAILED)

    def _finalize_batch(self, sm: StateMachine) -> None:
        """批次结束处理：发送 BATCH_DONE 事件，重置运行标志。

        Args:
            sm: 状态机实例（未使用，保留供扩展）。
        """
        if self._running:
            self._running = False
            self._bus.emit(ProgressEvent(event_type=EventType.BATCH_DONE, file_path=""))

    def cancel(self) -> None:
        """强中止：terminate子进程，清理.tmp，≤2秒返回。"""
        if not self._running:
            return

        self._running = False

        proc = self._current_process
        if proc is not None and proc.is_alive():
            proc.terminate()
            proc.join(timeout=_CANCEL_TIMEOUT)
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=0.5)

        if self._state_machine is not None:
            for task in self._state_machine.get_all():
                if task.state == TaskState.RUNNING:
                    try:
                        self._state_machine.transition(task.file_path, TaskState.CANCELLED)
                    except InvalidTransitionError:
                        logger.debug("cancel: %s 已不在 RUNNING 状态，跳过", task.file_path)

        self._cleanup_tmp()
        self._bus.emit(ProgressEvent(event_type=EventType.CANCELLED, file_path=""))
        logger.info("TaskOrchestrator: 已取消，.tmp 已清理")

    def _cleanup_tmp(self) -> None:
        """清理输出目录下的 .tmp 残留文件。"""
        search_dirs: list[Path] = []
        if self._output_dir:
            search_dirs.append(Path(self._output_dir))
        if self._state_machine:
            for task in self._state_machine.get_all():
                p = Path(task.file_path).parent
                if p not in search_dirs:
                    search_dirs.append(p)

        for d in search_dirs:
            if not d.exists():
                continue
            for tmp in d.rglob("*.tmp"):
                try:
                    tmp.unlink()
                    logger.warning("取消后清理 .tmp: %s", tmp)
                except OSError as e:
                    logger.warning("清理 .tmp 失败: %s %s", tmp, e)

    def is_running(self) -> bool:
        """返回当前是否有批次正在运行。"""
        return self._running

    def get_state_machine(self) -> StateMachine:
        """获取当前批次的状态机。

        Raises:
            RuntimeError: 尚未提交批次。
        """
        if self._state_machine is None:
            raise RuntimeError("尚未提交批次")
        return self._state_machine

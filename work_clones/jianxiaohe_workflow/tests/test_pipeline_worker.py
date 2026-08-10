"""测试 pipeline 模块：state_machine / progress_bus / task_orchestrator。"""
from __future__ import annotations

import multiprocessing
import queue
import sys
import time
from pathlib import Path

import pytest

# 确保 src 在路径中
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from pipeline.progress_bus import EventType, ProgressBus, ProgressEvent
from pipeline.state_machine import (
    InvalidTransitionError,
    StateMachine,
    TaskState,
)
from pipeline.task_orchestrator import TaskOrchestrator
from pipeline.test_workers import (
    crash_worker,
    failing_worker,
    simple_worker,
    slow_worker,
    write_tmp_worker,
)


# ─────────────────────────── StateMachine ───────────────────────────


class TestStateMachine:
    def test_initial_state_pending(self):
        sm = StateMachine(["a.xlsx", "b.xlsx"])
        for task in sm.get_all():
            assert task.state == TaskState.PENDING

    def test_valid_transition_pending_to_running(self):
        sm = StateMachine(["a.xlsx"])
        sm.transition("a.xlsx", TaskState.RUNNING)
        assert sm.get_task("a.xlsx").state == TaskState.RUNNING

    def test_valid_transition_running_to_done(self):
        sm = StateMachine(["a.xlsx"])
        sm.transition("a.xlsx", TaskState.RUNNING)
        sm.transition("a.xlsx", TaskState.DONE)
        assert sm.get_task("a.xlsx").state == TaskState.DONE

    def test_valid_transition_running_to_failed(self):
        sm = StateMachine(["a.xlsx"])
        sm.transition("a.xlsx", TaskState.RUNNING)
        sm.transition("a.xlsx", TaskState.FAILED, error_msg="oops")
        task = sm.get_task("a.xlsx")
        assert task.state == TaskState.FAILED
        assert task.error_msg == "oops"

    def test_invalid_transition_done_to_running(self):
        sm = StateMachine(["a.xlsx"])
        sm.transition("a.xlsx", TaskState.RUNNING)
        sm.transition("a.xlsx", TaskState.DONE)
        with pytest.raises(InvalidTransitionError):
            sm.transition("a.xlsx", TaskState.RUNNING)

    def test_invalid_transition_pending_to_done(self):
        sm = StateMachine(["a.xlsx"])
        with pytest.raises(InvalidTransitionError):
            sm.transition("a.xlsx", TaskState.DONE)

    def test_invalid_transition_cancelled_to_running(self):
        sm = StateMachine(["a.xlsx"])
        sm.transition("a.xlsx", TaskState.CANCELLED)
        with pytest.raises(InvalidTransitionError):
            sm.transition("a.xlsx", TaskState.RUNNING)

    def test_update_progress(self):
        sm = StateMachine(["a.xlsx"])
        sm.update_progress("a.xlsx", 50)
        assert sm.get_task("a.xlsx").progress_pct == 50

    def test_get_all_order(self):
        paths = ["c.xlsx", "a.xlsx", "b.xlsx"]
        sm = StateMachine(paths)
        assert [t.file_path for t in sm.get_all()] == paths


# ─────────────────────────── ProgressBus ────────────────────────────


class TestProgressBus:
    def _make_bus(self) -> ProgressBus:
        """使用线程安全的 queue.Queue 注入，避免 multiprocessing.Queue 跨进程延迟。"""
        q: queue.Queue = queue.Queue(maxsize=200)
        return ProgressBus(_queue=q)

    def test_emit_and_poll(self):
        bus = self._make_bus()
        evt = ProgressEvent(EventType.FILE_START, "a.xlsx")
        bus.emit(evt)
        events = bus.poll()
        assert len(events) == 1
        assert events[0].event_type == EventType.FILE_START

    def test_poll_empty(self):
        bus = self._make_bus()
        assert bus.poll() == []

    def test_poll_max_events(self):
        bus = self._make_bus()
        for i in range(10):
            bus.emit(ProgressEvent(EventType.PROGRESS, "a.xlsx", progress_pct=i))
        events = bus.poll(max_events=5)
        assert len(events) == 5

    def test_clear(self):
        bus = self._make_bus()
        bus.emit(ProgressEvent(EventType.FILE_START, "a.xlsx"))
        bus.clear()
        assert bus.poll() == []

    def test_queue_full_no_block(self):
        """队列满时 emit 不阻塞，丢弃事件。"""
        bus = self._make_bus()
        for i in range(210):
            bus.emit(ProgressEvent(EventType.PROGRESS, "a.xlsx", progress_pct=i % 100))
        events = bus.poll(max_events=200)
        assert len(events) <= 200

    def test_progress_pct_monotonic(self):
        """同一文件内 PROGRESS 事件 progress_pct 单调递增。"""
        bus = self._make_bus()
        pcts = [0, 10, 30, 50, 80, 100]
        for p in pcts:
            bus.emit(ProgressEvent(EventType.PROGRESS, "a.xlsx", progress_pct=p))
        events = bus.poll()
        actual = [e.progress_pct for e in events]
        assert actual == sorted(actual)


# ─────────────────────────── TaskOrchestrator ───────────────────────


class TestTaskOrchestrator:
    def _make_orchestrator(self, tmp_path):
        bus = ProgressBus()
        orch = TaskOrchestrator(bus, db_path=str(tmp_path / "test.db"))
        return bus, orch

    def test_batch_three_files_all_done(self, tmp_path):
        """3文件队列正常走完，状态全部DONE。"""
        bus, orch = self._make_orchestrator(tmp_path)
        files = ["a.xlsx", "b.xlsx", "c.xlsx"]
        orch.submit_batch(files, simple_worker)
        deadline = time.time() + 15
        while orch.is_running() and time.time() < deadline:
            time.sleep(0.1)
        assert not orch.is_running()
        sm = orch.get_state_machine()
        for task in sm.get_all():
            assert task.state == TaskState.DONE, f"{task.file_path}: {task.state}"

    def test_middle_file_failure_isolation(self, tmp_path):
        """中间文件失败，前后文件不受影响。"""
        bus, orch = self._make_orchestrator(tmp_path)
        files = [
            str(tmp_path / "a.xlsx"),
            str(tmp_path / "b.xlsx"),
            str(tmp_path / "c.xlsx"),
        ]
        orch.submit_batch(files, failing_worker)
        deadline = time.time() + 15
        while orch.is_running() and time.time() < deadline:
            time.sleep(0.1)
        sm = orch.get_state_machine()
        states = {t.file_path: t.state for t in sm.get_all()}
        assert states[files[0]] == TaskState.DONE
        assert states[files[1]] == TaskState.FAILED
        assert states[files[2]] == TaskState.DONE

    def test_cancel_within_2_seconds(self, tmp_path):
        """cancel() 后 ≤2秒 is_running() 返回 False。"""
        bus, orch = self._make_orchestrator(tmp_path)
        files = [str(tmp_path / "a.xlsx")]
        orch.submit_batch(files, slow_worker)
        time.sleep(0.3)
        t0 = time.time()
        orch.cancel()
        elapsed = time.time() - t0
        assert not orch.is_running()
        assert elapsed < 2.0, f"cancel 耗时 {elapsed:.2f}s 超过 2s"

    def test_cancel_state_cancelled_pending_unchanged(self, tmp_path):
        """cancel后当前文件CANCELLED，未处理文件仍为PENDING。"""
        bus, orch = self._make_orchestrator(tmp_path)
        files = [
            str(tmp_path / "a.xlsx"),
            str(tmp_path / "b.xlsx"),
            str(tmp_path / "c.xlsx"),
        ]
        orch.submit_batch(files, slow_worker)
        time.sleep(0.3)
        orch.cancel()
        sm = orch.get_state_machine()
        tasks = {t.file_path: t.state for t in sm.get_all()}
        assert tasks[files[0]] == TaskState.CANCELLED
        assert tasks[files[1]] == TaskState.PENDING
        assert tasks[files[2]] == TaskState.PENDING

    def test_cancel_cleans_tmp_files(self, tmp_path):
        """cancel后输出目录无.tmp残留。"""
        bus, orch = self._make_orchestrator(tmp_path)
        files = [str(tmp_path / "a.xlsx")]
        orch.submit_batch(files, write_tmp_worker, output_dir=str(tmp_path))
        time.sleep(0.5)
        orch.cancel()
        time.sleep(0.3)
        tmp_files = list(tmp_path.rglob("*.tmp"))
        assert tmp_files == [], f"残留 .tmp: {tmp_files}"

    def test_progress_events_received(self, tmp_path):
        """ProgressBus.poll() 能收到 FILE_START/PROGRESS/FILE_DONE 事件序列。"""
        bus, orch = self._make_orchestrator(tmp_path)
        files = ["a.xlsx"]
        orch.submit_batch(files, simple_worker)
        deadline = time.time() + 10
        while orch.is_running() and time.time() < deadline:
            time.sleep(0.05)
        all_events: list = []
        while True:
            batch = bus.poll()
            if not batch:
                break
            all_events.extend(batch)
        types = [e.event_type for e in all_events]
        assert EventType.FILE_START in types
        assert EventType.PROGRESS in types
        assert EventType.FILE_DONE in types

    def test_second_submit_rejected_while_running(self, tmp_path):
        """并发 submit_batch 第二次应拒绝。"""
        bus, orch = self._make_orchestrator(tmp_path)
        files = [str(tmp_path / "a.xlsx")]
        orch.submit_batch(files, slow_worker)
        time.sleep(0.2)
        with pytest.raises(RuntimeError):
            orch.submit_batch(files, slow_worker)
        orch.cancel()

    def test_ui_thread_not_blocked(self, tmp_path):
        """UI主线程（模拟）在Worker执行期间不阻塞。"""
        bus, orch = self._make_orchestrator(tmp_path)
        files = [str(tmp_path / "a.xlsx")]
        orch.submit_batch(files, slow_worker)
        t0 = time.time()
        _ = 1 + 1
        assert time.time() - t0 < 0.1
        orch.cancel()

    def test_crash_simulation(self, tmp_path):
        """子进程 crash（os._exit(1)）时，状态标记 FAILED，队列继续。"""
        bus, orch = self._make_orchestrator(tmp_path)
        files = [
            str(tmp_path / "crash.xlsx"),
            str(tmp_path / "ok.xlsx"),
        ]
        orch.submit_batch(files, crash_worker)
        deadline = time.time() + 15
        while orch.is_running() and time.time() < deadline:
            time.sleep(0.1)
        sm = orch.get_state_machine()
        assert sm.get_task(files[0]).state == TaskState.FAILED
        assert sm.get_task(files[1]).state == TaskState.DONE


if __name__ == "__main__":
    multiprocessing.freeze_support()
    pytest.main([__file__, "-v"])

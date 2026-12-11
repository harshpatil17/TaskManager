from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

from taskmanager.data.adb_telemetry import AdbAndroidTelemetry
from taskmanager.data.demo_telemetry import AndroidDemoTelemetry
from taskmanager.data.storage import JsonPreferencesStore, SqliteStorage
from taskmanager.data.win32_telemetry import Win32Telemetry
from taskmanager.domain.evaluator import AutoTerminationEvaluator
from taskmanager.domain.models import (
    AutoTerminateRule,
    MonitorPreferences,
    ProcessInfo,
    RuleConditionType,
    SortOption,
    SystemSnapshot,
    TelemetrySourceMode,
    TerminationLogEntry,
    TerminationResult,
    now_millis,
)


class ProcessMonitorService:
    """Coordinates live CPU sampling, automatic process termination, and rules/logs."""

    def __init__(
        self,
        storage: SqliteStorage,
        preferences_store: JsonPreferencesStore,
        win32_telemetry: Win32Telemetry | None = None,
        demo_telemetry: AndroidDemoTelemetry | None = None,
        adb_telemetry: AdbAndroidTelemetry | None = None,
        start_background_loop: bool = True,
    ) -> None:
        self._storage = storage
        self._prefs_store = preferences_store
        self._win32 = win32_telemetry or Win32Telemetry()
        self._demo = demo_telemetry or AndroidDemoTelemetry()
        self._adb = adb_telemetry or AdbAndroidTelemetry()

        self._lock = threading.Lock()
        self._preferences: MonitorPreferences = self._prefs_store.load()
        self._latest_snapshot: SystemSnapshot | None = None
        self._cpu_history: list[float] = []
        self._spawned_workers: list[subprocess.Popen] = []
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        # Take an initial baseline sample immediately
        self.sample_once()

        if start_background_loop:
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            interval = max(1, self._preferences.refresh_interval_seconds)
            self._stop_event.wait(interval)
            if self._stop_event.is_set():
                break
            self.sample_once()

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self.stop_test_workers()

    @property
    def preferences(self) -> MonitorPreferences:
        with self._lock:
            return self._preferences

    @property
    def latest_snapshot(self) -> SystemSnapshot | None:
        with self._lock:
            return self._latest_snapshot

    @property
    def cpu_history(self) -> list[float]:
        with self._lock:
            return list(self._cpu_history)

    def sample_once(self) -> SystemSnapshot:
        with self._lock:
            mode = self._preferences.source_mode
            auto_active = self._preferences.auto_termination_active

        snapshot = self._sample_by_mode(mode)
        current_ms = now_millis()

        if auto_active:
            enabled_rules = self._storage.get_enabled_rules()
            decisions = AutoTerminationEvaluator.evaluate(
                rules=enabled_rules,
                processes=snapshot.processes,
                now_millis=current_ms,
            )
            terminated_pids: set[int] = set()
            for decision in decisions:
                result = self._execute_terminate(mode, decision.process, decision.reason)
                self._storage.record_rule_triggered(decision.rule.id, current_ms)
                self._storage.append_log(
                    TerminationLogEntry(
                        process_name=decision.process.process_name,
                        display_name=decision.process.display_name,
                        pid=decision.process.pid,
                        reason=decision.reason,
                        cpu_at_termination=decision.process.cpu_percent,
                        succeeded=result.succeeded,
                        detail=result.message,
                        is_automatic=True,
                        timestamp_millis=current_ms,
                    )
                )
                if result.succeeded:
                    terminated_pids.add(decision.process.pid)
            if terminated_pids:
                removed_cpu = sum(
                    p.cpu_percent for p in snapshot.processes if p.pid in terminated_pids
                )
                remaining = [p for p in snapshot.processes if p.pid not in terminated_pids]
                snapshot = SystemSnapshot(
                    source_mode=snapshot.source_mode,
                    total_cpu_percent=max(0.0, snapshot.total_cpu_percent - removed_cpu),
                    core_count=snapshot.core_count,
                    used_ram_mb=snapshot.used_ram_mb,
                    total_ram_mb=snapshot.total_ram_mb,
                    processes=remaining,
                    status_note=snapshot.status_note,
                    timestamp_millis=snapshot.timestamp_millis,
                )

        with self._lock:
            self._latest_snapshot = snapshot
            self._cpu_history = (self._cpu_history + [round(snapshot.total_cpu_percent, 1)])[-30:]

        return snapshot

    def _sample_by_mode(self, mode: TelemetrySourceMode) -> SystemSnapshot:
        if mode == TelemetrySourceMode.ANDROID_DEMO:
            return self._demo.sample()
        if mode == TelemetrySourceMode.ADB_ANDROID:
            return self._adb.sample()
        return self._win32.sample()

    def _execute_terminate(
        self,
        mode: TelemetrySourceMode,
        process: ProcessInfo,
        reason: str,
    ) -> TerminationResult:
        if mode == TelemetrySourceMode.ANDROID_DEMO:
            return self._demo.terminate(process, reason)
        if mode == TelemetrySourceMode.ADB_ANDROID:
            return self._adb.terminate(process, reason)
        return self._win32.terminate(process, reason)

    def terminate_by_pid(self, pid: int, reason: str = "Manual termination") -> TerminationResult:
        with self._lock:
            snapshot = self._latest_snapshot
            mode = self._preferences.source_mode

        target = next((p for p in (snapshot.processes if snapshot else []) if p.pid == pid), None)
        if target is None:
            return TerminationResult(
                process_name="",
                display_name=f"PID {pid}",
                pid=pid,
                succeeded=False,
                message=f"Process PID {pid} is no longer running.",
            )

        result = self._execute_terminate(mode, target, reason)
        self._storage.append_log(
            TerminationLogEntry(
                process_name=target.process_name,
                display_name=target.display_name,
                pid=target.pid,
                reason=reason,
                cpu_at_termination=target.cpu_percent,
                succeeded=result.succeeded,
                detail=result.message,
                is_automatic=False,
            )
        )
        self.sample_once()
        return result

    def spawn_cpu_test_worker(self) -> int | None:
        """Spawns a lightweight Python CPU worker subprocess so users can test live CPU% & auto-kill."""
        worker_code = (
            "import math, time; "
            "end = time.time() + 120; "
            "\nwhile time.time() < end:\n"
            "  for i in range(12000): math.sqrt(i)\n"
            "  time.sleep(0.01)"
        )
        try:
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.Popen(
                [sys.executable, "-c", worker_code],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
            )
            with self._lock:
                self._spawned_workers = [w for w in self._spawned_workers if w.poll() is None]
                self._spawned_workers.append(proc)
            self.sample_once()
            return proc.pid
        except OSError:
            return None

    def stop_test_workers(self) -> None:
        with self._lock:
            workers = list(self._spawned_workers)
            self._spawned_workers.clear()
        for proc in workers:
            if proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass

    def active_test_worker_pids(self) -> list[int]:
        with self._lock:
            self._spawned_workers = [w for w in self._spawned_workers if w.poll() is None]
            return [w.pid for w in self._spawned_workers]

    # Rules & logs & preferences
    def list_rules(self) -> list[AutoTerminateRule]:
        return self._storage.list_rules()

    def create_rule(
        self,
        *,
        target_process: str,
        display_name: str,
        condition_type: RuleConditionType,
        cpu_threshold_percent: float = 35.0,
        interval_minutes: int = 5,
    ) -> tuple[AutoTerminateRule | None, str | None]:
        cleaned = target_process.strip()
        if not cleaned:
            return None, "Please enter or choose a target process name."

        rule = AutoTerminateRule(
            target_process=cleaned,
            display_name=display_name.strip() or cleaned,
            condition_type=condition_type,
            cpu_threshold_percent=max(1.0, min(99.0, float(cpu_threshold_percent))),
            interval_minutes=max(1, min(120, int(interval_minutes))),
        )
        self._storage.save_rule(rule)
        return rule, None

    def set_rule_enabled(self, rule_id: str, enabled: bool) -> None:
        self._storage.set_rule_enabled(rule_id, enabled)

    def delete_rule(self, rule_id: str) -> None:
        self._storage.delete_rule(rule_id)

    def list_logs(self) -> list[TerminationLogEntry]:
        return self._storage.list_logs()

    def clear_logs(self) -> None:
        self._storage.clear_logs()

    def update_preferences(
        self,
        *,
        source_mode: TelemetrySourceMode | None = None,
        refresh_interval_seconds: int | None = None,
        show_protected_processes: bool | None = None,
        auto_termination_active: bool | None = None,
        dark_theme: bool | None = None,
    ) -> MonitorPreferences:
        with self._lock:
            cur = self._preferences
            updated = MonitorPreferences(
                source_mode=source_mode if source_mode is not None else cur.source_mode,
                refresh_interval_seconds=(
                    max(1, min(10, refresh_interval_seconds))
                    if refresh_interval_seconds is not None
                    else cur.refresh_interval_seconds
                ),
                show_protected_processes=(
                    show_protected_processes
                    if show_protected_processes is not None
                    else cur.show_protected_processes
                ),
                auto_termination_active=(
                    auto_termination_active
                    if auto_termination_active is not None
                    else cur.auto_termination_active
                ),
                dark_theme=dark_theme if dark_theme is not None else cur.dark_theme,
            )
            self._preferences = updated
        self._prefs_store.save(updated)
        if source_mode is not None:
            self.sample_once()
        return updated

    def filter_and_sort_processes(
        self,
        processes: list[ProcessInfo],
        *,
        query: str = "",
        sort_option: SortOption = SortOption.CPU_DESC,
        show_protected: bool = False,
    ) -> list[ProcessInfo]:
        q = query.strip().lower()
        filtered = [
            p
            for p in processes
            if (show_protected or not p.is_protected)
            and (
                not q
                or q in p.display_name.lower()
                or q in p.process_name.lower()
                or q in str(p.pid)
            )
        ]
        if sort_option == SortOption.MEMORY_DESC:
            return sorted(filtered, key=lambda p: (-p.memory_mb, -p.cpu_percent))
        if sort_option == SortOption.NAME_ASC:
            return sorted(filtered, key=lambda p: p.display_name.lower())
        return sorted(filtered, key=lambda p: (-p.cpu_percent, -p.memory_mb))

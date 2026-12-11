from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import subprocess
import sys

from taskmanager.domain.cpu_math import CpuMath
from taskmanager.domain.models import (
    ProcessImportance,
    ProcessInfo,
    SystemSnapshot,
    TelemetrySourceMode,
    TerminationResult,
)

PROTECTED_WINDOWS_PROCESSES = {
    "system",
    "system idle process",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "winlogon.exe",
    "dwm.exe",
    "memory compression",
}


if sys.platform.startswith("win"):
    _TH32CS_SNAPPROCESS = 0x00000002
    _PROCESS_TERMINATE = 0x0001
    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _PROCESS_VM_READ = 0x0010
    _INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class _PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    class _MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_uint64),
            ("ullAvailPhys", ctypes.c_uint64),
            ("ullTotalPageFile", ctypes.c_uint64),
            ("ullAvailPageFile", ctypes.c_uint64),
            ("ullTotalVirtual", ctypes.c_uint64),
            ("ullAvailVirtual", ctypes.c_uint64),
            ("ullAvailExtendedVirtual", ctypes.c_uint64),
        ]

    class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]


def _filetime_to_int(ft: wintypes.FILETIME) -> int:
    return (ft.dwHighDateTime << 32) | ft.dwLowDateTime


class Win32Telemetry:
    """Zero-dependency Windows Win32 API process, CPU%, and memory sampler."""

    def __init__(self) -> None:
        self._prev_sys_total: int | None = None
        self._prev_sys_idle: int | None = None
        self._prev_proc_ticks: dict[int, int] = {}
        self._self_pid = os.getpid()

    def sample(self) -> SystemSnapshot:
        if not sys.platform.startswith("win"):
            return SystemSnapshot(
                source_mode=TelemetrySourceMode.WINDOWS_LIVE,
                total_cpu_percent=0.0,
                core_count=os.cpu_count() or 1,
                used_ram_mb=0,
                total_ram_mb=0,
                processes=[],
                status_note="Live PC Win32 telemetry is only available on Windows.",
            )

        k32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi

        # 1. System CPU times
        ft_idle = wintypes.FILETIME()
        ft_kernel = wintypes.FILETIME()
        ft_user = wintypes.FILETIME()
        sys_total = 0
        sys_idle = 0
        if k32.GetSystemTimes(ctypes.byref(ft_idle), ctypes.byref(ft_kernel), ctypes.byref(ft_user)):
            sys_idle = _filetime_to_int(ft_idle)
            # In Win32 GetSystemTimes, kernel time includes idle time
            sys_total = _filetime_to_int(ft_kernel) + _filetime_to_int(ft_user)

        total_cpu = 0.0
        if self._prev_sys_total is not None and self._prev_sys_idle is not None:
            total_cpu = CpuMath.system_cpu_percent(
                self._prev_sys_total,
                self._prev_sys_idle,
                sys_total,
                sys_idle,
            )

        # 2. System Memory
        mem = _MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        total_ram_mb = 0
        used_ram_mb = 0
        if k32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            total_ram_mb = int(mem.ullTotalPhys // (1024 * 1024))
            avail_ram_mb = int(mem.ullAvailPhys // (1024 * 1024))
            used_ram_mb = max(0, total_ram_mb - avail_ram_mb)

        # 3. Enumerate processes
        processes: list[ProcessInfo] = []
        seen_pids: set[int] = set()
        snap = k32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
        if snap != _INVALID_HANDLE_VALUE:
            try:
                entry = _PROCESSENTRY32W()
                entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
                has_more = k32.Process32FirstW(snap, ctypes.byref(entry))
                while has_more:
                    pid = int(entry.th32ProcessID)
                    if pid != 0:
                        seen_pids.add(pid)
                        exe_name = str(entry.szExeFile)
                        threads = int(entry.cntThreads)
                        proc_cpu, mem_mb, access_ok = self._read_process_metrics(
                            k32,
                            psapi,
                            pid,
                            sys_total,
                        )
                        is_self = pid == self._self_pid
                        is_protected = (
                            is_self
                            or exe_name.lower() in PROTECTED_WINDOWS_PROCESSES
                            or not access_ok
                        )
                        importance = (
                            ProcessImportance.FOREGROUND
                            if is_self
                            else (
                                ProcessImportance.SYSTEM
                                if is_protected
                                else (
                                    ProcessImportance.ACTIVE
                                    if hasattr(ProcessImportance, "ACTIVE")
                                    else (
                                        ProcessImportance.FOREGROUND
                                        if proc_cpu >= 5.0
                                        else ProcessImportance.BACKGROUND
                                    )
                                )
                            )
                        )
                        processes.append(
                            ProcessInfo(
                                pid=pid,
                                process_name=exe_name,
                                display_name=f"{exe_name} (Self)" if is_self else exe_name,
                                cpu_percent=proc_cpu,
                                memory_mb=mem_mb,
                                importance=importance,
                                is_protected=is_protected,
                                is_self=is_self,
                                thread_count=threads,
                                source_tag="Win32",
                            )
                        )
                    has_more = k32.Process32NextW(snap, ctypes.byref(entry))
            finally:
                k32.CloseHandle(snap)

        # Prune exited PIDs from previous ticks map
        for stale_pid in [p for p in self._prev_proc_ticks if p not in seen_pids]:
            del self._prev_proc_ticks[stale_pid]

        self._prev_sys_total = sys_total
        self._prev_sys_idle = sys_idle

        return SystemSnapshot(
            source_mode=TelemetrySourceMode.WINDOWS_LIVE,
            total_cpu_percent=total_cpu,
            core_count=os.cpu_count() or 1,
            used_ram_mb=used_ram_mb,
            total_ram_mb=total_ram_mb,
            processes=processes,
            status_note="Sampling live Windows processes via Win32 GetSystemTimes & GetProcessTimes.",
        )

    def _read_process_metrics(
        self,
        k32: ctypes.WinDLL,
        psapi: ctypes.WinDLL,
        pid: int,
        curr_sys_total: int,
    ) -> tuple[float, float, bool]:
        handle = k32.OpenProcess(
            _PROCESS_QUERY_LIMITED_INFORMATION | _PROCESS_VM_READ,
            False,
            pid,
        )
        if not handle:
            handle = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return 0.0, 0.0, False

        try:
            ft_create = wintypes.FILETIME()
            ft_exit = wintypes.FILETIME()
            ft_kernel = wintypes.FILETIME()
            ft_user = wintypes.FILETIME()

            cpu_percent = 0.0
            if k32.GetProcessTimes(
                handle,
                ctypes.byref(ft_create),
                ctypes.byref(ft_exit),
                ctypes.byref(ft_kernel),
                ctypes.byref(ft_user),
            ):
                proc_ticks = _filetime_to_int(ft_kernel) + _filetime_to_int(ft_user)
                prev_proc = self._prev_proc_ticks.get(pid)
                self._prev_proc_ticks[pid] = proc_ticks
                if prev_proc is not None and self._prev_sys_total is not None:
                    cpu_percent = CpuMath.process_cpu_percent(
                        prev_proc,
                        proc_ticks,
                        self._prev_sys_total,
                        curr_sys_total,
                    )

            mem_mb = 0.0
            counters = _PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
            if psapi.GetProcessMemoryInfo(
                handle,
                ctypes.byref(counters),
                counters.cb,
            ):
                mem_mb = counters.WorkingSetSize / (1024.0 * 1024.0)

            return cpu_percent, mem_mb, True
        finally:
            k32.CloseHandle(handle)

    def terminate(self, process: ProcessInfo, reason: str) -> TerminationResult:
        if process.is_self:
            return TerminationResult(
                process_name=process.process_name,
                display_name=process.display_name,
                pid=process.pid,
                succeeded=False,
                message="Cannot terminate Task Manager itself.",
            )
        if process.is_protected or process.process_name.lower() in PROTECTED_WINDOWS_PROCESSES:
            return TerminationResult(
                process_name=process.process_name,
                display_name=process.display_name,
                pid=process.pid,
                succeeded=False,
                message=f"Protected OS process ({process.process_name}) cannot be terminated.",
            )
        if not sys.platform.startswith("win"):
            return TerminationResult(
                process_name=process.process_name,
                display_name=process.display_name,
                pid=process.pid,
                succeeded=False,
                message="Win32 termination unavailable on this platform.",
            )

        k32 = ctypes.windll.kernel32
        handle = k32.OpenProcess(_PROCESS_TERMINATE, False, process.pid)
        if handle:
            try:
                if k32.TerminateProcess(handle, 1):
                    return TerminationResult(
                        process_name=process.process_name,
                        display_name=process.display_name,
                        pid=process.pid,
                        succeeded=True,
                        message=f"Terminated {process.display_name} (PID {process.pid}): {reason}",
                    )
            finally:
                k32.CloseHandle(handle)

        # Fallback to taskkill /PID
        try:
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/F"],
                capture_output=True,
                text=True,
                timeout=4,
                creationflags=creation_flags,
            )
            if proc.returncode == 0:
                return TerminationResult(
                    process_name=process.process_name,
                    display_name=process.display_name,
                    pid=process.pid,
                    succeeded=True,
                    message=f"Terminated {process.display_name} via taskkill: {reason}",
                )
            detail = (proc.stderr or proc.stdout).strip() or "Access denied."
            return TerminationResult(
                process_name=process.process_name,
                display_name=process.display_name,
                pid=process.pid,
                succeeded=False,
                message=f"Could not terminate {process.display_name}: {detail}",
            )
        except OSError as exc:
            return TerminationResult(
                process_name=process.process_name,
                display_name=process.display_name,
                pid=process.pid,
                succeeded=False,
                message=str(exc),
            )

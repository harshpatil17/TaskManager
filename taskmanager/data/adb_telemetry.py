from __future__ import annotations

import shutil
import subprocess

from taskmanager.domain.cpu_math import parse_adb_top_output
from taskmanager.domain.models import (
    ProcessInfo,
    SystemSnapshot,
    TelemetrySourceMode,
    TerminationResult,
)


class AdbAndroidTelemetry:
    """Connects to an Android device/emulator over ADB when available."""

    def is_adb_available(self) -> bool:
        return shutil.which("adb") is not None

    def sample(self) -> SystemSnapshot:
        adb_bin = shutil.which("adb")
        if adb_bin is None:
            return SystemSnapshot(
                source_mode=TelemetrySourceMode.ADB_ANDROID,
                total_cpu_percent=0.0,
                core_count=8,
                used_ram_mb=0,
                total_ram_mb=0,
                processes=[],
                status_note=(
                    "ADB not found in PATH. Install Android Platform Tools and connect a device "
                    "with USB debugging, or switch to 'Live PC' or 'Android Demo'."
                ),
            )

        try:
            devices_proc = subprocess.run(
                [adb_bin, "devices"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            device_lines = [
                line.strip()
                for line in devices_proc.stdout.splitlines()[1:]
                if line.strip() and "\tdevice" in line
            ]
            if not device_lines:
                return SystemSnapshot(
                    source_mode=TelemetrySourceMode.ADB_ANDROID,
                    total_cpu_percent=0.0,
                    core_count=8,
                    used_ram_mb=0,
                    total_ram_mb=0,
                    processes=[],
                    status_note="ADB found, but no Android device/emulator is connected.",
                )

            cores_proc = subprocess.run(
                [adb_bin, "shell", "nproc"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            try:
                core_count = max(1, int(cores_proc.stdout.strip()))
            except ValueError:
                core_count = 8

            top_proc = subprocess.run(
                [adb_bin, "shell", "top", "-b", "-n", "1"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            processes = parse_adb_top_output(top_proc.stdout, core_count=core_count)
            total_cpu = min(100.0, sum(p.cpu_percent for p in processes))

            mem_proc = subprocess.run(
                [adb_bin, "shell", "cat", "/proc/meminfo"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            total_ram_mb, used_ram_mb = _parse_android_meminfo(mem_proc.stdout)

            return SystemSnapshot(
                source_mode=TelemetrySourceMode.ADB_ANDROID,
                total_cpu_percent=total_cpu,
                core_count=core_count,
                used_ram_mb=used_ram_mb,
                total_ram_mb=total_ram_mb,
                processes=processes,
                status_note=f"Connected to Android device ({device_lines[0].split()[0]}).",
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return SystemSnapshot(
                source_mode=TelemetrySourceMode.ADB_ANDROID,
                total_cpu_percent=0.0,
                core_count=8,
                used_ram_mb=0,
                total_ram_mb=0,
                processes=[],
                status_note=f"ADB error: {exc}",
            )

    def terminate(self, process: ProcessInfo, reason: str) -> TerminationResult:
        adb_bin = shutil.which("adb")
        if adb_bin is None:
            return TerminationResult(
                process_name=process.process_name,
                display_name=process.display_name,
                pid=process.pid,
                succeeded=False,
                message="ADB not found in PATH.",
            )

        try:
            # Prefer am force-stop for Android package names, fallback to kill <pid>
            cmd = (
                [adb_bin, "shell", "am", "force-stop", process.process_name]
                if "." in process.process_name and not process.process_name.startswith("/")
                else [adb_bin, "shell", "kill", "-9", str(process.pid)]
            )
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=4)
            if res.returncode == 0:
                return TerminationResult(
                    process_name=process.process_name,
                    display_name=process.display_name,
                    pid=process.pid,
                    succeeded=True,
                    message=f"Force-stopped {process.display_name} via ADB: {reason}",
                )
            return TerminationResult(
                process_name=process.process_name,
                display_name=process.display_name,
                pid=process.pid,
                succeeded=False,
                message=(res.stderr or res.stdout).strip() or "ADB termination failed.",
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return TerminationResult(
                process_name=process.process_name,
                display_name=process.display_name,
                pid=process.pid,
                succeeded=False,
                message=str(exc),
            )


def _parse_android_meminfo(content: str) -> tuple[int, int]:
    total_kb = 0
    avail_kb = 0
    for line in content.splitlines():
        if line.startswith("MemTotal:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                total_kb = int(parts[1])
        elif line.startswith("MemAvailable:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                avail_kb = int(parts[1])
    total_mb = total_kb // 1024
    used_mb = max(0, (total_kb - avail_kb) // 1024)
    return total_mb, used_mb

from __future__ import annotations

from dataclasses import dataclass
import math
import time

from taskmanager.domain.models import (
    ProcessImportance,
    ProcessInfo,
    SystemSnapshot,
    TelemetrySourceMode,
    TerminationResult,
)


@dataclass(frozen=True)
class _SimApp:
    pid: int
    package_name: str
    display_name: str
    base_cpu: float
    amplitude: float
    memory_mb: float
    importance: ProcessImportance
    is_protected: bool
    phase: float


class AndroidDemoTelemetry:
    """Simulates realistic Android app processes and CPU spikes for testing."""

    _APPS = [
        _SimApp(2104, "com.render.craftgame", "RenderCraft 3D", 20.0, 28.0, 412.0, ProcessImportance.BACKGROUND, False, 0.0),
        _SimApp(1842, "com.video.streambox", "StreamBox HD", 13.0, 25.0, 268.0, ProcessImportance.SERVICE, False, 1.3),
        _SimApp(1620, "com.social.feedapp", "SocialFeed", 8.0, 16.0, 196.0, ProcessImportance.BACKGROUND, False, 2.2),
        _SimApp(1490, "com.maps.navigator", "MapPulse GPS", 10.0, 18.0, 174.0, ProcessImportance.SERVICE, False, 3.0),
        _SimApp(1312, "com.browser.webtabs", "WebTabs Browser", 7.0, 15.0, 232.0, ProcessImportance.CACHED, False, 4.1),
        _SimApp(1198, "com.music.offlinetunes", "OfflineTunes", 4.0, 4.5, 92.0, ProcessImportance.SERVICE, False, 5.0),
        _SimApp(840, "com.android.systemui", "System UI", 4.5, 3.5, 148.0, ProcessImportance.SYSTEM, True, 0.6),
    ]

    def __init__(self) -> None:
        self._tick = 0
        self._terminated_until: dict[str, float] = {}

    def sample(self) -> SystemSnapshot:
        self._tick += 1
        now = time.time()
        t = self._tick * 0.65
        processes: list[ProcessInfo] = []

        for app in self._APPS:
            until = self._terminated_until.get(app.package_name)
            if until is not None:
                if now < until:
                    continue
                del self._terminated_until[app.package_name]

            wave = (math.sin(t + app.phase) + 1.0) / 2.0
            cpu = max(0.5, min(95.0, app.base_cpu + app.amplitude * wave))
            mem = max(24.0, app.memory_mb + math.sin(t * 0.4 + app.phase) * 8.0)
            processes.append(
                ProcessInfo(
                    pid=app.pid,
                    process_name=app.package_name,
                    display_name=app.display_name,
                    cpu_percent=cpu,
                    memory_mb=mem,
                    importance=app.importance,
                    is_protected=app.is_protected,
                    is_self=False,
                    thread_count=8,
                    source_tag="Android Demo",
                )
            )

        total_cpu = min(100.0, sum(p.cpu_percent for p in processes))
        used_ram = int(sum(p.memory_mb for p in processes) + 2100)
        return SystemSnapshot(
            source_mode=TelemetrySourceMode.ANDROID_DEMO,
            total_cpu_percent=total_cpu,
            core_count=8,
            used_ram_mb=used_ram,
            total_ram_mb=8192,
            processes=processes,
            status_note="Simulating Android process CPU utilization & automatic rule termination.",
        )

    def terminate(self, process: ProcessInfo, reason: str) -> TerminationResult:
        if process.is_protected:
            return TerminationResult(
                process_name=process.process_name,
                display_name=process.display_name,
                pid=process.pid,
                succeeded=False,
                message=f"System process {process.display_name} is protected.",
            )
        self._terminated_until[process.process_name] = time.time() + 40.0
        return TerminationResult(
            process_name=process.process_name,
            display_name=process.display_name,
            pid=process.pid,
            succeeded=True,
            message=f"Terminated {process.display_name} (PID {process.pid}): {reason}",
        )

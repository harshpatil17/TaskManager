from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import uuid


class TelemetrySourceMode(str, Enum):
    WINDOWS_LIVE = "WINDOWS_LIVE"
    ANDROID_DEMO = "ANDROID_DEMO"
    ADB_ANDROID = "ADB_ANDROID"

    @property
    def label(self) -> str:
        return {
            TelemetrySourceMode.WINDOWS_LIVE: "Live PC",
            TelemetrySourceMode.ANDROID_DEMO: "Android Demo",
            TelemetrySourceMode.ADB_ANDROID: "Android (ADB)",
        }[self]


class ProcessImportance(str, Enum):
    FOREGROUND = "FOREGROUND"
    VISIBLE = "VISIBLE"
    SERVICE = "SERVICE"
    BACKGROUND = "BACKGROUND"
    CACHED = "CACHED"
    SYSTEM = "SYSTEM"

    @property
    def label(self) -> str:
        return {
            ProcessImportance.FOREGROUND: "Foreground",
            ProcessImportance.VISIBLE: "Visible",
            ProcessImportance.SERVICE: "Service",
            ProcessImportance.BACKGROUND: "Background",
            ProcessImportance.CACHED: "Cached",
            ProcessImportance.SYSTEM: "System",
        }[self]


class SortOption(str, Enum):
    CPU_DESC = "CPU_DESC"
    MEMORY_DESC = "MEMORY_DESC"
    NAME_ASC = "NAME_ASC"


class RuleConditionType(str, Enum):
    CPU_THRESHOLD = "CPU_THRESHOLD"
    SCHEDULED_INTERVAL = "SCHEDULED_INTERVAL"
    BACKGROUND_IDLE = "BACKGROUND_IDLE"

    @property
    def label(self) -> str:
        return {
            RuleConditionType.CPU_THRESHOLD: "CPU exceeds limit",
            RuleConditionType.SCHEDULED_INTERVAL: "Periodic interval",
            RuleConditionType.BACKGROUND_IDLE: "Whenever in background",
        }[self]


def now_millis() -> int:
    return int(datetime.now().timestamp() * 1000)


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    process_name: str
    display_name: str
    cpu_percent: float
    memory_mb: float
    importance: ProcessImportance = ProcessImportance.BACKGROUND
    is_protected: bool = False
    is_self: bool = False
    thread_count: int = 1
    source_tag: str = "Live"


@dataclass(frozen=True)
class SystemSnapshot:
    source_mode: TelemetrySourceMode
    total_cpu_percent: float
    core_count: int
    used_ram_mb: int
    total_ram_mb: int
    processes: list[ProcessInfo]
    status_note: str = ""
    timestamp_millis: int = field(default_factory=now_millis)


@dataclass(frozen=True)
class AutoTerminateRule:
    target_process: str
    display_name: str
    condition_type: RuleConditionType
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    cpu_threshold_percent: float = 35.0
    interval_minutes: int = 5
    enabled: bool = True
    last_triggered_at_millis: int | None = None
    kill_count: int = 0
    created_at_millis: int = field(default_factory=now_millis)


@dataclass(frozen=True)
class TerminationLogEntry:
    process_name: str
    display_name: str
    pid: int
    reason: str
    cpu_at_termination: float
    succeeded: bool
    detail: str
    is_automatic: bool
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp_millis: int = field(default_factory=now_millis)


@dataclass(frozen=True)
class TerminationResult:
    process_name: str
    display_name: str
    pid: int
    succeeded: bool
    message: str


@dataclass(frozen=True)
class MonitorPreferences:
    source_mode: TelemetrySourceMode = TelemetrySourceMode.WINDOWS_LIVE
    refresh_interval_seconds: int = 2
    show_protected_processes: bool = False
    auto_termination_active: bool = True
    dark_theme: bool = True

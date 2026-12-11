from __future__ import annotations

from dataclasses import dataclass

from .models import ProcessImportance, ProcessInfo


@dataclass(frozen=True)
class SystemJiffies:
    total: int
    active: int


class CpuMath:
    @staticmethod
    def system_cpu_percent(
        prev_total: int,
        prev_idle: int,
        curr_total: int,
        curr_idle: int,
    ) -> float:
        delta_total = curr_total - prev_total
        if delta_total <= 0:
            return 0.0
        delta_idle = max(0, curr_idle - prev_idle)
        busy = max(0, delta_total - delta_idle)
        return max(0.0, min(100.0, (busy / delta_total) * 100.0))

    @staticmethod
    def process_cpu_percent(
        prev_proc_ticks: int,
        curr_proc_ticks: int,
        prev_total_ticks: int,
        curr_total_ticks: int,
    ) -> float:
        delta_total = curr_total_ticks - prev_total_ticks
        if delta_total <= 0:
            return 0.0
        delta_proc = max(0, curr_proc_ticks - prev_proc_ticks)
        return max(0.0, min(100.0, (delta_proc / delta_total) * 100.0))


def parse_proc_stat(content: str) -> SystemJiffies | None:
    for line in content.splitlines():
        if line.startswith("cpu "):
            parts = line.strip().split()[1:]
            if len(parts) < 4:
                return None
            try:
                vals = [int(x) for x in parts]
            except ValueError:
                return None
            total = sum(vals)
            idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
            return SystemJiffies(total=total, active=max(0, total - idle))
    return None


def parse_proc_pid_stat(content: str) -> int | None:
    close_idx = content.rfind(")")
    if close_idx == -1 or close_idx + 1 >= len(content):
        return None
    fields = content[close_idx + 1 :].strip().split()
    if len(fields) <= 12:
        return None
    try:
        return int(fields[11]) + int(fields[12])
    except ValueError:
        return None


def parse_adb_top_output(output: str, core_count: int = 8) -> list[ProcessInfo]:
    """Parses `adb shell top -b -n 1` output into ProcessInfo items."""
    processes: list[ProcessInfo] = []
    cores = max(1, core_count)
    header_seen = False

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("PID "):
            header_seen = True
            continue
        if not header_seen:
            continue

        parts = line.split()
        if len(parts) < 12:
            continue
        try:
            pid = int(parts[0])
        except ValueError:
            continue

        # Typical Android toybox top columns:
        # PID USER PR NI VIRT RES SHR S [%CPU] %MEM TIME+ ARGS...
        cpu_idx = -1
        for idx, token in enumerate(parts):
            if idx >= 7 and token.replace(".", "", 1).isdigit() and idx + 1 < len(parts):
                # Look for %CPU before %MEM and TIME+
                if ":" in parts[idx + 2]:
                    cpu_idx = idx
                    break
        if cpu_idx == -1:
            continue

        try:
            raw_cpu = float(parts[cpu_idx])
        except ValueError:
            raw_cpu = 0.0
        # Normalize Android multi-core %CPU (which can reach 100*cores) to 0..100%
        normalized_cpu = max(0.0, min(100.0, raw_cpu / cores))

        res_str = parts[5].upper()
        mem_mb = _parse_mem_mb(res_str)
        name = parts[-1]
        is_system = name.startswith("[") or name.startswith("/system") or name in {
            "init",
            "kthreadd",
            "system_server",
            "surfaceflinger",
            "zygote",
            "zygote64",
        }
        state_char = parts[7] if len(parts) > 7 else "S"
        importance = (
            ProcessImportance.FOREGROUND
            if state_char == "R"
            else (ProcessImportance.SYSTEM if is_system else ProcessImportance.BACKGROUND)
        )

        processes.append(
            ProcessInfo(
                pid=pid,
                process_name=name,
                display_name=name,
                cpu_percent=normalized_cpu,
                memory_mb=mem_mb,
                importance=importance,
                is_protected=is_system,
                is_self=False,
                source_tag="ADB",
            )
        )
    return processes


def _parse_mem_mb(token: str) -> float:
    try:
        if token.endswith("G"):
            return float(token[:-1]) * 1024.0
        if token.endswith("M"):
            return float(token[:-1])
        if token.endswith("K"):
            return float(token[:-1]) / 1024.0
        return float(token) / (1024.0 * 1024.0)
    except ValueError:
        return 0.0

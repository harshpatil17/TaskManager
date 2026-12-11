from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from typing import Iterator

from taskmanager.domain.models import (
    AutoTerminateRule,
    MonitorPreferences,
    RuleConditionType,
    TelemetrySourceMode,
    TerminationLogEntry,
)


def default_storage_dir() -> Path:
    return Path.home() / ".taskmanager_py"


class SqliteStorage:
    """Offline SQLite storage for auto-termination rules and termination history."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        if db_path is None:
            base = default_storage_dir()
            base.mkdir(parents=True, exist_ok=True)
            self.db_path = base / "taskmanager.db"
        else:
            self.db_path = Path(db_path)
            if str(self.db_path) != ":memory:":
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS auto_terminate_rules (
                    id TEXT PRIMARY KEY,
                    target_process TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    condition_type TEXT NOT NULL,
                    cpu_threshold_percent REAL NOT NULL,
                    interval_minutes INTEGER NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    last_triggered_at_millis INTEGER,
                    kill_count INTEGER NOT NULL DEFAULT 0,
                    created_at_millis INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS termination_logs (
                    id TEXT PRIMARY KEY,
                    process_name TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    pid INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    cpu_at_termination REAL NOT NULL,
                    succeeded INTEGER NOT NULL,
                    detail TEXT NOT NULL,
                    is_automatic INTEGER NOT NULL,
                    timestamp_millis INTEGER NOT NULL
                )
                """
            )

    def list_rules(self) -> list[AutoTerminateRule]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM auto_terminate_rules ORDER BY created_at_millis DESC"
            ).fetchall()
        return [self._row_to_rule(r) for r in rows]

    def get_enabled_rules(self) -> list[AutoTerminateRule]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM auto_terminate_rules WHERE enabled = 1"
            ).fetchall()
        return [self._row_to_rule(r) for r in rows]

    def save_rule(self, rule: AutoTerminateRule) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO auto_terminate_rules (
                    id, target_process, display_name, condition_type,
                    cpu_threshold_percent, interval_minutes, enabled,
                    last_triggered_at_millis, kill_count, created_at_millis
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    target_process = excluded.target_process,
                    display_name = excluded.display_name,
                    condition_type = excluded.condition_type,
                    cpu_threshold_percent = excluded.cpu_threshold_percent,
                    interval_minutes = excluded.interval_minutes,
                    enabled = excluded.enabled
                """,
                (
                    rule.id,
                    rule.target_process,
                    rule.display_name,
                    rule.condition_type.value,
                    rule.cpu_threshold_percent,
                    rule.interval_minutes,
                    1 if rule.enabled else 0,
                    rule.last_triggered_at_millis,
                    rule.kill_count,
                    rule.created_at_millis,
                ),
            )

    def set_rule_enabled(self, rule_id: str, enabled: bool) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE auto_terminate_rules SET enabled = ? WHERE id = ?",
                (1 if enabled else 0, rule_id),
            )

    def record_rule_triggered(self, rule_id: str, triggered_at_millis: int) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE auto_terminate_rules
                SET last_triggered_at_millis = ?,
                    kill_count = kill_count + 1
                WHERE id = ?
                """,
                (triggered_at_millis, rule_id),
            )

    def delete_rule(self, rule_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM auto_terminate_rules WHERE id = ?", (rule_id,))

    def append_log(self, entry: TerminationLogEntry) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO termination_logs (
                    id, process_name, display_name, pid, reason,
                    cpu_at_termination, succeeded, detail, is_automatic, timestamp_millis
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.id,
                    entry.process_name,
                    entry.display_name,
                    entry.pid,
                    entry.reason,
                    entry.cpu_at_termination,
                    1 if entry.succeeded else 0,
                    entry.detail,
                    1 if entry.is_automatic else 0,
                    entry.timestamp_millis,
                ),
            )

    def list_logs(self, limit: int = 200) -> list[TerminationLogEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM termination_logs ORDER BY timestamp_millis DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._row_to_log(r) for r in rows]

    def clear_logs(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM termination_logs")

    @staticmethod
    def _row_to_rule(row: sqlite3.Row) -> AutoTerminateRule:
        raw_cond = row["condition_type"]
        condition = (
            RuleConditionType(raw_cond)
            if raw_cond in RuleConditionType._value2member_map_
            else RuleConditionType.CPU_THRESHOLD
        )
        return AutoTerminateRule(
            id=row["id"],
            target_process=row["target_process"],
            display_name=row["display_name"],
            condition_type=condition,
            cpu_threshold_percent=float(row["cpu_threshold_percent"]),
            interval_minutes=int(row["interval_minutes"]),
            enabled=bool(row["enabled"]),
            last_triggered_at_millis=row["last_triggered_at_millis"],
            kill_count=int(row["kill_count"]),
            created_at_millis=int(row["created_at_millis"]),
        )

    @staticmethod
    def _row_to_log(row: sqlite3.Row) -> TerminationLogEntry:
        return TerminationLogEntry(
            id=row["id"],
            process_name=row["process_name"],
            display_name=row["display_name"],
            pid=int(row["pid"]),
            reason=row["reason"],
            cpu_at_termination=float(row["cpu_at_termination"]),
            succeeded=bool(row["succeeded"]),
            detail=row["detail"],
            is_automatic=bool(row["is_automatic"]),
            timestamp_millis=int(row["timestamp_millis"]),
        )


class JsonPreferencesStore:
    def __init__(self, file_path: Path | str | None = None) -> None:
        if file_path is None:
            base = default_storage_dir()
            base.mkdir(parents=True, exist_ok=True)
            self.file_path = base / "preferences.json"
        else:
            self.file_path = Path(file_path)
            self.file_path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> MonitorPreferences:
        if not self.file_path.exists():
            return MonitorPreferences()
        try:
            raw = json.loads(self.file_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return MonitorPreferences()

        raw_mode = raw.get("source_mode", TelemetrySourceMode.WINDOWS_LIVE.value)
        mode = (
            TelemetrySourceMode(raw_mode)
            if raw_mode in TelemetrySourceMode._value2member_map_
            else TelemetrySourceMode.WINDOWS_LIVE
        )
        refresh = raw.get("refresh_interval_seconds", 2)
        if not isinstance(refresh, int):
            refresh = 2
        return MonitorPreferences(
            source_mode=mode,
            refresh_interval_seconds=max(1, min(10, refresh)),
            show_protected_processes=bool(raw.get("show_protected_processes", False)),
            auto_termination_active=bool(raw.get("auto_termination_active", True)),
            dark_theme=bool(raw.get("dark_theme", True)),
        )

    def save(self, prefs: MonitorPreferences) -> None:
        payload = {
            "source_mode": prefs.source_mode.value,
            "refresh_interval_seconds": prefs.refresh_interval_seconds,
            "show_protected_processes": prefs.show_protected_processes,
            "auto_termination_active": prefs.auto_termination_active,
            "dark_theme": prefs.dark_theme,
        }
        tmp = self.file_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.file_path)

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse
import webbrowser

from taskmanager.data.storage import JsonPreferencesStore, SqliteStorage
from taskmanager.domain.models import (
    AutoTerminateRule,
    ProcessInfo,
    RuleConditionType,
    SortOption,
    TelemetrySourceMode,
    TerminationLogEntry,
)
from taskmanager.service.monitor_service import ProcessMonitorService

STATIC_DIR = Path(__file__).resolve().parent / "static"

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
}


def serialize_process(p: ProcessInfo) -> dict[str, Any]:
    return {
        "pid": p.pid,
        "process_name": p.process_name,
        "display_name": p.display_name,
        "cpu_percent": round(p.cpu_percent, 1),
        "memory_mb": round(p.memory_mb, 1),
        "importance": p.importance.value,
        "importance_label": p.importance.label,
        "is_protected": p.is_protected,
        "is_self": p.is_self,
        "thread_count": p.thread_count,
        "source_tag": p.source_tag,
    }


def serialize_rule(r: AutoTerminateRule) -> dict[str, Any]:
    return {
        "id": r.id,
        "target_process": r.target_process,
        "display_name": r.display_name,
        "condition_type": r.condition_type.value,
        "condition_label": r.condition_type.label,
        "cpu_threshold_percent": r.cpu_threshold_percent,
        "interval_minutes": r.interval_minutes,
        "enabled": r.enabled,
        "last_triggered_at_millis": r.last_triggered_at_millis,
        "kill_count": r.kill_count,
        "created_at_millis": r.created_at_millis,
    }


def serialize_log(entry: TerminationLogEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "process_name": entry.process_name,
        "display_name": entry.display_name,
        "pid": entry.pid,
        "reason": entry.reason,
        "cpu_at_termination": round(entry.cpu_at_termination, 1),
        "succeeded": entry.succeeded,
        "detail": entry.detail,
        "is_automatic": entry.is_automatic,
        "timestamp_millis": entry.timestamp_millis,
    }


class TaskManagerHttpServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        service: ProcessMonitorService,
    ) -> None:
        self.service = service
        super().__init__(server_address, TaskManagerRequestHandler)

    def build_state_payload(self, query_params: dict[str, list[str]]) -> dict[str, Any]:
        prefs = self.service.preferences
        snapshot = self.service.latest_snapshot or self.service.sample_once()

        query = query_params.get("query", [""])[0]
        raw_sort = query_params.get("sort", [SortOption.CPU_DESC.value])[0]
        sort_opt = (
            SortOption(raw_sort)
            if raw_sort in SortOption._value2member_map_
            else SortOption.CPU_DESC
        )

        visible = self.service.filter_and_sort_processes(
            snapshot.processes,
            query=query,
            sort_option=sort_opt,
            show_protected=prefs.show_protected_processes,
        )

        return {
            "preferences": {
                "source_mode": prefs.source_mode.value,
                "refresh_interval_seconds": prefs.refresh_interval_seconds,
                "show_protected_processes": prefs.show_protected_processes,
                "auto_termination_active": prefs.auto_termination_active,
                "dark_theme": prefs.dark_theme,
            },
            "system": {
                "source_mode": snapshot.source_mode.value,
                "source_label": snapshot.source_mode.label,
                "total_cpu_percent": round(snapshot.total_cpu_percent, 1),
                "core_count": snapshot.core_count,
                "used_ram_mb": snapshot.used_ram_mb,
                "total_ram_mb": snapshot.total_ram_mb,
                "total_process_count": len(snapshot.processes),
                "status_note": snapshot.status_note,
                "cpu_history": self.service.cpu_history,
                "active_test_worker_pids": self.service.active_test_worker_pids(),
            },
            "processes": [serialize_process(p) for p in visible],
            "rules": [serialize_rule(r) for r in self.service.list_rules()],
            "logs": [serialize_log(l) for l in self.service.list_logs()],
        }


class TaskManagerRequestHandler(BaseHTTPRequestHandler):
    server: TaskManagerHttpServer

    def log_message(self, format: str, *args: object) -> None:
        return

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        if path == "/api/state":
            self._send_json(HTTPStatus.OK, self.server.build_state_payload(params))
            return

        if path == "/api/refresh":
            self.server.service.sample_once()
            self._send_json(HTTPStatus.OK, self.server.build_state_payload(params))
            return

        rel = "index.html" if path == "/" else path.lstrip("/")
        target = (STATIC_DIR / rel).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return

        content_type = CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        if path.startswith("/api/processes/") and path.endswith("/terminate"):
            raw_pid = path[len("/api/processes/") : -len("/terminate")].strip("/")
            try:
                pid = int(raw_pid)
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid PID."})
                return
            result = self.server.service.terminate_by_pid(pid)
            self._send_json(
                HTTPStatus.OK,
                {
                    "result": {
                        "succeeded": result.succeeded,
                        "message": result.message,
                    },
                    "state": self.server.build_state_payload(params),
                },
            )
            return

        if path == "/api/rules":
            try:
                body = self._read_json_body()
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body."})
                return

            raw_cond = body.get("condition_type", RuleConditionType.CPU_THRESHOLD.value)
            cond = (
                RuleConditionType(raw_cond)
                if raw_cond in RuleConditionType._value2member_map_
                else RuleConditionType.CPU_THRESHOLD
            )
            try:
                cpu_limit = float(body.get("cpu_threshold_percent", 35.0))
            except (TypeError, ValueError):
                cpu_limit = 35.0
            try:
                interval_min = int(body.get("interval_minutes", 5))
            except (TypeError, ValueError):
                interval_min = 5

            rule, err = self.server.service.create_rule(
                target_process=str(body.get("target_process", "")),
                display_name=str(body.get("display_name", "")),
                condition_type=cond,
                cpu_threshold_percent=cpu_limit,
                interval_minutes=interval_min,
            )
            if rule is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": err})
                return

            self._send_json(
                HTTPStatus.OK,
                {
                    "rule": serialize_rule(rule),
                    "state": self.server.build_state_payload(params),
                },
            )
            return

        if path.startswith("/api/rules/") and path.endswith("/toggle"):
            rule_id = path[len("/api/rules/") : -len("/toggle")].strip("/")
            try:
                body = self._read_json_body()
            except (json.JSONDecodeError, UnicodeDecodeError):
                body = {}
            enabled = bool(body.get("enabled", True))
            self.server.service.set_rule_enabled(rule_id, enabled)
            self._send_json(HTTPStatus.OK, {"state": self.server.build_state_payload(params)})
            return

        if path == "/api/logs/clear":
            self.server.service.clear_logs()
            self._send_json(HTTPStatus.OK, {"state": self.server.build_state_payload(params)})
            return

        if path == "/api/test-worker/spawn":
            pid = self.server.service.spawn_cpu_test_worker()
            self._send_json(
                HTTPStatus.OK,
                {"pid": pid, "state": self.server.build_state_payload(params)},
            )
            return

        if path == "/api/test-worker/stop":
            self.server.service.stop_test_workers()
            self.server.service.sample_once()
            self._send_json(HTTPStatus.OK, {"state": self.server.build_state_payload(params)})
            return

        if path == "/api/preferences":
            try:
                body = self._read_json_body()
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON body."})
                return

            source_mode = None
            if "source_mode" in body and body["source_mode"] in TelemetrySourceMode._value2member_map_:
                source_mode = TelemetrySourceMode(body["source_mode"])

            refresh = int(body["refresh_interval_seconds"]) if "refresh_interval_seconds" in body else None
            show_prot = bool(body["show_protected_processes"]) if "show_protected_processes" in body else None
            auto_active = bool(body["auto_termination_active"]) if "auto_termination_active" in body else None
            dark = bool(body["dark_theme"]) if "dark_theme" in body else None

            self.server.service.update_preferences(
                source_mode=source_mode,
                refresh_interval_seconds=refresh,
                show_protected_processes=show_prot,
                auto_termination_active=auto_active,
                dark_theme=dark,
            )
            self._send_json(HTTPStatus.OK, {"state": self.server.build_state_payload(params)})
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        if path.startswith("/api/rules/"):
            rule_id = path[len("/api/rules/") :].strip("/")
            self.server.service.delete_rule(rule_id)
            self._send_json(HTTPStatus.OK, {"state": self.server.build_state_payload(params)})
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    service: ProcessMonitorService | None = None,
) -> TaskManagerHttpServer:
    if service is None:
        storage = SqliteStorage()
        prefs = JsonPreferencesStore()
        service = ProcessMonitorService(storage, prefs)

    try:
        return TaskManagerHttpServer((host, port), service)
    except OSError:
        return TaskManagerHttpServer((host, 0), service)


def run_web_app(open_browser: bool = True, port: int = 8765) -> None:
    server = create_server(port=port)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}"
    print(f"Python Task Manager is running at {url}")
    print("Press Ctrl+C to stop.")

    if open_browser:
        threading.Timer(0.35, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Task Manager...")
    finally:
        server.service.shutdown()
        server.shutdown()
        server.server_close()

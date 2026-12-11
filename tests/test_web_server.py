import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from taskmanager.data.storage import JsonPreferencesStore, SqliteStorage
from taskmanager.domain.models import MonitorPreferences, TelemetrySourceMode
from taskmanager.service.monitor_service import ProcessMonitorService
from taskmanager.web.server import create_server


class WebServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        storage = SqliteStorage(Path(self.tmp.name) / "tm.db")
        prefs = JsonPreferencesStore(Path(self.tmp.name) / "prefs.json")
        prefs.save(MonitorPreferences(source_mode=TelemetrySourceMode.ANDROID_DEMO))
        self.service = ProcessMonitorService(storage, prefs, start_background_loop=False)
        self.server = create_server(host="127.0.0.1", port=0, service=self.service)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.service.shutdown()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def _req(self, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict | str]:
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        req = Request(url, data=data, headers=headers, method=method)
        try:
            with urlopen(req) as resp:
                raw = resp.read().decode("utf-8")
                if resp.headers.get_content_type() == "application/json":
                    return resp.status, json.loads(raw)
                return resp.status, raw
        except HTTPError as err:
            with err:
                raw = err.read().decode("utf-8")
                return err.code, json.loads(raw)

    def test_ui_and_api_end_to_end(self) -> None:
        s_html, html = self._req("/")
        self.assertEqual(200, s_html)
        self.assertIn("Task Manager", html)

        s_state, state_payload = self._req("/api/state")
        self.assertEqual(200, s_state)
        self.assertGreater(len(state_payload["processes"]), 0)

        # Invalid rule returns 400
        s_err, err_payload = self._req("/api/rules", method="POST", body={"target_process": ""})
        self.assertEqual(400, s_err)
        self.assertIn("error", err_payload)

        # Valid rule returns 200
        s_rule, rule_payload = self._req(
            "/api/rules",
            method="POST",
            body={
                "target_process": "com.video.streambox",
                "display_name": "StreamBox",
                "condition_type": "CPU_THRESHOLD",
                "cpu_threshold_percent": 5.0,
            },
        )
        self.assertEqual(200, s_rule)
        rule_id = rule_payload["rule"]["id"]

        # Refresh triggers auto-termination
        s_ref, ref_payload = self._req("/api/refresh")
        self.assertEqual(200, s_ref)
        self.assertGreaterEqual(len(ref_payload["logs"]), 1)

        # Toggle & delete rule
        s_tog, _ = self._req(f"/api/rules/{rule_id}/toggle", method="POST", body={"enabled": False})
        self.assertEqual(200, s_tog)
        s_del, del_payload = self._req(f"/api/rules/{rule_id}", method="DELETE")
        self.assertEqual(200, s_del)
        self.assertEqual(0, len(del_payload["state"]["rules"]))


if __name__ == "__main__":
    unittest.main()

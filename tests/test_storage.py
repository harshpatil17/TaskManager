from pathlib import Path
import tempfile
import unittest

from taskmanager.data.storage import JsonPreferencesStore, SqliteStorage
from taskmanager.domain.models import (
    AutoTerminateRule,
    MonitorPreferences,
    RuleConditionType,
    TelemetrySourceMode,
    TerminationLogEntry,
)


class StorageTests(unittest.TestCase):
    def test_sqlite_rules_and_logs_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = SqliteStorage(Path(tmp) / "tm.db")
            rule = AutoTerminateRule(
                id="r1",
                target_process="com.video.streambox",
                display_name="StreamBox",
                condition_type=RuleConditionType.CPU_THRESHOLD,
                cpu_threshold_percent=30.0,
            )
            storage.save_rule(rule)
            self.assertEqual(1, len(storage.list_rules()))

            storage.record_rule_triggered("r1", 500_000)
            updated = storage.list_rules()[0]
            self.assertEqual(1, updated.kill_count)
            self.assertEqual(500_000, updated.last_triggered_at_millis)

            storage.set_rule_enabled("r1", False)
            self.assertEqual([], storage.get_enabled_rules())

            storage.append_log(
                TerminationLogEntry(
                    process_name="com.video.streambox",
                    display_name="StreamBox",
                    pid=1842,
                    reason="CPU 42.0% exceeded limit (30.0%)",
                    cpu_at_termination=42.0,
                    succeeded=True,
                    detail="Terminated",
                    is_automatic=True,
                )
            )
            self.assertEqual(1, len(storage.list_logs()))
            storage.clear_logs()
            self.assertEqual([], storage.list_logs())

            storage.delete_rule("r1")
            self.assertEqual([], storage.list_rules())

    def test_preferences_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = JsonPreferencesStore(Path(tmp) / "prefs.json")
            store.save(
                MonitorPreferences(
                    source_mode=TelemetrySourceMode.ANDROID_DEMO,
                    refresh_interval_seconds=3,
                    show_protected_processes=True,
                    auto_termination_active=False,
                    dark_theme=False,
                )
            )
            loaded = store.load()
            self.assertEqual(TelemetrySourceMode.ANDROID_DEMO, loaded.source_mode)
            self.assertEqual(3, loaded.refresh_interval_seconds)
            self.assertTrue(loaded.show_protected_processes)
            self.assertFalse(loaded.auto_termination_active)
            self.assertFalse(loaded.dark_theme)


if __name__ == "__main__":
    unittest.main()

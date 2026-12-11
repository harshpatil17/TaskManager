from pathlib import Path
import tempfile
import unittest

from taskmanager.data.storage import JsonPreferencesStore, SqliteStorage
from taskmanager.domain.models import (
    MonitorPreferences,
    RuleConditionType,
    SortOption,
    TelemetrySourceMode,
)
from taskmanager.service.monitor_service import ProcessMonitorService


class MonitorServiceTests(unittest.TestCase):
    def test_demo_mode_auto_terminates_and_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = SqliteStorage(Path(tmp) / "tm.db")
            prefs_store = JsonPreferencesStore(Path(tmp) / "prefs.json")
            prefs_store.save(MonitorPreferences(source_mode=TelemetrySourceMode.ANDROID_DEMO))

            service = ProcessMonitorService(
                storage,
                prefs_store,
                start_background_loop=False,
            )

            # Empty process name rejected
            bad_rule, err = service.create_rule(
                target_process="   ",
                display_name="",
                condition_type=RuleConditionType.CPU_THRESHOLD,
            )
            self.assertIsNone(bad_rule)
            self.assertIsNotNone(err)

            # Create rule with low CPU threshold so RenderCraft 3D triggers immediately
            rule, err = service.create_rule(
                target_process="com.render.craftgame",
                display_name="RenderCraft 3D",
                condition_type=RuleConditionType.CPU_THRESHOLD,
                cpu_threshold_percent=5.0,
            )
            self.assertIsNotNone(rule)
            self.assertIsNone(err)

            service.sample_once()

            logs = service.list_logs()
            self.assertEqual(1, len(logs))
            self.assertTrue(logs[0].is_automatic)
            self.assertTrue(logs[0].succeeded)
            self.assertEqual("com.render.craftgame", logs[0].process_name)

            # Terminated simulated process is temporarily absent from snapshot
            snap = service.latest_snapshot
            self.assertIsNotNone(snap)
            names = [p.process_name for p in snap.processes]
            self.assertNotIn("com.render.craftgame", names)

            sorted_mem = service.filter_and_sort_processes(
                snap.processes,
                sort_option=SortOption.MEMORY_DESC,
            )
            self.assertTrue(sorted_mem[0].memory_mb >= sorted_mem[-1].memory_mb)


if __name__ == "__main__":
    unittest.main()

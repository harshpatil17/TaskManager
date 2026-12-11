import unittest

from taskmanager.domain.evaluator import AutoTerminationEvaluator
from taskmanager.domain.models import (
    AutoTerminateRule,
    ProcessImportance,
    ProcessInfo,
    RuleConditionType,
)


class EvaluatorTests(unittest.TestCase):
    def _proc(
        self,
        name: str,
        cpu: float,
        pid: int = 1000,
        importance: ProcessImportance = ProcessImportance.BACKGROUND,
        is_protected: bool = False,
        is_self: bool = False,
    ) -> ProcessInfo:
        return ProcessInfo(
            pid=pid,
            process_name=name,
            display_name=name,
            cpu_percent=cpu,
            memory_mb=150.0,
            importance=importance,
            is_protected=is_protected,
            is_self=is_self,
        )

    def test_cpu_threshold_triggers_when_exceeded(self) -> None:
        rule = AutoTerminateRule(
            id="r1",
            target_process="python.exe",
            display_name="Python Worker",
            condition_type=RuleConditionType.CPU_THRESHOLD,
            cpu_threshold_percent=20.0,
        )
        below = AutoTerminationEvaluator.evaluate(
            [rule],
            [self._proc("python.exe", cpu=12.0)],
            now_millis=100_000,
        )
        self.assertEqual([], below)

        above = AutoTerminationEvaluator.evaluate(
            [rule],
            [self._proc("python.exe", cpu=28.5, pid=2222)],
            now_millis=100_000,
        )
        self.assertEqual(1, len(above))
        self.assertEqual(2222, above[0].process.pid)

    def test_protects_self_protected_and_cooldown(self) -> None:
        rules = [
            AutoTerminateRule(
                id="r-self",
                target_process="self.exe",
                display_name="Self",
                condition_type=RuleConditionType.CPU_THRESHOLD,
                cpu_threshold_percent=1.0,
            ),
            AutoTerminateRule(
                id="r-os",
                target_process="csrss.exe",
                display_name="OS",
                condition_type=RuleConditionType.CPU_THRESHOLD,
                cpu_threshold_percent=1.0,
            ),
            AutoTerminateRule(
                id="r-cool",
                target_process="app.exe",
                display_name="App",
                condition_type=RuleConditionType.BACKGROUND_IDLE,
                last_triggered_at_millis=96_000,
            ),
        ]
        procs = [
            self._proc("self.exe", cpu=90.0, is_self=True),
            self._proc("csrss.exe", cpu=90.0, is_protected=True),
            self._proc("app.exe", cpu=5.0, importance=ProcessImportance.BACKGROUND),
        ]
        decisions = AutoTerminationEvaluator.evaluate(rules, procs, now_millis=100_000)
        self.assertEqual([], decisions)

    def test_scheduled_interval_triggers_when_due(self) -> None:
        rule = AutoTerminateRule(
            id="r-int",
            target_process="com.video.streambox",
            display_name="StreamBox",
            condition_type=RuleConditionType.SCHEDULED_INTERVAL,
            interval_minutes=5,
            last_triggered_at_millis=100_000,
        )
        proc = self._proc("com.video.streambox", cpu=3.0)

        early = AutoTerminationEvaluator.evaluate([rule], [proc], now_millis=100_000 + 120_000)
        self.assertEqual([], early)

        due = AutoTerminationEvaluator.evaluate([rule], [proc], now_millis=100_000 + 300_000)
        self.assertEqual(1, len(due))


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

from dataclasses import dataclass

from .models import (
    AutoTerminateRule,
    ProcessImportance,
    ProcessInfo,
    RuleConditionType,
)


@dataclass(frozen=True)
class TerminationDecision:
    rule: AutoTerminateRule
    process: ProcessInfo
    reason: str


class AutoTerminationEvaluator:
    MIN_COOLDOWN_MILLIS = 10_000

    @classmethod
    def evaluate(
        cls,
        rules: list[AutoTerminateRule],
        processes: list[ProcessInfo],
        now_millis: int,
    ) -> list[TerminationDecision]:
        if not rules or not processes:
            return []

        decisions: list[TerminationDecision] = []
        # Match by normalized lowercase process name so multiple PIDs of a target app can be matched
        by_name: dict[str, list[ProcessInfo]] = {}
        for proc in processes:
            by_name.setdefault(proc.process_name.lower(), []).append(proc)

        for rule in rules:
            if not rule.enabled:
                continue

            last = rule.last_triggered_at_millis
            if last is not None and (now_millis - last) < cls.MIN_COOLDOWN_MILLIS:
                continue

            candidates = by_name.get(rule.target_process.strip().lower(), [])
            # Prefer highest CPU instance first
            candidates = sorted(candidates, key=lambda p: p.cpu_percent, reverse=True)

            for proc in candidates:
                if proc.is_self or proc.is_protected:
                    continue

                reason = cls._match_condition(rule, proc, now_millis)
                if reason is not None:
                    decisions.append(
                        TerminationDecision(rule=rule, process=proc, reason=reason)
                    )
                    break

        return decisions

    @staticmethod
    def _match_condition(
        rule: AutoTerminateRule,
        proc: ProcessInfo,
        now_millis: int,
    ) -> str | None:
        if rule.condition_type == RuleConditionType.CPU_THRESHOLD:
            if proc.cpu_percent >= rule.cpu_threshold_percent:
                return (
                    f"CPU {proc.cpu_percent:.1f}% exceeded limit "
                    f"({rule.cpu_threshold_percent:.1f}%)"
                )
            return None

        if rule.condition_type == RuleConditionType.SCHEDULED_INTERVAL:
            interval_ms = max(1, rule.interval_minutes) * 60_000
            last = rule.last_triggered_at_millis
            if last is None or (now_millis - last) >= interval_ms:
                return f"Scheduled {rule.interval_minutes}m auto-terminate"
            return None

        if rule.condition_type == RuleConditionType.BACKGROUND_IDLE:
            if proc.importance in (ProcessImportance.BACKGROUND, ProcessImportance.CACHED):
                return f"Running in {proc.importance.label.lower()} state"
            return None

        return None

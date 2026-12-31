"""Detector rules. Each rule is a pure function: events in, alerts out."""

from . import brute_force, scanner, server_errors

RULES = [brute_force, server_errors, scanner]


def run_rules(events) -> list[dict]:
    """Run every rule on a batch of events and return all alerts."""
    alerts = []
    for rule in RULES:
        alerts.extend(rule.detect(events))
    return alerts


def build_summary(rule: str, count: int, ip: str, first_seen: str, last_seen: str) -> str:
    """Make the summary text for an alert again, after its count changed."""
    for mod in RULES:
        if mod.RULE == rule:
            return mod.summary_for(count, ip, first_seen, last_seen)
    return f"{count} events from {ip}"

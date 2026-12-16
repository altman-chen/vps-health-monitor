"""Threshold evaluation and alert cooldown deduplication."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List, Optional

from .config import MonitorConfig, ThresholdPair
from .models import SEVERITY_ORDER, AlertEvent, EvaluationResult, HealthSnapshot


def _max_severity(current: str, candidate: str) -> str:
    return candidate if SEVERITY_ORDER[candidate] > SEVERITY_ORDER[current] else current


def _check_threshold(
    alert_id: str,
    category: str,
    subject: str,
    value: float,
    pair: ThresholdPair,
    unit: str,
) -> Optional[AlertEvent]:
    if value >= pair.critical:
        return AlertEvent(
            alert_id=alert_id,
            severity="CRITICAL",
            category=category,
            subject=subject,
            message=f"{subject} is {value}{unit} (>= critical {pair.critical}{unit})",
            value=value,
            threshold=pair.critical,
        )
    if value >= pair.warn:
        return AlertEvent(
            alert_id=alert_id,
            severity="WARN",
            category=category,
            subject=subject,
            message=f"{subject} is {value}{unit} (>= warn {pair.warn}{unit})",
            value=value,
            threshold=pair.warn,
        )
    return None


def _apply_cooldown(
    alerts: List[AlertEvent],
    state_file: str,
    cooldown_seconds: int,
    now_ts: Optional[float] = None,
) -> None:
    if not state_file or cooldown_seconds <= 0 or not alerts:
        return

    path = Path(state_file)
    now = now_ts if now_ts is not None else time.time()
    state: Dict[str, float] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state = {str(k): float(v) for k, v in loaded.items()}
        except (OSError, ValueError, json.JSONDecodeError):
            state = {}

    for alert in alerts:
        key = f"{alert.alert_id}:{alert.severity}"
        last_sent = state.get(key)
        if last_sent is not None and (now - last_sent) < cooldown_seconds:
            alert.suppressed = True
        else:
            state[key] = now

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def evaluate_snapshot(
    snapshot: HealthSnapshot,
    config: MonitorConfig,
    now_ts: Optional[float] = None,
) -> EvaluationResult:
    """Evaluate a HealthSnapshot against configured thresholds and service probes."""
    alerts: List[AlertEvent] = []
    overall = "OK"
    sys_m = snapshot.system
    t = config.thresholds

    checks = [
        _check_threshold("cpu_percent", "system", "CPU usage", sys_m.cpu_percent, t.cpu_percent, "%"),
        _check_threshold(
            "memory_percent", "system", "Memory usage", sys_m.memory_percent, t.memory_percent, "%"
        ),
    ]

    load_per_cpu = round(sys_m.load_1m / max(1, sys_m.cpu_count), 2)
    checks.append(
        _check_threshold(
            "load_per_cpu", "system", "Load per CPU (1m)", load_per_cpu, t.load_per_cpu, ""
        )
    )

    for disk in sys_m.disks:
        checks.append(
            _check_threshold(
                f"disk:{disk.path}",
                "disk",
                f"Disk {disk.path}",
                disk.used_percent,
                t.disk_percent,
                "%",
            )
        )

    for ev in checks:
        if ev is not None:
            alerts.append(ev)
            overall = _max_severity(overall, ev.severity)

    probe_cfg_map = {svc.name: svc for svc in config.services}
    for svc in snapshot.services:
        cfg = probe_cfg_map.get(svc.name)
        if not svc.alive:
            ev = AlertEvent(
                alert_id=f"service_down:{svc.name}",
                severity="CRITICAL",
                category="service",
                subject=svc.name,
                message=f"Service '{svc.name}' ({svc.probe_type} {svc.target}) is DOWN: {svc.detail}",
            )
            alerts.append(ev)
            overall = _max_severity(overall, ev.severity)
        elif cfg is not None:
            latency_ev = _check_threshold(
                f"service_latency:{svc.name}",
                "service",
                f"Service '{svc.name}' latency",
                svc.latency_ms,
                ThresholdPair(warn=cfg.warn_latency_ms, critical=cfg.critical_latency_ms),
                "ms",
            )
            if latency_ev is not None:
                alerts.append(latency_ev)
                overall = _max_severity(overall, latency_ev.severity)

    _apply_cooldown(
        alerts,
        state_file=config.alerts.state_file,
        cooldown_seconds=config.alerts.cooldown_seconds,
        now_ts=now_ts,
    )
    return EvaluationResult(overall_status=overall, snapshot=snapshot, alerts=alerts)

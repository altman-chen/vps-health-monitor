"""Configuration schema, loader, and env-var interpolation for vps-health-monitor."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _expand_env(value: Any) -> Any:
    if isinstance(value, str):
        return _ENV_PATTERN.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    return value


@dataclass
class ThresholdPair:
    warn: float
    critical: float


@dataclass
class ThresholdConfig:
    cpu_percent: ThresholdPair = field(default_factory=lambda: ThresholdPair(75.0, 90.0))
    memory_percent: ThresholdPair = field(default_factory=lambda: ThresholdPair(80.0, 92.0))
    disk_percent: ThresholdPair = field(default_factory=lambda: ThresholdPair(80.0, 90.0))
    load_per_cpu: ThresholdPair = field(default_factory=lambda: ThresholdPair(1.5, 2.5))


@dataclass
class ServiceProbeConfig:
    name: str
    type: str
    url: str = ""
    host: str = ""
    port: int = 0
    command: List[str] = field(default_factory=list)
    expected_status: int = 200
    expect_substring: str = ""
    warn_latency_ms: float = 500.0
    critical_latency_ms: float = 2000.0
    timeout_sec: float = 3.0


@dataclass
class AlertConfig:
    webhook_url: str = ""
    cooldown_seconds: int = 300
    state_file: str = ""


@dataclass
class MonitorConfig:
    host_label: str = "localhost"
    disk_paths: List[str] = field(default_factory=lambda: ["/"])
    thresholds: ThresholdConfig = field(default_factory=ThresholdConfig)
    services: List[ServiceProbeConfig] = field(default_factory=list)
    alerts: AlertConfig = field(default_factory=AlertConfig)


def _parse_threshold(raw: Optional[Dict[str, Any]], default: ThresholdPair) -> ThresholdPair:
    if not isinstance(raw, dict):
        return default
    warn = float(raw.get("warn", default.warn))
    critical = float(raw.get("critical", default.critical))
    if warn > critical:
        raise ValueError(f"Invalid threshold: warn ({warn}) > critical ({critical})")
    return ThresholdPair(warn=warn, critical=critical)


def load_config(path: Path) -> MonitorConfig:
    """Load and validate a JSON monitoring configuration file."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Configuration root must be a JSON object")

    expanded = _expand_env(raw)
    t_raw = expanded.get("thresholds") or {}
    thresholds = ThresholdConfig(
        cpu_percent=_parse_threshold(t_raw.get("cpu_percent"), ThresholdPair(75.0, 90.0)),
        memory_percent=_parse_threshold(t_raw.get("memory_percent"), ThresholdPair(80.0, 92.0)),
        disk_percent=_parse_threshold(t_raw.get("disk_percent"), ThresholdPair(80.0, 90.0)),
        load_per_cpu=_parse_threshold(t_raw.get("load_per_cpu"), ThresholdPair(1.5, 2.5)),
    )

    services: List[ServiceProbeConfig] = []
    for item in expanded.get("services") or []:
        if not isinstance(item, dict):
            continue
        stype = str(item.get("type") or "").lower()
        if stype not in ("http", "tcp", "command"):
            raise ValueError(f"Unsupported service probe type: {stype!r}")
        services.append(
            ServiceProbeConfig(
                name=str(item.get("name") or stype),
                type=stype,
                url=str(item.get("url") or ""),
                host=str(item.get("host") or ""),
                port=int(item.get("port") or 0),
                command=[str(x) for x in (item.get("command") or [])],
                expected_status=int(item.get("expected_status", 200)),
                expect_substring=str(item.get("expect_substring") or ""),
                warn_latency_ms=float(item.get("warn_latency_ms", 500.0)),
                critical_latency_ms=float(item.get("critical_latency_ms", 2000.0)),
                timeout_sec=float(item.get("timeout_sec", 3.0)),
            )
        )

    a_raw = expanded.get("alerts") or {}
    alerts = AlertConfig(
        webhook_url=str(a_raw.get("webhook_url") or ""),
        cooldown_seconds=int(a_raw.get("cooldown_seconds", 300)),
        state_file=str(a_raw.get("state_file") or ""),
    )

    disk_paths = [str(p) for p in (expanded.get("disk_paths") or ["/"])]
    return MonitorConfig(
        host_label=str(expanded.get("host_label") or "localhost"),
        disk_paths=disk_paths,
        thresholds=thresholds,
        services=services,
        alerts=alerts,
    )


def example_config_dict() -> Dict[str, Any]:
    """Return a clean, placeholder-only example configuration dictionary."""
    return {
        "host_label": "demo-vps-01",
        "disk_paths": ["/"],
        "thresholds": {
            "cpu_percent": {"warn": 75.0, "critical": 90.0},
            "memory_percent": {"warn": 80.0, "critical": 92.0},
            "disk_percent": {"warn": 80.0, "critical": 90.0},
            "load_per_cpu": {"warn": 1.5, "critical": 2.5},
        },
        "services": [
            {
                "name": "python-runtime-check",
                "type": "command",
                "command": ["python3", "--version"],
                "warn_latency_ms": 500,
                "critical_latency_ms": 2000,
                "timeout_sec": 3.0,
            }
        ],
        "alerts": {
            "webhook_url": "${VPS_ALERT_WEBHOOK_URL}",
            "cooldown_seconds": 300,
            "state_file": "",
        },
    }


def write_example_config(out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(example_config_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return out_path

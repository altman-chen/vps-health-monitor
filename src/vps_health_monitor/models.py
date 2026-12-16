"""Data models for system metrics, service probes, and alert evaluation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


SEVERITY_ORDER = {"OK": 0, "WARN": 1, "CRITICAL": 2}


@dataclass
class DiskMetric:
    path: str
    total_gb: float
    used_gb: float
    free_gb: float
    used_percent: float


@dataclass
class SystemMetrics:
    cpu_percent: float
    memory_total_mb: float
    memory_used_mb: float
    memory_percent: float
    load_1m: float
    load_5m: float
    load_15m: float
    cpu_count: int
    disks: List[DiskMetric] = field(default_factory=list)


@dataclass
class ServiceProbeResult:
    name: str
    probe_type: str
    target: str
    alive: bool
    latency_ms: float
    status_code: Optional[int] = None
    detail: str = ""


@dataclass
class HealthSnapshot:
    host_label: str
    hostname: str
    timestamp: str
    system: SystemMetrics
    services: List[ServiceProbeResult] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AlertEvent:
    alert_id: str
    severity: str
    category: str
    subject: str
    message: str
    value: Optional[float] = None
    threshold: Optional[float] = None
    suppressed: bool = False


@dataclass
class EvaluationResult:
    overall_status: str
    snapshot: HealthSnapshot
    alerts: List[AlertEvent] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        return SEVERITY_ORDER.get(self.overall_status, 2)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "overall_status": self.overall_status,
            "exit_code": self.exit_code,
            "snapshot": self.snapshot.to_dict(),
            "alerts": [asdict(a) for a in self.alerts],
        }

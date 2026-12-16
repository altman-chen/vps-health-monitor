"""vps-health-monitor: Zero-dependency VPS and server health monitoring."""

from .collectors import collect_snapshot, collect_system_metrics, run_service_probe
from .config import MonitorConfig, load_config, write_example_config
from .evaluator import evaluate_snapshot
from .models import (
    AlertEvent,
    DiskMetric,
    EvaluationResult,
    HealthSnapshot,
    ServiceProbeResult,
    SystemMetrics,
)
from .reporter import dispatch_webhook, render_html, render_json, render_markdown, render_terminal

__all__ = [
    "AlertEvent",
    "DiskMetric",
    "EvaluationResult",
    "HealthSnapshot",
    "MonitorConfig",
    "ServiceProbeResult",
    "SystemMetrics",
    "collect_snapshot",
    "collect_system_metrics",
    "dispatch_webhook",
    "evaluate_snapshot",
    "load_config",
    "render_html",
    "render_json",
    "render_markdown",
    "render_terminal",
    "run_service_probe",
    "write_example_config",
]

__version__ = "0.1.0"

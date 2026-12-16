"""Report renderers (terminal, JSON, Markdown, HTML) and webhook dispatcher."""

from __future__ import annotations

import html
import json
import urllib.request
from typing import Dict

from .models import EvaluationResult


def render_terminal(result: EvaluationResult) -> str:
    s = result.snapshot
    m = s.system
    lines = [
        f"[{result.overall_status}] {s.host_label} ({s.hostname}) @ {s.timestamp}",
        f"  CPU    : {m.cpu_percent:.1f}%  | Load: {m.load_1m:.2f}, {m.load_5m:.2f}, {m.load_15m:.2f} ({m.cpu_count} cores)",
        f"  Memory : {m.memory_percent:.1f}%  ({m.memory_used_mb:.1f} / {m.memory_total_mb:.1f} MB)",
    ]
    for d in m.disks:
        lines.append(
            f"  Disk   : {d.path} -> {d.used_percent:.1f}% ({d.used_gb:.2f} / {d.total_gb:.2f} GB)"
        )
    if s.services:
        lines.append("  Services:")
        for svc in s.services:
            state = "UP" if svc.alive else "DOWN"
            lines.append(
                f"    - [{state}] {svc.name} ({svc.probe_type}) {svc.latency_ms:.1f}ms — {svc.detail}"
            )
    if result.alerts:
        lines.append("  Alerts:")
        for a in result.alerts:
            supp = " [suppressed]" if a.suppressed else ""
            lines.append(f"    - [{a.severity}]{supp} {a.message}")
    return "\n".join(lines)


def render_json(result: EvaluationResult) -> str:
    return json.dumps(result.to_dict(), indent=2, ensure_ascii=False) + "\n"


def render_markdown(result: EvaluationResult) -> str:
    s = result.snapshot
    m = s.system
    lines = [
        f"# VPS Health Report — {s.host_label}",
        "",
        f"- **Overall Status**: `{result.overall_status}`",
        f"- **Hostname**: `{s.hostname}`",
        f"- **Timestamp (UTC)**: `{s.timestamp}`",
        "",
        "## System Metrics",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| CPU Usage | {m.cpu_percent:.2f}% ({m.cpu_count} cores) |",
        f"| Load Average (1m / 5m / 15m) | {m.load_1m:.2f} / {m.load_5m:.2f} / {m.load_15m:.2f} |",
        f"| Memory Usage | {m.memory_percent:.2f}% ({m.memory_used_mb:.1f} / {m.memory_total_mb:.1f} MB) |",
        "",
        "### Disk Usage",
        "",
        "| Mount | Used % | Used (GB) | Free (GB) | Total (GB) |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for d in m.disks:
        lines.append(
            f"| `{d.path}` | {d.used_percent:.2f}% | {d.used_gb:.2f} | {d.free_gb:.2f} | {d.total_gb:.2f} |"
        )

    lines.extend(["", "## Service Probes", ""])
    if not s.services:
        lines.append("_No service probes configured._")
    else:
        lines.extend(
            [
                "| Service | Type | Status | Latency (ms) | Detail |",
                "| --- | --- | --- | ---: | --- |",
            ]
        )
        for svc in s.services:
            status = "UP" if svc.alive else "DOWN"
            lines.append(
                f"| `{svc.name}` | `{svc.probe_type}` | **{status}** | {svc.latency_ms:.2f} | {svc.detail} |"
            )

    lines.extend(["", "## Alerts", ""])
    if not result.alerts:
        lines.append("No alerts triggered.")
    else:
        for a in result.alerts:
            supp = " _(suppressed by cooldown)_" if a.suppressed else ""
            lines.append(f"- **[{a.severity}]** {a.message}{supp}")

    lines.append("")
    return "\n".join(lines)


def render_html(result: EvaluationResult) -> str:
    s = result.snapshot
    m = s.system
    badge_color = {"OK": "#16a34a", "WARN": "#d97706", "CRITICAL": "#dc2626"}.get(
        result.overall_status, "#475569"
    )
    disk_rows = "".join(
        f"<tr><td>{html.escape(d.path)}</td><td>{d.used_percent:.2f}%</td>"
        f"<td>{d.used_gb:.2f} GB</td><td>{d.total_gb:.2f} GB</td></tr>"
        for d in m.disks
    )
    svc_rows = "".join(
        f"<tr><td>{html.escape(svc.name)}</td><td>{html.escape(svc.probe_type)}</td>"
        f"<td>{'UP' if svc.alive else 'DOWN'}</td><td>{svc.latency_ms:.2f} ms</td>"
        f"<td>{html.escape(svc.detail)}</td></tr>"
        for svc in s.services
    )
    alert_items = (
        "".join(
            f"<li><strong>[{html.escape(a.severity)}]</strong> {html.escape(a.message)}</li>"
            for a in result.alerts
        )
        or "<li>No alerts triggered.</li>"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>VPS Health Report - {html.escape(s.host_label)}</title>
<style>
body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; max-width: 900px; margin: 2rem auto; padding: 0 1rem; color: #0f172a; }}
.badge {{ display: inline-block; padding: 0.25rem 0.65rem; border-radius: 6px; color: #fff; font-weight: 600; background: {badge_color}; }}
table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
th, td {{ border: 1px solid #cbd5e1; padding: 0.5rem 0.75rem; text-align: left; }}
th {{ background: #f1f5f9; }}
</style>
</head>
<body>
<h1>VPS Health Report: {html.escape(s.host_label)} <span class="badge">{html.escape(result.overall_status)}</span></h1>
<p>Host: <code>{html.escape(s.hostname)}</code> | Timestamp: <code>{html.escape(s.timestamp)}</code></p>
<h2>System Metrics</h2>
<table>
<tr><th>CPU</th><th>Memory</th><th>Load (1m/5m/15m)</th></tr>
<tr><td>{m.cpu_percent:.2f}% ({m.cpu_count} cores)</td><td>{m.memory_percent:.2f}% ({m.memory_used_mb:.1f} / {m.memory_total_mb:.1f} MB)</td><td>{m.load_1m:.2f} / {m.load_5m:.2f} / {m.load_15m:.2f}</td></tr>
</table>
<h2>Disks</h2>
<table><tr><th>Mount</th><th>Used %</th><th>Used</th><th>Total</th></tr>{disk_rows}</table>
<h2>Services</h2>
<table><tr><th>Name</th><th>Type</th><th>Status</th><th>Latency</th><th>Detail</th></tr>{svc_rows or '<tr><td colspan="5">No probes configured</td></tr>'}</table>
<h2>Alerts</h2>
<ul>{alert_items}</ul>
</body>
</html>
"""


def dispatch_webhook(
    webhook_url: str,
    result: EvaluationResult,
    dry_run: bool = False,
    timeout_sec: float = 5.0,
) -> Dict[str, object]:
    """Send unsuppressed alerts to a generic JSON webhook endpoint."""
    active_alerts = [a for a in result.alerts if not a.suppressed]
    if not webhook_url or not active_alerts:
        return {"sent": False, "reason": "no_active_alerts_or_webhook"}

    payload = {
        "host_label": result.snapshot.host_label,
        "overall_status": result.overall_status,
        "timestamp": result.snapshot.timestamp,
        "alerts": [
            {
                "id": a.alert_id,
                "severity": a.severity,
                "subject": a.subject,
                "message": a.message,
            }
            for a in active_alerts
        ],
    }

    if dry_run:
        return {"sent": False, "dry_run": True, "payload": payload}

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "vps-health-monitor/0.1"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        return {"sent": True, "status": int(resp.status)}

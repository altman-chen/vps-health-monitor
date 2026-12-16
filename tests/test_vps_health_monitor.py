"""Tests for vps-health-monitor config, collectors, evaluator, reporters, and CLI."""

from __future__ import annotations

import http.server
import json
import threading
from pathlib import Path

import pytest

from vps_health_monitor.cli import main
from vps_health_monitor.collectors import collect_system_metrics, run_service_probe
from vps_health_monitor.config import (
    AlertConfig,
    MonitorConfig,
    ServiceProbeConfig,
    ThresholdConfig,
    ThresholdPair,
    load_config,
)
from vps_health_monitor.evaluator import evaluate_snapshot
from vps_health_monitor.models import (
    DiskMetric,
    HealthSnapshot,
    ServiceProbeResult,
    SystemMetrics,
)
from vps_health_monitor.reporter import (
    dispatch_webhook,
    render_html,
    render_json,
    render_markdown,
    render_terminal,
)


def _sample_snapshot(
    cpu: float = 22.0,
    mem: float = 45.0,
    disk: float = 50.0,
    load_1m: float = 0.8,
    alive: bool = True,
    latency_ms: float = 40.0,
) -> HealthSnapshot:
    return HealthSnapshot(
        host_label="test-node-01",
        hostname="test-node-01.local",
        timestamp="2026-12-16T12:00:00Z",
        system=SystemMetrics(
            cpu_percent=cpu,
            memory_total_mb=4096.0,
            memory_used_mb=round(4096.0 * mem / 100.0, 1),
            memory_percent=mem,
            load_1m=load_1m,
            load_5m=0.6,
            load_15m=0.5,
            cpu_count=4,
            disks=[
                DiskMetric(
                    path="/",
                    total_gb=100.0,
                    used_gb=disk,
                    free_gb=100.0 - disk,
                    used_percent=disk,
                )
            ],
        ),
        services=[
            ServiceProbeResult(
                name="demo-http",
                probe_type="http",
                target="http://127.0.0.1:8080/health",
                alive=alive,
                latency_ms=latency_ms,
                status_code=200 if alive else 503,
                detail="ok" if alive else "HTTP error 503",
            )
        ],
    )


def test_load_config_interpolates_env_vars(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_WEBHOOK_URL", "https://example.com/hooks/test")
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(
        json.dumps(
            {
                "host_label": "node-a",
                "alerts": {"webhook_url": "${TEST_WEBHOOK_URL}", "cooldown_seconds": 120},
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(cfg_path)
    assert cfg.host_label == "node-a"
    assert cfg.alerts.webhook_url == "https://example.com/hooks/test"
    assert cfg.alerts.cooldown_seconds == 120


def test_evaluate_ok_warn_critical_and_cooldown(tmp_path: Path) -> None:
    state_file = tmp_path / "alert-state.json"
    cfg = MonitorConfig(
        host_label="test-node-01",
        thresholds=ThresholdConfig(
            cpu_percent=ThresholdPair(70.0, 90.0),
            memory_percent=ThresholdPair(80.0, 92.0),
            disk_percent=ThresholdPair(80.0, 90.0),
            load_per_cpu=ThresholdPair(1.5, 2.5),
        ),
        services=[
            ServiceProbeConfig(
                name="demo-http",
                type="http",
                url="http://127.0.0.1:8080/health",
                warn_latency_ms=300.0,
                critical_latency_ms=1000.0,
            )
        ],
        alerts=AlertConfig(cooldown_seconds=300, state_file=str(state_file)),
    )

    ok_res = evaluate_snapshot(_sample_snapshot(), cfg, now_ts=1000.0)
    assert ok_res.overall_status == "OK"
    assert ok_res.exit_code == 0
    assert ok_res.alerts == []

    warn_res = evaluate_snapshot(_sample_snapshot(cpu=78.0, latency_ms=450.0), cfg, now_ts=1000.0)
    assert warn_res.overall_status == "WARN"
    assert warn_res.exit_code == 1
    assert len(warn_res.alerts) == 2
    assert all(not a.suppressed for a in warn_res.alerts)

    # Same alerts within cooldown window should be suppressed
    warn_again = evaluate_snapshot(_sample_snapshot(cpu=79.0, latency_ms=460.0), cfg, now_ts=1100.0)
    assert all(a.suppressed for a in warn_again.alerts)

    crit_res = evaluate_snapshot(_sample_snapshot(alive=False, disk=95.0), cfg, now_ts=1500.0)
    assert crit_res.overall_status == "CRITICAL"
    assert crit_res.exit_code == 2
    assert any(a.alert_id == "service_down:demo-http" for a in crit_res.alerts)


def test_http_tcp_and_command_probes_with_local_server() -> None:
    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"status: healthy")

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        http_res = run_service_probe(
            ServiceProbeConfig(
                name="local-http",
                type="http",
                url=f"http://127.0.0.1:{port}/health",
                expected_status=200,
                expect_substring="healthy",
                timeout_sec=2.0,
            )
        )
        assert http_res.alive is True
        assert http_res.status_code == 200

        tcp_res = run_service_probe(
            ServiceProbeConfig(
                name="local-tcp",
                type="tcp",
                host="127.0.0.1",
                port=port,
                timeout_sec=2.0,
            )
        )
        assert tcp_res.alive is True
    finally:
        server.shutdown()
        server.server_close()

    cmd_res = run_service_probe(
        ServiceProbeConfig(name="py-ver", type="command", command=["python3", "--version"])
    )
    assert cmd_res.alive is True
    assert "Python" in cmd_res.detail


def test_renderers_and_dry_run_webhook() -> None:
    cfg = MonitorConfig(host_label="test-node-01")
    res = evaluate_snapshot(_sample_snapshot(cpu=95.0), cfg)

    term = render_terminal(res)
    assert "[CRITICAL]" in term
    assert "CPU" in term

    md = render_markdown(res)
    assert "# VPS Health Report" in md
    assert "CRITICAL" in md

    html_out = render_html(res)
    assert "<!DOCTYPE html>" in html_out
    assert "test-node-01" in html_out

    parsed_json = json.loads(render_json(res))
    assert parsed_json["overall_status"] == "CRITICAL"

    hook = dispatch_webhook("https://example.com/hook", res, dry_run=True)
    assert hook["dry_run"] is True
    assert hook["sent"] is False


def test_collect_system_metrics_and_cli_flow(tmp_path: Path) -> None:
    metrics = collect_system_metrics(["/"])
    assert metrics.cpu_count >= 1
    assert len(metrics.disks) == 1
    assert 0.0 <= metrics.disks[0].used_percent <= 100.0

    cfg_path = tmp_path / "monitor.json"
    assert main(["init-config", "--out", str(cfg_path)]) == 0
    assert cfg_path.exists()

    md_path = tmp_path / "out.md"
    rc = main(["report", "--config", str(cfg_path), "--format", "md", "--out", str(md_path)])
    assert rc in (0, 1, 2)
    assert md_path.exists()
    assert "# VPS Health Report" in md_path.read_text(encoding="utf-8")

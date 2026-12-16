"""Cross-platform system metrics collectors and service liveness probes."""

from __future__ import annotations

import datetime as dt
import os
import platform
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from typing import Callable, List, Optional, Tuple

from .config import MonitorConfig, ServiceProbeConfig
from .models import DiskMetric, HealthSnapshot, ServiceProbeResult, SystemMetrics


def _read_proc_stat_cpu_percent(sample_interval: float = 0.05) -> Optional[float]:
    proc_stat = "/proc/stat"
    if not os.path.exists(proc_stat):
        return None

    def _read_times() -> Tuple[int, int]:
        with open(proc_stat, "r", encoding="utf-8") as fh:
            first = fh.readline().split()
        vals = [int(v) for v in first[1:9]]
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        total = sum(vals)
        return idle, total

    try:
        idle1, total1 = _read_times()
        time.sleep(sample_interval)
        idle2, total2 = _read_times()
        delta_total = total2 - total1
        if delta_total <= 0:
            return 0.0
        delta_idle = idle2 - idle1
        return round(max(0.0, min(100.0, (1.0 - delta_idle / delta_total) * 100.0)), 2)
    except OSError:
        return None


def _read_proc_meminfo() -> Optional[Tuple[float, float, float]]:
    path = "/proc/meminfo"
    if not os.path.exists(path):
        return None
    info: dict[str, int] = {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split(":")
                if len(parts) != 2:
                    continue
                val_parts = parts[1].strip().split()
                if val_parts and val_parts[0].isdigit():
                    info[parts[0].strip()] = int(val_parts[0])
        total_kb = info.get("MemTotal", 0)
        avail_kb = info.get("MemAvailable", info.get("MemFree", 0))
        if total_kb <= 0:
            return None
        used_kb = max(0, total_kb - avail_kb)
        total_mb = round(total_kb / 1024.0, 1)
        used_mb = round(used_kb / 1024.0, 1)
        pct = round((used_kb / total_kb) * 100.0, 2)
        return total_mb, used_mb, pct
    except OSError:
        return None


def _read_macos_memory() -> Optional[Tuple[float, float, float]]:
    if platform.system() != "Darwin":
        return None
    try:
        total_bytes = int(
            subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True, timeout=2).strip()
        )
        vm_out = subprocess.check_output(["vm_stat"], text=True, timeout=2)
        page_match = re.search(r"page size of (\d+) bytes", vm_out)
        page_size = int(page_match.group(1)) if page_match else 4096

        def _pages(label: str) -> int:
            m = re.search(rf"{re.escape(label)}:\s+(\d+)\.", vm_out)
            return int(m.group(1)) if m else 0

        free_pages = _pages("Pages free") + _pages("Pages speculative") + _pages("Pages inactive")
        avail_bytes = free_pages * page_size
        used_bytes = max(0, total_bytes - avail_bytes)
        total_mb = round(total_bytes / (1024.0 * 1024.0), 1)
        used_mb = round(used_bytes / (1024.0 * 1024.0), 1)
        pct = round((used_bytes / total_bytes) * 100.0, 2) if total_bytes > 0 else 0.0
        return total_mb, used_mb, pct
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def collect_system_metrics(disk_paths: Optional[List[str]] = None) -> SystemMetrics:
    """Collect local CPU, memory, load average, and disk usage metrics."""
    cpu_count = os.cpu_count() or 1
    try:
        load_1m, load_5m, load_15m = os.getloadavg()
    except (AttributeError, OSError):
        load_1m, load_5m, load_15m = 0.0, 0.0, 0.0

    cpu_pct = _read_proc_stat_cpu_percent()
    if cpu_pct is None:
        # Cross-platform fallback estimate derived from 1-minute load per CPU
        cpu_pct = round(min(100.0, (load_1m / max(1, cpu_count)) * 100.0), 2)

    mem = _read_proc_meminfo() or _read_macos_memory()
    if mem is None:
        mem_total_mb, mem_used_mb, mem_pct = 0.0, 0.0, 0.0
    else:
        mem_total_mb, mem_used_mb, mem_pct = mem

    disks: List[DiskMetric] = []
    for path in disk_paths or ["/"]:
        try:
            usage = shutil.disk_usage(path)
            total_gb = round(usage.total / (1024.0**3), 2)
            used_gb = round(usage.used / (1024.0**3), 2)
            free_gb = round(usage.free / (1024.0**3), 2)
            used_pct = round((usage.used / usage.total) * 100.0, 2) if usage.total > 0 else 0.0
            disks.append(
                DiskMetric(
                    path=path,
                    total_gb=total_gb,
                    used_gb=used_gb,
                    free_gb=free_gb,
                    used_percent=used_pct,
                )
            )
        except OSError:
            disks.append(
                DiskMetric(path=path, total_gb=0.0, used_gb=0.0, free_gb=0.0, used_percent=100.0)
            )

    return SystemMetrics(
        cpu_percent=cpu_pct,
        memory_total_mb=mem_total_mb,
        memory_used_mb=mem_used_mb,
        memory_percent=mem_pct,
        load_1m=round(load_1m, 2),
        load_5m=round(load_5m, 2),
        load_15m=round(load_15m, 2),
        cpu_count=cpu_count,
        disks=disks,
    )


def run_service_probe(probe: ServiceProbeConfig) -> ServiceProbeResult:
    """Execute a single HTTP, TCP, or command liveness probe."""
    start = time.monotonic()

    if probe.type == "http":
        target = probe.url
        req = urllib.request.Request(target, headers={"User-Agent": "vps-health-monitor/0.1"})
        try:
            with urllib.request.urlopen(req, timeout=probe.timeout_sec) as resp:
                status = int(resp.status)
                body = resp.read(65536).decode("utf-8", errors="replace")
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            status_ok = status == probe.expected_status
            substr_ok = (not probe.expect_substring) or (probe.expect_substring in body)
            alive = status_ok and substr_ok
            detail = "ok"
            if not status_ok:
                detail = f"expected HTTP {probe.expected_status}, got {status}"
            elif not substr_ok:
                detail = f"response missing expected substring {probe.expect_substring!r}"
            return ServiceProbeResult(
                name=probe.name,
                probe_type="http",
                target=target,
                alive=alive,
                latency_ms=elapsed,
                status_code=status,
                detail=detail,
            )
        except urllib.error.HTTPError as exc:
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            return ServiceProbeResult(
                name=probe.name,
                probe_type="http",
                target=target,
                alive=False,
                latency_ms=elapsed,
                status_code=exc.code,
                detail=f"HTTP error {exc.code}: {exc.reason}",
            )
        except Exception as exc:
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            return ServiceProbeResult(
                name=probe.name,
                probe_type="http",
                target=target,
                alive=False,
                latency_ms=elapsed,
                detail=str(exc),
            )

    if probe.type == "tcp":
        target = f"{probe.host}:{probe.port}"
        try:
            with socket.create_connection((probe.host, probe.port), timeout=probe.timeout_sec):
                pass
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            return ServiceProbeResult(
                name=probe.name,
                probe_type="tcp",
                target=target,
                alive=True,
                latency_ms=elapsed,
                detail="connected",
            )
        except OSError as exc:
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            return ServiceProbeResult(
                name=probe.name,
                probe_type="tcp",
                target=target,
                alive=False,
                latency_ms=elapsed,
                detail=str(exc),
            )

    if probe.type == "command":
        target = " ".join(probe.command)
        if not probe.command:
            return ServiceProbeResult(
                name=probe.name,
                probe_type="command",
                target="",
                alive=False,
                latency_ms=0.0,
                detail="empty command",
            )
        try:
            proc = subprocess.run(
                probe.command,
                capture_output=True,
                text=True,
                timeout=probe.timeout_sec,
                check=False,
            )
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            alive = proc.returncode == 0
            detail = (proc.stdout or proc.stderr or "").strip()[:160] or f"exit={proc.returncode}"
            return ServiceProbeResult(
                name=probe.name,
                probe_type="command",
                target=target,
                alive=alive,
                latency_ms=elapsed,
                status_code=proc.returncode,
                detail=detail,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            elapsed = round((time.monotonic() - start) * 1000.0, 2)
            return ServiceProbeResult(
                name=probe.name,
                probe_type="command",
                target=target,
                alive=False,
                latency_ms=elapsed,
                detail=str(exc),
            )

    raise ValueError(f"Unsupported probe type: {probe.type!r}")


def collect_snapshot(
    config: MonitorConfig,
    metrics_fn: Callable[[Optional[List[str]]], SystemMetrics] = collect_system_metrics,
    probe_fn: Callable[[ServiceProbeConfig], ServiceProbeResult] = run_service_probe,
) -> HealthSnapshot:
    """Collect a full health snapshot for the configured host and services."""
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    system = metrics_fn(config.disk_paths)
    services = [probe_fn(svc) for svc in config.services]
    return HealthSnapshot(
        host_label=config.host_label,
        hostname=socket.gethostname(),
        timestamp=now,
        system=system,
        services=services,
    )

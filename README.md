# vps-health-monitor

Lightweight, zero-dependency VPS and server health monitoring CLI for CPU, memory, disk, service liveness probes, threshold alerting, and Markdown/JSON/HTML reporting.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/)

## Features

- **Zero Runtime Dependencies**: Pure Python 3.9+ standard library—easy to drop onto any Linux VPS or macOS host without compiling native wheels.
- **System Resource Metrics**: Collects CPU utilization, memory usage, disk usage (per mount point), and load averages.
- **Service Liveness Probes**:
  - `http`: Checks HTTP/HTTPS status codes, latency thresholds, and optional response substring matching.
  - `tcp`: Verifies TCP port reachability and connection latency.
  - `command`: Runs a configured local status command and checks its exit code.
- **Threshold Evaluation & Alert Cooldown**: Evaluates `OK` / `WARN` / `CRITICAL` severities and suppresses duplicate alerts during a configurable cooldown window.
- **Multi-Format Reports**: Terminal summary, JSON, Markdown, and standalone HTML reports, plus optional generic JSON webhook notifications.
- **Safe Secret Handling**: Supports `${ENV_VAR}` expansion in config files so webhook URLs and tokens stay out of git.

## Installation

```bash
pip install -e .
```

Or run directly:

```bash
PYTHONPATH=src python3 -m vps_health_monitor --help
```

## Quick Start

### 1. Generate a starter configuration

```bash
vps-health-monitor init-config --out config.local.json
```

### 2. Run a one-shot health check

```bash
vps-health-monitor check --config examples/config.example.json
```

Exit codes follow standard monitoring conventions:
- `0` — `OK`
- `1` — `WARN`
- `2` — `CRITICAL`

### 3. Generate Markdown, JSON, or HTML reports

```bash
vps-health-monitor report \
  --config examples/config.example.json \
  --format md \
  --out ./health-report.md

vps-health-monitor report \
  --config examples/config.example.json \
  --format html \
  --out ./health-report.html
```

### 4. Periodic monitoring loop

```bash
vps-health-monitor watch \
  --config examples/config.example.json \
  --interval 30 \
  --count 3 \
  --dry-run-alerts
```

## Configuration Example

See [examples/config.example.json](examples/config.example.json):

```json
{
  "host_label": "demo-vps-01",
  "disk_paths": ["/"],
  "thresholds": {
    "cpu_percent": {"warn": 75.0, "critical": 90.0},
    "memory_percent": {"warn": 80.0, "critical": 92.0},
    "disk_percent": {"warn": 80.0, "critical": 90.0},
    "load_per_cpu": {"warn": 1.5, "critical": 2.5}
  },
  "services": [
    {
      "name": "local-api",
      "type": "http",
      "url": "http://127.0.0.1:8080/health",
      "expected_status": 200,
      "warn_latency_ms": 500,
      "critical_latency_ms": 2000,
      "timeout_sec": 3.0
    }
  ],
  "alerts": {
    "webhook_url": "${VPS_ALERT_WEBHOOK_URL}",
    "cooldown_seconds": 300
  }
}
```

> **Security Note**: Never commit real server IPs, SSH credentials, or live webhook URLs. Keep local configs ignored via `.gitignore` (`config.local.json`) and inject secrets through environment variables.

## Running Tests

```bash
pytest -v
```

---

## 中文说明

`vps-health-monitor` 是一个零第三方依赖的轻量级 VPS / 服务器健康监控工具，适用于 Linux 服务器与 macOS 主机的日常巡检、阈值告警和报告归档。

### 核心功能

1. **主机资源采集**：采集 CPU 使用率、内存使用率、指定挂载点磁盘占用及系统负载（Load Average）。
2. **服务存活探测**：支持 HTTP/HTTPS 状态码与延迟检测、TCP 端口连通性检测以及本地状态命令探测。
3. **分级阈值与冷却去重**：按 `OK` / `WARN` / `CRITICAL` 评估健康状态，支持基于状态文件的告警冷却时间，避免告警风暴。
4. **多格式报告与 Webhook**：支持输出终端摘要、JSON、Markdown 及独立 HTML 报告，支持通过环境变量注入通用 Webhook 通知地址。

### 常用命令

```bash
# 生成示例配置文件
vps-health-monitor init-config --out config.local.json

# 执行单次健康检查（返回码 0=OK, 1=WARN, 2=CRITICAL）
vps-health-monitor check --config examples/config.example.json

# 生成 Markdown 巡检报告
vps-health-monitor report --config examples/config.example.json --format md --out report.md
```

## License

MIT License. Copyright (c) 2026 altman-chen.

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-16

### Added
- Cross-platform system metrics collectors (CPU usage, memory usage, disk usage, 1m/5m/15m load averages) using only the Python standard library.
- Service liveness probes for HTTP/HTTPS endpoints, TCP ports, and local status commands.
- Threshold evaluation engine with `OK`, `WARN`, and `CRITICAL` severities plus alert cooldown deduplication.
- Report generators for terminal summary, JSON, Markdown, and standalone HTML.
- Optional generic JSON webhook alert dispatcher with `--dry-run` support and `${ENV_VAR}` config interpolation.
- CLI (`vps-health-monitor`) with `check`, `report`, `watch`, and `init-config` subcommands.

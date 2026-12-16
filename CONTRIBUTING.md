# Contributing to vps-health-monitor

Thank you for contributing to `vps-health-monitor`!

## Development Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

## Guidelines

- Keep runtime dependencies at zero (Python 3.9+ standard library only).
- Never commit real server IPs, SSH keys, credentials, or webhook URLs. Use RFC 5737 documentation IPs (`192.0.2.x`, `198.51.100.x`) and `${ENV_VAR}` placeholders in examples and tests.
- Make all probes and system collectors testable offline via dependency injection or local loopback fixtures.
- Add pytest coverage for new collectors, alert rules, and report formats.

## Pull Request Checklist

- [ ] All tests pass with `pytest`
- [ ] Compatible with Python 3.9+ on Linux and macOS
- [ ] No hardcoded secrets, tokens, or real server endpoints
- [ ] Updated `README.md` and `CHANGELOG.md`

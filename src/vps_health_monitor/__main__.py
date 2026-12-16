"""Module entry point for `python -m vps_health_monitor`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())

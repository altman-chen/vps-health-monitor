"""Command-line interface for vps-health-monitor."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import List, Optional

from . import __version__
from .collectors import collect_snapshot
from .config import load_config, write_example_config
from .evaluator import evaluate_snapshot
from .reporter import (
    dispatch_webhook,
    render_html,
    render_json,
    render_markdown,
    render_terminal,
)


def _cmd_init_config(args: argparse.Namespace) -> int:
    out = write_example_config(Path(args.out).expanduser())
    print(f"Wrote example configuration to {out}")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config).expanduser())
    snap = collect_snapshot(cfg)
    result = evaluate_snapshot(snap, cfg)

    if args.json:
        print(render_json(result), end="")
    else:
        print(render_terminal(result))

    if args.notify or args.dry_run_alerts:
        dispatch_webhook(cfg.alerts.webhook_url, result, dry_run=args.dry_run_alerts)

    return result.exit_code


def _cmd_report(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config).expanduser())
    snap = collect_snapshot(cfg)
    result = evaluate_snapshot(snap, cfg)

    fmt = args.format.lower()
    if fmt == "md":
        content = render_markdown(result)
    elif fmt == "json":
        content = render_json(result)
    elif fmt == "html":
        content = render_html(result)
    else:
        print(f"Unsupported format: {fmt}", file=sys.stderr)
        return 2

    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        print(f"Wrote {fmt.upper()} report to {out_path} (status={result.overall_status})")
    else:
        print(content, end="")
    return result.exit_code


def _cmd_watch(args: argparse.Namespace) -> int:
    cfg = load_config(Path(args.config).expanduser())
    iterations = 0
    last_code = 0

    while True:
        snap = collect_snapshot(cfg)
        result = evaluate_snapshot(snap, cfg)
        last_code = result.exit_code
        print(render_terminal(result))
        if args.notify or args.dry_run_alerts:
            dispatch_webhook(cfg.alerts.webhook_url, result, dry_run=args.dry_run_alerts)

        iterations += 1
        if args.count > 0 and iterations >= args.count:
            break
        time.sleep(max(0.1, args.interval))

    return last_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vps-health-monitor",
        description="Zero-dependency VPS & server health monitoring CLI.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-config", help="Generate an example configuration file")
    p_init.add_argument("--out", default="config.local.json", help="Output config file path")
    p_init.set_defaults(func=_cmd_init_config)

    p_check = sub.add_parser("check", help="Run a one-shot health check")
    p_check.add_argument("--config", required=True, help="Path to JSON configuration file")
    p_check.add_argument("--json", action="store_true", help="Print JSON output")
    p_check.add_argument("--notify", action="store_true", help="Send webhook alert if configured")
    p_check.add_argument(
        "--dry-run-alerts", action="store_true", help="Build webhook payload without sending"
    )
    p_check.set_defaults(func=_cmd_check)

    p_report = sub.add_parser("report", help="Generate a health report (md, json, html)")
    p_report.add_argument("--config", required=True, help="Path to JSON configuration file")
    p_report.add_argument("--format", choices=["md", "json", "html"], default="md")
    p_report.add_argument("--out", help="Output file path (prints to stdout if omitted)")
    p_report.set_defaults(func=_cmd_report)

    p_watch = sub.add_parser("watch", help="Run periodic health checks")
    p_watch.add_argument("--config", required=True, help="Path to JSON configuration file")
    p_watch.add_argument("--interval", type=float, default=30.0, help="Interval in seconds")
    p_watch.add_argument("--count", type=int, default=0, help="Stop after N checks (0 = infinite)")
    p_watch.add_argument("--notify", action="store_true", help="Send webhook alert if configured")
    p_watch.add_argument(
        "--dry-run-alerts", action="store_true", help="Build webhook payload without sending"
    )
    p_watch.set_defaults(func=_cmd_watch)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import argparse
from pathlib import Path

from .config import load_config
from .pipeline import run_review


def resolve_config_path(explicit_path: str | None) -> str | None:
    if explicit_path:
        return explicit_path
    default_path = Path("config.yaml")
    return str(default_path) if default_path.exists() else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Verilog risk review CLI")
    parser.add_argument("source", help="Verilog file or directory to scan")
    parser.add_argument("--config", help="Path to YAML config", default=None)
    args = parser.parse_args()

    report = run_review(args.source, load_config(resolve_config_path(args.config)))
    print(report.json_report_path)
    print(report.markdown_report_path)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

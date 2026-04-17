"""Thin wrapper to support running from repo root without installation."""

from __future__ import annotations

from pathlib import Path

_package_dir = Path(__file__).resolve().parent
_src_pkg = _package_dir.parent / "src" / "verilog_review"
__path__ = [str(_package_dir), str(_src_pkg)]

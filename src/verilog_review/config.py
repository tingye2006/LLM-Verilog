from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import yaml

from .models import AppConfig, OpenAIConfig, OutputConfig, RuleConfig, VeribleConfig


DEFAULT_RULES = {
    "latch_risk": RuleConfig(severity="high", confidence_threshold=0.75),
    "blocking_nonblocking": RuleConfig(severity="medium", confidence_threshold=0.7),
    "case_default_missing": RuleConfig(severity="medium", confidence_threshold=0.7),
    "sensitivity_list": RuleConfig(severity="medium", confidence_threshold=0.65),
    "multi_driver": RuleConfig(severity="high", confidence_threshold=0.8),
    "procedural_assignment_to_wire": RuleConfig(
        severity="high", confidence_threshold=0.85
    ),
    "async_timing_candidate": RuleConfig(
        severity="medium", confidence_threshold=0.7, candidate_only=True
    ),
}


def default_config() -> AppConfig:
    return AppConfig(
        openai=OpenAIConfig(),
        output=OutputConfig(),
        verible=VeribleConfig(),
        rules={name: replace(rule) for name, rule in DEFAULT_RULES.items()},
    )


def load_config(path: str | Path | None) -> AppConfig:
    config = default_config()
    if path is None:
        return config

    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}

    openai = raw.get("openai", {})
    for field in (
        "model",
        "api_key",
        "api_key_env",
        "base_url",
        "wire_api",
        "timeout_seconds",
        "max_retries",
        "temperature",
    ):
        if field in openai:
            setattr(config.openai, field, openai[field])

    output = raw.get("output", {})
    if "output_dir" in output:
        config.output.output_dir = output["output_dir"]

    verible = raw.get("verible", {})
    for field in ("enabled", "lint_binary", "timeout_seconds", "prefer_lint"):
        if field in verible:
            setattr(config.verible, field, verible[field])

    for rule_id, values in (raw.get("rules", {}) or {}).items():
        rule = config.rules.get(rule_id, RuleConfig())
        for field in ("enabled", "severity", "confidence_threshold", "candidate_only"):
            if field in values:
                setattr(rule, field, values[field])
        config.rules[rule_id] = rule

    return config

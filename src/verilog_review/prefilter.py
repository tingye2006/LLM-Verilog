from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import AppConfig
from .models import CandidateFinding, FileScanResult


@dataclass
class AlwaysBlock:
    start_line: int
    end_line: int
    text: str
    sensitivity: str
    clock: str | None
    reset: str | None
    assigned_blocking: set[str]
    assigned_nonblocking: set[str]
    referenced_signals: set[str]


VERILOG_SUFFIXES = {".v", ".sv", ".vh", ".svh"}
TOKEN_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")
ASSIGN_BLOCKING_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*")
ASSIGN_NONBLOCKING_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*<=\s*")


def iter_verilog_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    return sorted(
        candidate
        for candidate in path.rglob("*")
        if candidate.is_file() and candidate.suffix.lower() in VERILOG_SUFFIXES
    )


def scan_verilog_file(
    path: Path,
    config: AppConfig,
    verible_runner: Callable[[Path], str] | None = None,
) -> FileScanResult:
    text = path.read_text(encoding="utf-8")
    if verible_runner is not None:
        try:
            verible_runner(path)
            mode = "verible"
            degraded = []
        except Exception as exc:  # pragma: no cover - integration fallback
            mode = "fallback_text"
            degraded = [f"verible_unavailable:{exc}"]
    else:
        mode = "fallback_text"
        degraded = ["verible_not_configured"]

    module_name = detect_module_name(text)
    wire_like_signals = detect_wire_like_signals(text)
    blocks = extract_always_blocks(text)
    candidates = build_candidates(str(path), module_name, blocks, config, wire_like_signals)
    return FileScanResult(
        file_path=str(path),
        mode=mode,
        candidates=candidates,
        degraded_reasons=degraded,
    )


def detect_module_name(text: str) -> str:
    match = re.search(r"\bmodule\s+([A-Za-z_][A-Za-z0-9_]*)", text)
    return match.group(1) if match else "unknown_module"


def detect_wire_like_signals(text: str) -> set[str]:
    wire_like: set[str] = set()
    decl_patterns = [
        re.compile(
            r"\boutput\s+wire\s+(?:\[[^\]]+\]\s*)?([A-Za-z_][A-Za-z0-9_]*)",
            re.IGNORECASE,
        ),
        re.compile(
            r"\bwire\s+(?:\[[^\]]+\]\s*)?([A-Za-z_][A-Za-z0-9_]*)",
            re.IGNORECASE,
        ),
    ]
    for pattern in decl_patterns:
        wire_like.update(pattern.findall(text))
    return wire_like


def extract_always_blocks(text: str) -> list[AlwaysBlock]:
    lines = text.splitlines()
    blocks: list[AlwaysBlock] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if "always @" not in line:
            index += 1
            continue

        start = index
        sensitivity_match = re.search(r"always\s*@\((.*?)\)", line)
        sensitivity = sensitivity_match.group(1) if sensitivity_match else ""
        begin_balance = line.count("begin") - line.count("end")
        cursor = index + 1

        if begin_balance <= 0:
            while cursor < len(lines):
                probe = lines[cursor]
                if probe.strip().startswith("end"):
                    begin_balance -= 1
                    cursor += 1
                    break
                if probe.count("begin"):
                    begin_balance += probe.count("begin")
                cursor += 1
            end = min(cursor - 1, len(lines) - 1)
        else:
            while cursor < len(lines) and begin_balance > 0:
                probe = lines[cursor]
                begin_balance += probe.count("begin")
                begin_balance -= probe.count("end")
                cursor += 1
            end = min(cursor - 1, len(lines) - 1)

        block_text = "\n".join(lines[start : end + 1])
        clock = detect_clock(sensitivity)
        reset = detect_reset(sensitivity)
        assigned_blocking = set(ASSIGN_BLOCKING_RE.findall(block_text))
        assigned_nonblocking = set(ASSIGN_NONBLOCKING_RE.findall(block_text))
        referenced = set(TOKEN_RE.findall(block_text))
        blocks.append(
            AlwaysBlock(
                start_line=start + 1,
                end_line=end + 1,
                text=block_text,
                sensitivity=sensitivity,
                clock=clock,
                reset=reset,
                assigned_blocking=assigned_blocking,
                assigned_nonblocking=assigned_nonblocking,
                referenced_signals=referenced,
            )
        )
        index = end + 1
    return blocks


def detect_clock(sensitivity: str) -> str | None:
    match = re.search(r"(?:posedge|negedge)\s+([A-Za-z_][A-Za-z0-9_]*)", sensitivity)
    return match.group(1) if match else None


def detect_reset(sensitivity: str) -> str | None:
    matches = re.findall(r"(?:posedge|negedge)\s+([A-Za-z_][A-Za-z0-9_]*)", sensitivity)
    return matches[1] if len(matches) > 1 else None


def build_candidates(
    file_path: str,
    module_name: str,
    blocks: list[AlwaysBlock],
    config: AppConfig,
    wire_like_signals: set[str],
) -> list[CandidateFinding]:
    candidates: list[CandidateFinding] = []
    for block in blocks:
        if config.rules["latch_risk"].enabled and is_latch_candidate(block):
            candidates.append(
                candidate_for_block(
                    file_path, module_name, "latch_risk", block, block.text, "always_block"
                )
            )
        if config.rules["sensitivity_list"].enabled and is_sensitivity_candidate(block):
            candidates.append(
                candidate_for_block(
                    file_path,
                    module_name,
                    "sensitivity_list",
                    block,
                    f"sensitivity: {block.sensitivity}",
                    "always_block",
                )
            )
        if config.rules["blocking_nonblocking"].enabled and is_clocked_blocking_candidate(block):
            blocking_targets = ", ".join(sorted(block.assigned_blocking))
            candidates.append(
                candidate_for_block(
                    file_path,
                    module_name,
                    "blocking_nonblocking",
                    block,
                    (
                        "blocking assignment used in clocked always block"
                        + (f" for signal(s): {blocking_targets}" if blocking_targets else "")
                    ),
                    "always_block",
                )
            )
        if config.rules["procedural_assignment_to_wire"].enabled:
            illegal_targets = wire_like_signals & (
                block.assigned_blocking | block.assigned_nonblocking
            )
            for signal in sorted(illegal_targets):
                candidates.append(
                    candidate_for_block(
                        file_path,
                        module_name,
                        "procedural_assignment_to_wire",
                        block,
                        f"signal '{signal}' is declared as wire/output wire but assigned in always block",
                        "always_block",
                    )
                )

    blocking_map: dict[str, list[AlwaysBlock]] = {}
    nonblocking_map: dict[str, list[AlwaysBlock]] = {}
    driver_map: dict[str, list[AlwaysBlock]] = {}
    clocked_blocks = [block for block in blocks if block.clock]

    for block in blocks:
        for name in block.assigned_blocking:
            blocking_map.setdefault(name, []).append(block)
            driver_map.setdefault(name, []).append(block)
        for name in block.assigned_nonblocking:
            nonblocking_map.setdefault(name, []).append(block)
            driver_map.setdefault(name, []).append(block)

    if config.rules["blocking_nonblocking"].enabled:
        for signal in sorted(blocking_map.keys() & nonblocking_map.keys()):
            candidates.append(
                candidate_from_blocks(
                    file_path,
                    module_name,
                    "blocking_nonblocking",
                    blocking_map[signal] + nonblocking_map[signal],
                    f"signal '{signal}' is assigned with both '=' and '<='",
                    "assignment_cluster",
                )
            )

    if config.rules["multi_driver"].enabled:
        for signal, driver_blocks in driver_map.items():
            unique_ranges = {(block.start_line, block.end_line) for block in driver_blocks}
            if len(unique_ranges) > 1:
                candidates.append(
                    candidate_from_blocks(
                        file_path,
                        module_name,
                        "multi_driver",
                        driver_blocks,
                        f"signal '{signal}' is assigned in multiple always blocks",
                        "module",
                    )
                )

    if config.rules["async_timing_candidate"].enabled:
        candidates.extend(
            detect_async_timing_candidates(file_path, module_name, clocked_blocks)
        )

    return candidates


def is_latch_candidate(block: AlwaysBlock) -> bool:
    combinational = "posedge" not in block.sensitivity and "negedge" not in block.sensitivity
    return combinational and "if" in block.text and "else" not in block.text


def is_sensitivity_candidate(block: AlwaysBlock) -> bool:
    combinational = "posedge" not in block.sensitivity and "negedge" not in block.sensitivity
    return combinational and "*" not in block.sensitivity


def is_clocked_blocking_candidate(block: AlwaysBlock) -> bool:
    return block.clock is not None and bool(block.assigned_blocking)


def detect_async_timing_candidates(
    file_path: str, module_name: str, clocked_blocks: list[AlwaysBlock]
) -> list[CandidateFinding]:
    findings: list[CandidateFinding] = []
    for source in clocked_blocks:
        source_signals = source.assigned_nonblocking | source.assigned_blocking
        for target in clocked_blocks:
            if source is target or source.clock == target.clock:
                continue
            overlap = source_signals & target.referenced_signals
            for signal in sorted(overlap):
                findings.append(
                    candidate_from_blocks(
                        file_path,
                        module_name,
                        "async_timing_candidate",
                        [source, target],
                        (
                            f"signal '{signal}' crosses from clock '{source.clock}' "
                            f"to clock '{target.clock}' without visible synchronizer"
                        ),
                        "custom",
                    )
                )
    return dedupe_candidates(findings)


def dedupe_candidates(candidates: list[CandidateFinding]) -> list[CandidateFinding]:
    seen: set[tuple[str, int, int, str]] = set()
    unique: list[CandidateFinding] = []
    for candidate in candidates:
        key = (
            candidate.rule_id,
            candidate.line_start,
            candidate.line_end,
            candidate.rule_evidence,
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    return unique


def candidate_for_block(
    file_path: str,
    module_name: str,
    rule_id: str,
    block: AlwaysBlock,
    evidence: str,
    context_scope: str,
) -> CandidateFinding:
    return CandidateFinding(
        file_path=file_path,
        module_name=module_name,
        rule_id=rule_id,
        line_start=block.start_line,
        line_end=block.end_line,
        anchor_span=[block.start_line, block.end_line],
        snippet=block.text,
        rule_evidence=evidence,
        context_scope=context_scope,
        context_text=block.text,
    )


def candidate_from_blocks(
    file_path: str,
    module_name: str,
    rule_id: str,
    blocks: list[AlwaysBlock],
    evidence: str,
    context_scope: str,
) -> CandidateFinding:
    ordered = sorted(blocks, key=lambda item: item.start_line)
    context = "\n\n".join(block.text for block in ordered)
    return CandidateFinding(
        file_path=file_path,
        module_name=module_name,
        rule_id=rule_id,
        line_start=ordered[0].start_line,
        line_end=ordered[-1].end_line,
        anchor_span=[ordered[0].start_line, ordered[-1].end_line],
        snippet=context,
        rule_evidence=evidence,
        context_scope=context_scope,
        context_text=context,
    )

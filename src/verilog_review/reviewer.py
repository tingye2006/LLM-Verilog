from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from .models import CandidateFinding, ReviewedFinding


MAX_LLM_SNIPPET_CHARS = 2000
MAX_LLM_CONTEXT_CHARS = 4000
MAX_LLM_FILE_CHARS = 12000
VALID_FINDING_KINDS = {"risk", "diagnostic"}


class OpenAIReviewer:
    def __init__(
        self,
        model: str,
        api_key: str | None,
        *,
        base_url: str = "https://api.openai.com",
        wire_api: str = "responses",
        timeout_seconds: int = 30,
        max_retries: int = 2,
        response_provider: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.model = model
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.base_url = build_endpoint(base_url, wire_api)
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.response_provider = response_provider

    def review_candidate(
        self, candidate: CandidateFinding, system_prompt: str
    ) -> ReviewedFinding:
        candidate_payload = serialize_candidate_for_model(candidate)
        payload = {
            "model": self.model,
            "input": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(candidate_payload, ensure_ascii=False),
                },
            ],
        }
        raw = self._invoke(payload)
        evidence = raw.get("evidence", "") or ""
        evidence_status = "verified" if evidence and evidence in candidate.snippet else "missing"
        explanation = raw.get("explanation_cn", "")
        if evidence and evidence not in candidate.snippet:
            evidence = ""
            evidence_status = "invalid_outside_snippet"
            explanation = f"{explanation} 未提供可验证引文。".strip()
        return ReviewedFinding(
            file_path=candidate.file_path,
            module_name=candidate.module_name,
            rule_id=candidate.rule_id,
            risk_type=raw.get("risk_type", candidate.rule_id),
            severity=raw.get("severity", "medium"),
            confidence=coerce_confidence(raw.get("confidence", 0.5)),
            evidence=evidence,
            evidence_status=evidence_status,
            explanation_cn=explanation,
            suggestion_cn=raw.get("suggestion_cn", ""),
            candidate_only=bool(raw.get("candidate_only", False)),
            line_start=candidate.line_start,
            line_end=candidate.line_end,
            context_scope=candidate.context_scope,
            snippet=candidate.snippet,
            finding_kind=normalize_finding_kind(raw.get("finding_kind"), default="risk"),
        )

    def review_file_residuals(
        self,
        *,
        file_path: str,
        module_name: str,
        source_text: str,
        verible_findings: list[CandidateFinding],
        residual_candidates: list[CandidateFinding],
        system_prompt: str,
    ) -> list[ReviewedFinding]:
        payload = {
            "model": self.model,
            "input": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(
                        serialize_file_review_bundle(
                            file_path=file_path,
                            module_name=module_name,
                            source_text=source_text,
                            verible_findings=verible_findings,
                            residual_candidates=residual_candidates,
                        ),
                        ensure_ascii=False,
                    ),
                },
            ],
        }
        raw = self._invoke(payload)
        findings: list[ReviewedFinding] = []
        for item in raw.get("findings", []):
            evidence = item.get("evidence", "") or ""
            evidence_status = "verified" if evidence and evidence in source_text else "missing"
            explanation = item.get("explanation_cn", "")
            if evidence and evidence not in source_text:
                evidence = ""
                evidence_status = "invalid_outside_snippet"
                explanation = f"{explanation} 未提供可验证引文。".strip()
            line_start, line_end = locate_lines(source_text, evidence)
            snippet = item.get("snippet", "") or build_snippet_from_evidence(source_text, evidence)
            findings.append(
                ReviewedFinding(
                    file_path=file_path,
                    module_name=module_name,
                    rule_id=item.get("risk_type", "llm_discovered_risk"),
                    risk_type=item.get("risk_type", "llm_discovered_risk"),
                    severity=item.get("severity", "medium"),
                    confidence=coerce_confidence(item.get("confidence", 0.5)),
                    evidence=evidence,
                    evidence_status=evidence_status,
                    explanation_cn=explanation,
                    suggestion_cn=item.get("suggestion_cn", ""),
                    candidate_only=bool(item.get("candidate_only", False)),
                    line_start=line_start,
                    line_end=line_end,
                    context_scope=item.get("context_scope", "file"),
                    snippet=snippet or source_text[:MAX_LLM_SNIPPET_CHARS],
                    review_source="llm_discovered",
                    finding_kind=normalize_finding_kind(
                        item.get("finding_kind"), default="risk"
                    ),
                )
            )
        return findings

    def _invoke(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.response_provider is not None:
            return self.response_provider(payload)
        if not self.api_key:
            raise RuntimeError("OpenAI API key not configured")

        request = urllib.request.Request(
            self.base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        last_error: Exception | None = None
        for _ in range(self.max_retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                    data = json.loads(response.read().decode("utf-8"))
                return extract_output_json(data)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                time.sleep(0.5)
        raise RuntimeError(f"OpenAI request failed: {last_error}")


def serialize_candidate_for_model(candidate: CandidateFinding) -> dict[str, Any]:
    payload = candidate.to_dict()
    metadata = dict(payload.get("metadata", {}) or {})
    payload["snippet"], snippet_truncated = truncate_text(
        payload.get("snippet", ""), MAX_LLM_SNIPPET_CHARS
    )
    payload["context_text"], context_truncated = truncate_text(
        payload.get("context_text", ""), MAX_LLM_CONTEXT_CHARS
    )
    metadata["llm_snippet_truncated"] = snippet_truncated
    metadata["llm_context_truncated"] = context_truncated
    payload["metadata"] = metadata
    return payload


def serialize_file_review_bundle(
    *,
    file_path: str,
    module_name: str,
    source_text: str,
    verible_findings: list[CandidateFinding],
    residual_candidates: list[CandidateFinding],
) -> dict[str, Any]:
    source_excerpt, source_truncated = truncate_text(source_text, MAX_LLM_FILE_CHARS)
    return {
        "file_path": file_path,
        "module_name": module_name,
        "source_text": source_excerpt,
        "metadata": {
            "llm_source_truncated": source_truncated,
            "verible_findings_count": len(verible_findings),
            "residual_candidate_count": len(residual_candidates),
        },
        "verible_findings": [serialize_candidate_for_model(item) for item in verible_findings],
        "residual_candidates": [serialize_candidate_for_model(item) for item in residual_candidates],
    }


def truncate_text(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    suffix = "\n...[truncated for LLM review]"
    head_limit = max(limit - len(suffix), 0)
    return text[:head_limit] + suffix, True


def locate_lines(source_text: str, evidence: str) -> tuple[int, int]:
    if not evidence:
        return 1, 1
    start_offset = source_text.find(evidence)
    if start_offset < 0:
        return 1, 1
    start_line = source_text[:start_offset].count("\n") + 1
    end_line = start_line + evidence.count("\n")
    return start_line, end_line


def build_snippet_from_evidence(source_text: str, evidence: str) -> str:
    if not evidence:
        return ""
    start_offset = source_text.find(evidence)
    if start_offset < 0:
        return ""
    lines = source_text.splitlines()
    line_start, line_end = locate_lines(source_text, evidence)
    start_index = max(line_start - 2, 0)
    end_index = min(line_end + 1, len(lines))
    return "\n".join(lines[start_index:end_index])


def extract_output_json(payload: dict[str, Any]) -> dict[str, Any]:
    if isinstance(payload.get("output_text"), str):
        return json.loads(payload["output_text"])
    for item in payload.get("output", []):
        for content in item.get("content", []):
            if content.get("type") in {"output_text", "text"} and content.get("text"):
                return json.loads(content["text"])
    raise ValueError("No JSON review output found")


def build_endpoint(base_url: str, wire_api: str) -> str:
    normalized_base = base_url.rstrip("/")
    if normalized_base.endswith(f"/{wire_api}"):
        return normalized_base
    if normalized_base.endswith(f"/v1/{wire_api}"):
        return normalized_base
    return f"{normalized_base}/v1/{wire_api}"


def coerce_confidence(value: Any, default: float = 0.5) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def normalize_finding_kind(value: Any, *, default: str = "risk") -> str:
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in VALID_FINDING_KINDS:
            return normalized
    return default

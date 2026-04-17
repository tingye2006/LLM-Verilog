import json

from verilog_review.models import CandidateFinding
from verilog_review.reviewer import OpenAIReviewer


def test_reviewer_downgrades_evidence_outside_snippet() -> None:
    candidate = CandidateFinding(
        file_path="demo.v",
        module_name="demo",
        rule_id="latch_risk",
        line_start=1,
        line_end=4,
        anchor_span=[2, 3],
        snippet="always @(*) begin\n  if (en) q = d;\nend",
        rule_evidence="if (en) q = d;",
        context_scope="always_block",
        context_text="always @(*) begin\n  if (en) q = d;\nend",
    )

    reviewer = OpenAIReviewer(
        model="test-model",
        api_key="test-key",
        response_provider=lambda _payload: {
            "risk_type": "latch_risk",
            "severity": "high",
            "confidence": 0.82,
            "evidence": "not in snippet",
            "explanation_cn": "存在锁存器风险。",
            "suggestion_cn": "补全 else 分支。",
            "candidate_only": False,
        },
    )

    finding = reviewer.review_candidate(candidate, system_prompt="prompt")

    assert finding.evidence == ""
    assert finding.evidence_status == "invalid_outside_snippet"
    assert "未提供可验证引文" in finding.explanation_cn


def test_reviewer_tolerates_non_numeric_confidence_field() -> None:
    candidate = CandidateFinding(
        file_path="demo.v",
        module_name="demo",
        rule_id="procedural_assignment_to_wire",
        line_start=1,
        line_end=4,
        anchor_span=[1, 4],
        snippet="always @(posedge clk) begin\n  q <= d;\nend",
        rule_evidence="q <= d;",
        context_scope="always_block",
        context_text="always @(posedge clk) begin\n  q <= d;\nend",
    )

    reviewer = OpenAIReviewer(
        model="test-model",
        api_key="test-key",
        response_provider=lambda _payload: {
            "risk_type": "procedural_assignment_to_wire",
            "severity": "medium",
            "confidence": "medium",
            "evidence": "q <= d;",
            "explanation_cn": "过程赋值驱动了 wire。",
            "suggestion_cn": "把输出改成 reg。",
            "candidate_only": False,
        },
    )

    finding = reviewer.review_candidate(candidate, system_prompt="prompt")

    assert finding.severity == "medium"
    assert finding.confidence == 0.5


def test_reviewer_truncates_oversized_candidate_context_before_model_call() -> None:
    captured = {}
    huge_block = "always @(*) begin\n" + ("  q = d;\n" * 1200) + "end"
    candidate = CandidateFinding(
        file_path="huge.v",
        module_name="huge",
        rule_id="latch_risk",
        line_start=1,
        line_end=1202,
        anchor_span=[1, 1202],
        snippet=huge_block,
        rule_evidence="q = d;",
        context_scope="always_block",
        context_text=huge_block,
    )

    def capture_payload(payload):
        captured["payload"] = payload
        return {
            "risk_type": "latch_risk",
            "severity": "high",
            "confidence": 0.8,
            "evidence": "q = d;",
            "explanation_cn": "存在锁存器风险。",
            "suggestion_cn": "补全 else 分支。",
            "candidate_only": False,
        }

    reviewer = OpenAIReviewer(
        model="test-model",
        api_key="test-key",
        response_provider=capture_payload,
    )

    reviewer.review_candidate(candidate, system_prompt="prompt")
    payload_candidate = json.loads(captured["payload"]["input"][1]["content"])

    assert len(payload_candidate["context_text"]) < len(huge_block)
    assert len(payload_candidate["snippet"]) < len(huge_block)
    assert payload_candidate["metadata"]["llm_context_truncated"] is True


def test_reviewer_reviews_file_residuals_and_validates_evidence() -> None:
    captured = {}
    source_text = (
        "module demo;\n"
        "always @(posedge clk or negedge rst_n or en) begin\n"
        "  if (!rst_n) q = 1'b0;\n"
        "  else if (en) q = d;\n"
        "end\n"
        "endmodule\n"
    )
    residual = CandidateFinding(
        file_path="demo.v",
        module_name="demo",
        rule_id="blocking_nonblocking",
        line_start=2,
        line_end=5,
        anchor_span=[2, 5],
        snippet="always @(posedge clk or negedge rst_n or en) begin\n  if (!rst_n) q = 1'b0;\nend",
        rule_evidence="q = 1'b0;",
        context_scope="always_block",
        context_text=source_text,
    )

    def respond_file_review(payload):
        captured["payload"] = payload
        return {
            "findings": [
                {
                    "risk_type": "timing_control_risk",
                    "severity": "high",
                    "confidence": 0.88,
                    "evidence": "always @(posedge clk or negedge rst_n or en) begin",
                    "explanation_cn": "额外的 en 进入敏感列表，时序块风险较高。",
                    "suggestion_cn": "把 en 移出时钟事件控制。",
                    "candidate_only": False,
                    "context_scope": "always_block",
                    "snippet": "always @(posedge clk or negedge rst_n or en) begin\n  if (!rst_n) q = 1'b0;",
                }
            ]
        }

    reviewer = OpenAIReviewer(
        model="test-model",
        api_key="test-key",
        response_provider=respond_file_review,
    )

    findings = reviewer.review_file_residuals(
        file_path="demo.v",
        module_name="demo",
        source_text=source_text,
        verible_findings=[],
        residual_candidates=[residual],
        system_prompt="prompt",
    )

    payload = json.loads(captured["payload"]["input"][1]["content"])
    assert payload["residual_candidates"][0]["rule_id"] == "blocking_nonblocking"
    assert findings[0].review_source == "llm_discovered"
    assert findings[0].evidence_status == "verified"
    assert findings[0].line_start == 2


def test_reviewer_truncates_oversized_file_review_source_before_model_call() -> None:
    captured = {}
    huge_source = "module huge;\n" + ("assign x = y;\n" * 3000) + "endmodule\n"
    residual = CandidateFinding(
        file_path="huge.v",
        module_name="huge",
        rule_id="multi_driver",
        line_start=1,
        line_end=5,
        anchor_span=[1, 5],
        snippet="assign x = y;",
        rule_evidence="assign x = y;",
        context_scope="custom",
        context_text=huge_source,
    )

    def capture_file_payload(payload):
        captured["payload"] = payload
        return {"findings": []}

    reviewer = OpenAIReviewer(
        model="test-model",
        api_key="test-key",
        response_provider=capture_file_payload,
    )

    reviewer.review_file_residuals(
        file_path="huge.v",
        module_name="huge",
        source_text=huge_source,
        verible_findings=[],
        residual_candidates=[residual],
        system_prompt="prompt",
    )
    request_payload = json.loads(captured["payload"]["input"][1]["content"])

    assert len(request_payload["source_text"]) < len(huge_source)
    assert request_payload["metadata"]["llm_source_truncated"] is True

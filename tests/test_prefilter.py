from pathlib import Path

from verilog_review.config import default_config
from verilog_review.prefilter import scan_verilog_file


def test_text_fallback_finds_core_candidates_without_verible(tmp_path: Path) -> None:
    verilog_path = tmp_path / "sample.v"
    verilog_path.write_text(
        """
module sample(
  input wire clk,
  input wire clk2,
  input wire rst_n,
  input wire sel,
  input wire d,
  output reg q,
  output reg x
);
always @(sel or d) begin
  if (sel) begin
    q = d;
  end
end

always @(posedge clk or negedge rst_n) begin
  if (!rst_n)
    x <= 1'b0;
  else
    x <= d;
end

always @(posedge clk2) begin
  q <= x;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    result = scan_verilog_file(verilog_path, default_config(), verible_runner=None)

    rule_ids = {candidate.rule_id for candidate in result.candidates}
    assert result.mode == "fallback_text"
    assert "latch_risk" in rule_ids
    assert "blocking_nonblocking" in rule_ids
    assert "async_timing_candidate" in rule_ids
    assert all(candidate.context_text for candidate in result.candidates)


def test_scan_uses_verible_mode_when_runner_succeeds(tmp_path: Path) -> None:
    verilog_path = tmp_path / "sample.v"
    verilog_path.write_text(
        """
module sample(input wire clk, input wire d, output reg q);
always @(posedge clk) begin
  q <= d;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    calls = []

    def fake_verible_runner(path: Path) -> str:
        calls.append(path)
        return "{}"

    result = scan_verilog_file(verilog_path, default_config(), verible_runner=fake_verible_runner)

    assert result.mode == "verible"
    assert calls == [verilog_path]


def test_scan_falls_back_when_verible_runner_raises(tmp_path: Path) -> None:
    verilog_path = tmp_path / "sample.v"
    verilog_path.write_text(
        """
module sample(input wire sel, input wire d, output reg q);
always @(sel or d) begin
  if (sel)
    q = d;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    def failing_runner(_path: Path) -> str:
        raise RuntimeError("boom")

    result = scan_verilog_file(verilog_path, default_config(), verible_runner=failing_runner)

    assert result.mode == "fallback_text"
    assert any(reason.startswith("verible_unavailable:") for reason in result.degraded_reasons)
    assert result.candidates


def test_text_fallback_flags_procedural_assignment_to_wire_output(
    tmp_path: Path,
) -> None:
    verilog_path = tmp_path / "procedural_wire.v"
    verilog_path.write_text(
        """
module procedural_wire(
  input wire clk,
  input wire rst_n,
  input wire d,
  output wire q
);
always @(posedge clk or negedge rst_n) begin
  if (!rst_n)
    q <= 1'b0;
  else
    q <= d;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    result = scan_verilog_file(verilog_path, default_config(), verible_runner=None)

    rule_ids = {candidate.rule_id for candidate in result.candidates}
    assert "procedural_assignment_to_wire" in rule_ids


def test_text_fallback_flags_blocking_assignment_in_clocked_always(
    tmp_path: Path,
) -> None:
    verilog_path = tmp_path / "bad_reg.v"
    verilog_path.write_text(
        """
module bad_reg(
  input wire clk,
  input wire rst_n,
  input wire en,
  input wire [7:0] d,
  output reg [7:0] q,
  output reg flag
);
always @(posedge clk or negedge rst_n or en) begin
  if (!rst_n)
    q = 8'b0;
  else if (en)
    q = d;
end

always @(*) begin
  if (q[7])
    flag = 1'b1;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    result = scan_verilog_file(verilog_path, default_config(), verible_runner=None)

    rule_ids = [candidate.rule_id for candidate in result.candidates]
    assert "latch_risk" in rule_ids
    assert "blocking_nonblocking" in rule_ids

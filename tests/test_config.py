from pathlib import Path

from verilog_review.config import load_config


def test_load_config_merges_rule_overrides(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        """
openai:
  model: gpt-4.1-mini
rules:
  multi_driver:
    enabled: false
  async_timing_candidate:
    confidence_threshold: 0.9
        """.strip(),
        encoding="utf-8",
    )

    config = load_config(config_path)

    assert config.openai.model == "gpt-4.1-mini"
    assert config.rules["multi_driver"].enabled is False
    assert config.rules["blocking_nonblocking"].enabled is True
    assert config.rules["async_timing_candidate"].confidence_threshold == 0.9
    assert config.output.output_dir == "outputs"


def test_load_config_supports_direct_openai_key_and_wire_api(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        """
openai:
  model: gpt-5.4
  api_key: sk-demo-key
  base_url: https://spatialai.vip
  wire_api: responses
        """.strip(),
        encoding="utf-8",
    )

    config = load_config(config_path)

    assert config.openai.api_key == "sk-demo-key"
    assert config.openai.base_url == "https://spatialai.vip"
    assert config.openai.wire_api == "responses"


def test_load_config_supports_verible_settings(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        """
verible:
  enabled: true
  lint_binary: C:/tools/verible-verilog-lint.exe
  timeout_seconds: 12
  prefer_lint: true
        """.strip(),
        encoding="utf-8",
    )

    config = load_config(config_path)

    assert config.verible.enabled is True
    assert config.verible.lint_binary == "C:/tools/verible-verilog-lint.exe"
    assert config.verible.timeout_seconds == 12
    assert config.verible.prefer_lint is True

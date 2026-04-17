from verilog_review.prompt_pack import FILE_REVIEW_PROMPT, SYSTEM_PROMPT


def test_system_prompt_declares_new_finding_kind_contract() -> None:
    required_phrases = [
        "finding_kind",
        "finding_kind 只能是 risk 或 diagnostic",
        "可综合 RTL 风险",
        "不覆盖 testbench 语义",
        "不报告命名风格、缩进、空格、注释、文件格式等纯 style 问题",
        "没有直接代码证据就不输出硬结论",
        "async_timing_candidate",
        "只能按候选风险表述",
        "不能声称完成 CDC 证明",
    ]

    for phrase in required_phrases:
        assert phrase in SYSTEM_PROMPT


def test_file_review_prompt_declares_residual_risk_contract() -> None:
    required_phrases = [
        "不重复报告 Verible 已报问题",
        "residual_candidates 只是提示，不是结论",
        "candidate_only: true",
        "只有代码里明确出现握手/状态/跨域迹象时，才允许上升到协议级或 CDC 级问题",
        "finding_kind: diagnostic",
        "不要包装成工程风险",
    ]

    for phrase in required_phrases:
        assert phrase in FILE_REVIEW_PROMPT


def test_file_review_prompt_covers_high_value_rtl_risks() -> None:
    expected_topics = [
        "时序语义错误",
        "组合逻辑完备性问题",
        "Reset 设计风险",
        "CDC/异步输入风险",
        "宽度/符号位风险",
        "FSM 风险",
        "仿真/综合不一致风险",
    ]

    for topic in expected_topics:
        assert topic in FILE_REVIEW_PROMPT


def test_system_prompt_expands_strict_rtl_checklist_topics() -> None:
    expected_topics = [
        "异步复位释放同步",
        "reset domain crossing",
        "部分寄存器复位、部分不复位",
        "复位极性混用",
        "非法状态恢复",
        "隐式截断/扩展",
        "signed/unsigned 混算",
        "单 bit/多 bit 跨域",
        "valid/ready",
        "背压丢数据",
        "X/Z",
        "==/!=",
        "===/!==",
        "full_case/parallel_case",
        "组合逻辑生成或门控时钟",
        "casex/casez",
        "未初始化寄存器",
        "端口位宽/方向",
        "计数器 off-by-one",
    ]

    for topic in expected_topics:
        assert topic in SYSTEM_PROMPT


def test_file_review_prompt_declares_protocol_and_boundary_constraints() -> None:
    required_phrases = [
        "req/ack",
        "pulse 跨域",
        "参数覆盖后的宽度变化",
        "跨文件、宏展开、复杂参数化",
        "candidate_only: true",
        "deadlock",
        "livelock",
        "FIFO",
        "RAM",
        "同址读写碰撞",
        "$clog2",
        "generate",
        "clock gating",
    ]

    for phrase in required_phrases:
        assert phrase in FILE_REVIEW_PROMPT


def test_system_prompt_covers_rdc_fifo_x_and_parameter_boundaries() -> None:
    required_phrases = [
        "RDC",
        "异步复位跨多个时钟域传播",
        "FIFO",
        "RAM",
        "X 传播",
        "仿真 optimistic / pessimistic",
        "$clog2",
        "零宽或负宽",
    ]

    for phrase in required_phrases:
        assert phrase in SYSTEM_PROMPT

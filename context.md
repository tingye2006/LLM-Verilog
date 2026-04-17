# 当前项目上下文

本文档用于帮助后续 agent 快速理解这个仓库当前已经完成了什么、还没完成什么、目前卡在哪里，以及下一步最值得优先做什么。

更新时间：2026-04-15

## 1. 项目目标

当前项目不是“Verilog 编译报错翻译器”，而是一个：

- 面向 Verilog / RTL 的风险审查系统
- 重点发现“能编译但存在工程风险”的问题
- 目标架构是：
  - `Verible lint` 负责基础、确定性的工具诊断
  - `LLM` 负责解释工具结果，并发现 Verible 未覆盖的更高层风险
  - 文本规则层只做辅助候选、上下文切分和兜底

当前前端不是主优先级，核心是先把后端链路做扎实。

## 2. 当前已经完成的事情

### 2.1 基础工程骨架

已经具备这些基础模块：

- `src/verilog_review/config.py`
  - 支持 YAML 配置加载
  - 支持 `openai / output / verible / rules`
- `src/verilog_review/models.py`
  - 定义了配置对象、候选 finding、审查结果、报告结果
- `src/verilog_review/cli.py`
  - 支持 `python -m verilog_review <source> --config config.yaml`
- `src/verilog_review/reporting.py`
  - 能输出 `report.json` 和 `report.md`

### 2.2 Verible 接入

Verible 已经不是“预留接口”，而是已经接进当前代码路径：

- `pipeline.py` 中会优先尝试收集 Verible lint 结果
- `config.yaml` 中已经写入本机可执行路径：
  - `E:\university learning resource\verible-v0.0-4053-g89d4d98a-win64\verible-verilog-lint.exe`
- 当前程序已经实际调用过这个路径，并能产出 Verible finding

当前 Verible 相关逻辑包括：

- 配置优先，PATH 兜底
- 超时、不可用、调用失败会记录到 `degraded_files`
- lint 输出会被解析为结构化 candidate

### 2.3 LLM 调用与安全边界

已经完成：

- OpenAI Responses 风格调用
- `base_url + wire_api` 兼容中转站
- evidence 越界防护
- 超长 `snippet/context_text` 截断

新增完成的一点：

- `reviewer.py` 现在已经支持“文件级 residual 审查”
- 也就是：LLM 可以一次看到
  - 当前文件源码
  - Verible 已报问题
  - residual 候选
- 再返回“Verible 未报出的新增问题”

### 2.4 报告输出

当前报告已经支持按来源分组：

- `verible_findings`
- `llm_findings`
- `fallback_findings`

这意味着报告层已经能体现：

- 哪些问题是工具发现的
- 哪些问题是 LLM 新发现的
- 哪些结果只是 fallback 兜底

### 2.5 测试基础

当前仓库已经有比较完整的测试骨架：

- `tests/test_config.py`
- `tests/test_pipeline.py`
- `tests/test_prefilter.py`
- `tests/test_reviewer.py`
- `tests/test_verible.py`
- `tests/test_streamlit_app.py`

已经覆盖过的能力包括：

- 配置加载
- Verible 路径优先级
- Verible 不可用/超时降级
- evidence 越界防护
- 超长上下文截断
- pipeline 分来源输出
- 去重逻辑
- Streamlit smoke

## 3. 当前没有完成或没有完全完成的事情

### 3.1 “LLM 主导、Verible 辅助”主链路已经落地

当前主链路已经从“有 residual candidate 才调用 LLM”调整为“每个文件都优先进行文件级 LLM 审查”：

- LLM 会看到整份文件源码
- LLM 会看到 Verible 已报问题，并被要求不要重复报告
- LLM 会看到 residual candidates，但它们只是提示，不是结论
- 即使 residual candidates 为空，LLM 仍然可以发现 Verible 未覆盖的新增工程风险
- Verible finding 仍保留为 `diagnostic`，用于基础确定性诊断和辅助解释

换句话说，当前链路已经达到本阶段目标：

- `Verible 工具诊断 + LLM 文件级主审查 + 文本 residual hints 兜底/提示`

还没有做的是更复杂的“两阶段 LLM 审查”：

- 先做全局结构摘要
- 再按模块/always block/接口协议做局部精审
- 对超长文件做更智能的切片和上下文拼接

### 3.2 Verible 解析还比较脆弱

当前 Verible 诊断解析主要还是基于常见文本输出做正则抽取。

这意味着：

- 对当前版本 Verible 基本可用
- 但如果输出格式变化，规则名或 message 解析可能要再适配

### 3.3 前端不是当前重点

已经有轻量 Streamlit 骨架，但当前不作为主优先级。

目前前端定位只能算：

- 报告查看器 / 轻展示壳

而不是完整的交互式审查台。

## 4. 当前明确未做的事情

这些事情目前还没有真正完成：

- `verible-verilog-syntax` AST 深集成
- 复杂 CDC / 形式化级跨时钟分析
- 真正成熟的“全局结构摘要 + 局部精审”两阶段 LLM 审查
- 更细粒度的 Verible severity 映射
- 完整的前端产品化工作台

## 5. 当前已知问题

这是最重要的一节，因为后续 agent 应该先看这里。

### 5.1 当前测试基线已经全绿

最近一次重新运行：

```bash
pytest -q
```

结果为：

- `35 passed`

这说明当前基础链路、prompt 约束、Verible 分组、LLM 文件级主审查、fallback、报告输出和 Streamlit smoke 都处于可验证状态。

### 5.2 已处理的两个历史回归

之前记录的两个回归已经处理：

- Markdown 报告测试里误断言了乱码版“风险摘要”，现在改为断言正常中文标题
- “无风险样例”测试显式关闭 Verible，以避免本机 Verible style diagnostic 影响文本/报告层的无发现统计

当前决策：

- Verible 结果继续进入 `diagnostic_findings`
- LLM 发现的新问题进入 `risk_findings`
- OpenAI 不可用时，文本候选仍会生成 fallback risk
- 没有文本候选且 LLM 不可用时，不凭空生成 fallback finding

## 6. 当前配置状态

### 6.1 本地 Verible 配置

当前 `config.yaml` 已配置：

- `verible.enabled: true`
- `verible.prefer_lint: true`
- `verible.lint_binary: E:\university learning resource\verible-v0.0-4053-g89d4d98a-win64\verible-verilog-lint.exe`

### 6.2 OpenAI 配置

当前 `config.yaml` 中包含本地 API key 和中转配置。

后续 agent 注意：

- 这是本地敏感配置
- 不应在文档、报告或提交说明中重复暴露真实 key
- 如果要改配置逻辑，应尽量兼容 `api_key` 和 `api_key_env`

## 7. 当前推荐的下一步顺序

如果要继续修改，我建议后续 agent 优先这样推进：

1. 继续细化 Verible style finding 的处理策略
   - 全保留
   - 只保留风险相关 rule
   - 或者单独分组展示为 style/tool diagnostics

2. 增加更多课程设计/老师可能给出的 Verilog 样例
   - 正常 RTL
   - 能编译但有工程风险的 RTL
   - Verible 能抓到的问题
   - 只有 LLM 文件级审查更容易抓到的问题

3. 设计“全局结构摘要 + 局部精审”两阶段 LLM 审查
   - 当前已经是文件级主审查
   - 下一步可以解决超长文件和复杂模块的上下文组织问题

4. 最后再考虑前端
   - 因为当前前端只是包装，不是核心矛盾

## 7.5 下一阶段 Prompt 增强方向

本轮已明确：Prompt 需要从“泛化风险类别”升级为“严苛 RTL 设计师检查清单”，但仍保持低误报和证据优先。

增强原则：

- 继续坚持 `Verible 做确定性诊断 + LLM 做高价值工程风险补充`
- 不让 LLM 把纯 style、命名、排版问题包装成 RTL 风险
- 没有直接代码证据，不输出硬结论
- 跨文件、宏展开、复杂参数化、generate 展开后才能确认的问题，只能保守表述；必要时标 `candidate_only: true`
- CDC、协议、跨模块集成问题只有在代码中明确出现迹象时才允许上升，不声称完成形式化证明

建议写入 prompt 的严苛审查项包括：

- Reset：异步复位释放同步、复位极性混用、关键寄存器未复位、复位与 enable 优先级错误
- FSM：非法状态恢复、状态编码宽度、默认分支安全性、状态转移卡死、`case/unique/priority case` 误用
- 位宽与算术：隐式截断/扩展、`signed/unsigned` 混算、比较/移位宽度、拼接切片边界、计数器 off-by-one、溢出回绕意图不明
- CDC/协议：单 bit/多 bit 跨域、pulse 跨域、异步输入直接采样、`valid/ready` 数据保持、背压丢数据、`req/ack` 不配对
- 仿真/综合不一致：`initial/#delay/force`、`casex/casez`、未初始化寄存器、X 传播/乐观-悲观差异
- 模块接口/参数化：端口位宽/方向、参数覆盖后的宽度变化、实例连接遗漏

## 7.6 严苛 RTL 设计师视角下当前仍未覆盖的缺口

虽然 prompt 已经有 7 个大类，但如果从更严苛的 Verilog/RTL 设计审查角度看，还存在这些缺口：

- 缺少对 Reset 子问题的展开，尤其是异步复位释放同步与“部分寄存器复位、部分不复位”的风险表达
- 缺少对 FSM 健壮性的显式约束，当前容易只报“状态机可疑”，但不指出非法状态恢复、默认分支安全性、编码宽度等关键点
- 缺少位宽/符号位/算术边界的结构化清单，这类问题往往能编译通过，但极容易在综合或仿真中埋雷
- 缺少握手协议类风险的明确提示，尤其是 `valid/ready`、`req/ack`、背压保持、单周期 pulse 传播
- CDC 相关边界虽然有免责声明，但还没有把“单 bit/多 bit 跨域、pulse 跨域、异步输入直接采样”这些常见严苛审查点写清楚
- 缺少模块接口与参数化集成问题的明确提醒，尤其是端口方向/位宽不匹配、参数覆盖后位宽变化
- 缺少对仿真/综合不一致风险的细化提示，例如 `initial/#delay/force`、`casex/casez`、未初始化寄存器、X 传播

这些检查点已经写入 prompt。后续如果继续推进，需要重点验证它们在真实 Verilog 样例上的召回率和误报率，而不是只继续扩写 prompt。

## 8. 后续 agent 建议先读哪些文件

建议按这个顺序阅读：

1. `src/verilog_review/pipeline.py`
2. `src/verilog_review/reviewer.py`
3. `src/verilog_review/reporting.py`
4. `src/verilog_review/prompt_pack.py`
5. `src/verilog_review/prefilter.py`
6. `tests/test_pipeline.py`
7. `tests/test_reviewer.py`
8. `tests/test_verible.py`
9. `config.yaml`
10. `README.md`

## 9. 一句话总结当前状态

当前仓库已经从“文本规则主导 + LLM 解释”推进到了“LLM 文件级主审查 + Verible 辅助诊断 + 文本 residual hints 兜底”的阶段；当前测试基线为 `35 passed`，下一步最值得做的是补充真实 Verilog 样例并评估 LLM 主审查的召回率与误报率。

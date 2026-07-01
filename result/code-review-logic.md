# codei-rfc-auditor 项目运行逻辑与架构说明

## 1. 架构定位

本项目已经从“Python CLI + 外部 LLM API Judge/Verifier”调整为“opencode subagent + 本地证据流水线”架构。

主入口是：

```text
work/skills/codei-rfc-auditor.md
```

`work/codei-agent` 不再作为用户主入口，也不再要求配置远程模型 API。它只保留确定性能力：

- RFC/设计文档切片。
- 代码地图扫描。
- 候选证据包生成。
- 缺失能力 absence evidence。
- 报告辅助写出。
- golden 自验证。

真正的 Judge/Verifier 式推理由 opencode 调用 subagent 时在当前上下文中完成，不由项目代码发起远程 API 请求。

## 2. 运行入口

平台读取根目录 `INSTRUCTION.md` 后，应调用：

```text
work/skills/codei-rfc-auditor.md
```

推荐调用目标：

```text
调用 codei-rfc-auditor subagent，审计 f-stack 与 work/codei-agent/references/rfc，
输出 result/f-stack-audit.md、result/f-stack-audit.json、result/golden-eval.md、
result/golden-eval.json 和 result/output.md。
```

如果需要刷新本地证据，可由 subagent 调用本地无 API 证据命令：

```powershell
cd work/codei-agent
python -m memoli_agent.audit run --repo ../../f-stack --docs references/rfc --mode balanced --out ../../result/f-stack-audit-offline.md --json-out ../../result/f-stack-audit-offline.json --golden ../../result/issues
```

该命令只生成本地证据和离线报告，不调用外部模型 API。

## 3. 数据流

整体数据流如下：

```text
RFC/设计文档
  -> spec chunks
  -> spec retriever

目标代码仓
  -> code map
  -> code refs / context refs / absence refs

协议行为模板
  -> candidate evidence packages
  -> opencode subagent Judge
  -> opencode subagent Verifier
  -> consistency review
  -> report + golden self-evaluation
```

候选证据包不是最终 issue。它只是提供规范证据、代码证据、上下文证据和可能反证，供 subagent 判断是否应进入 `issues` 或 `review_issues`。

## 4. 证据包组成

每个候选证据包通常包含：

- `candidate_id`
- `topic`
- `title`
- `spec_refs`
- `code_refs`
- `context_refs`
- `counter_refs`
- `absence_refs`
- `evidence_slots`
- `evidence_completeness`

`spec_refs` 来自 RFC chunk；`code_refs` 是主代码证据；`context_refs` 补充宏、静态变量、调用点、helper 和注释；`absence_refs` 用于 DHCPv6 这类能力缺失问题。

## 5. Subagent 判断规则

`codei-rfc-auditor` 以两阶段方式判断候选：

1. Judge：判断候选是否构成规范与实现不一致。
2. Verifier：复核规范引用、代码事实、配置开关、替代路径和反证。

输出策略：

- 证据充分且无反证：进入 `issues`。
- 静态链路可疑但证据不完整：进入 `review_issues`。
- 证据弱或需要进一步定位：进入 `review_candidates`。
- 明确误报、语义矛盾或被反证：进入 `filtered_candidates`。

MLD/KNI 这类跨文件链路应优先作为 `routing_behavior_review` 进入人工复核；Proxy unsolicited NA 这类 `MAY` 能力缺失应标注为 `optional_capability_gap`；DHCPv6 缺失应标注为 `scope_dependent_feature_gap`。

## 6. Golden 自验证

`result/issues` 是赛方标准答案目录，只用于报告完成后的回归评估。

Golden 评估只比较：

- 标题。
- RFC。
- 文件路径。
- topic alias。
- 关键词。

它不参与候选生成、Judge 判断、Verifier 复核或最终 issue 选择。

当前自验证结果：

```text
matched: 6/6
recall: 1.0
potential false positives: 1
```

当前剩余风险是 `Neighbor Discovery fragmented packet handling` 仍作为 unmatched review issue 出现，后续应继续降级或过滤。

## 7. 无 API 安全边界

本项目不要求提交或配置：

- API key。
- base URL。
- 远程模型名称。
- `.env`。
- 私有 token。

`work/codei-agent/config.toml` 已改为本地 subagent 占位配置。项目代码不应主动调用外部 LLM API；如需模型推理，由 opencode 调用 subagent 时提供。

## 8. 提交结构

必选结构：

```text
INSTRUCTION.md
work/
  skills/codei-rfc-auditor.md
  codei-agent/
result/
  output.md
logs/
  interaction.md
  trace/
```

可选结构：

```text
result/screenshot/
problem_statement/
```

本项目不使用自行出题，因此不需要 `problem_statement/`。

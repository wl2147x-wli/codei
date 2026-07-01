# 本地证据自验证记录

## 架构说明

当前作品以 opencode subagent 形式交付：

```text
work/skills/codei-rfc-auditor.md
```

`work/codei-agent` 只作为本地证据工具，不主动调用外部模型 API。

## 本地证据命令

```powershell
cd work/codei-agent
python -m memoli_agent.audit run --repo ../../f-stack --docs references/rfc --mode balanced --out ../../result/f-stack-audit-offline.md --json-out ../../result/f-stack-audit-offline.json --golden ../../result/issues
```

该命令用于生成：

- RFC chunks
- code map
- candidate evidence packages
- offline report
- golden self-evaluation

## 当前结果摘要

正式自验证结果见：

```text
result/golden-eval.md
result/output.md
```

当前 `golden-eval.md` 显示：

```text
matched: 6/6
recall: 1.0
potential false positives: 1
```

剩余风险：`Neighbor Discovery fragmented packet handling` 仍需继续降级或过滤。

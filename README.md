# codei-rfc-auditor

`codei-rfc-auditor` 是一个 opencode subagent，用于检查代码实现与 RFC/设计文档之间的不一致问题。

主入口：

```text
INSTRUCTION.md
work/skills/codei-rfc-auditor.md
```

本项目不要求配置外部模型 API，不提交 API key，也不由项目代码主动调用远程 LLM 服务。opencode 调用 subagent 时提供推理能力；`work/codei-agent` 只作为本地证据构建工具。

## 目录

```text
INSTRUCTION.md
work/
  skills/codei-rfc-auditor.md
  codei-agent/
result/
  output.md
  f-stack-audit.md
  f-stack-audit.json
  golden-eval.md
  golden-eval.json
logs/
  interaction.md
  trace/
```

## 使用方式

请从 `INSTRUCTION.md` 开始。平台或 opencode 应调用：

```text
work/skills/codei-rfc-auditor.md
```

默认审计对象是提交根目录下的 `f-stack`，默认规范文档位于：

```text
work/codei-agent/references/rfc
```

## 本地证据工具

如需刷新候选证据包，可使用 `work/codei-agent` 的本地无 API 命令。该命令只生成证据和离线报告：

```powershell
cd work/codei-agent
python -m memoli_agent.audit run --repo ../../f-stack --docs references/rfc --mode balanced --out ../../result/f-stack-audit-offline.md --json-out ../../result/f-stack-audit-offline.json --golden ../../result/issues
```

最终判断和报告整理由 `codei-rfc-auditor` subagent 完成。

## 自验证

当前自验证记录位于：

```text
result/golden-eval.md
result/output.md
```

当前结果覆盖 6 个 golden issue，仍有 1 个 potential false positive 需要后续继续过滤。

# 打包说明

## 目标

本作品按 opencode subagent 形态提交，不要求外部 API 调用。

提交根目录：

```text
01_03_熬夜蒸馏组/
```

平台入口：

```text
INSTRUCTION.md
```

opencode subagent 入口：

```text
work/skills/codei-rfc-auditor.md
```

## 必选目录与文件

- `INSTRUCTION.md`
- `work/`
- `work/skills/codei-rfc-auditor.md`
- `work/codei-agent/`
- `result/output.md`
- `logs/interaction.md`
- `logs/trace/`

## 输出记录

- `result/f-stack-audit.md`
- `result/f-stack-audit.json`
- `result/golden-eval.md`
- `result/golden-eval.json`
- `result/code-review-logic.md`

## 安全排除项

提交包不应包含：

- API key 或 token
- `.env`
- `.git/`
- 本地虚拟环境
- `__pycache__/`
- `work/codei-agent/workspace/`
- 私有模型配置

`work/codei-agent/config.toml` 已脱敏为本地 subagent 占位配置。

## 运行原则

- `codei-rfc-auditor` 由 opencode 调用。
- 项目代码只生成本地证据，不主动调用外部 LLM API。
- `result/issues` 仅用于自验证，不参与审计判断。

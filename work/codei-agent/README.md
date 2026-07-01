# codei-agent local evidence tools

`work/codei-agent` is the deterministic local evidence tool used by the
`codei-rfc-auditor` opencode subagent.

It is not the primary user-facing entry point. The primary entry is:

```text
../../INSTRUCTION.md
../skills/codei-rfc-auditor.md
```

## Purpose

This package can build:

- RFC/spec chunks.
- Code maps.
- Candidate evidence packages.
- Absence evidence for capability gaps.
- Offline reports.
- Golden self-verification reports.

It does not require external model API configuration for the submitted
subagent workflow.

## Local Evidence Command

```powershell
python -m memoli_agent.audit run --repo ../../f-stack --docs references/rfc --mode balanced --out ../../result/f-stack-audit-offline.md --json-out ../../result/f-stack-audit-offline.json --golden ../../result/issues
```

The command writes local evidence and offline summaries. opencode performs the
final Judge/Verifier-style reasoning through `codei-rfc-auditor`.

## Safety

Do not place API keys, tokens, `.env` files, private configuration, virtual
environments, or generated `workspace/` caches in the submission package.

"""Markdown/JSON 审计报告输出。"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from memoli_agent.audit.io import write_json


def write_reports(
    result: dict[str, Any],
    markdown_out: Path,
    json_out: Path,
    *,
    mode: str,
    repo: Path,
    golden_eval: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """写出 Markdown 和 JSON 报告。"""

    raw_issues = _issues(result, status="issue")
    raw_review_issues = _issues(result, status="review_issue")
    issues, review_issues, merged_candidates = _dedupe_reported_issues(
        raw_issues + raw_review_issues
    )
    reviews = _by_status(result, "review")
    filtered = _by_status(result, "filtered")
    guard_adjusted = _guard_adjusted(result)
    schema_conflicts = _schema_conflicts(result)
    guard_category_counts = _guard_category_counts(guard_adjusted, schema_conflicts)
    optional_count = sum(1 for issue in issues + review_issues if issue.get("optional_capability"))
    payload = {
        "summary": {
            "mode": mode,
            "repo": str(repo),
            "issue_count": len(issues),
            "review_issue_count": len(review_issues),
            "deduped_issue_count": len(issues) + len(review_issues),
            "merged_candidate_count": len(merged_candidates),
            "guard_adjusted_count": len(guard_adjusted),
            "schema_conflict_count": len(schema_conflicts),
            "guard_category_counts": guard_category_counts,
            "optional_capability_count": optional_count,
            "review_candidate_count": len(reviews),
            "filtered_candidate_count": len(filtered),
            "evaluated_count": result.get("evaluated_count", 0),
            "skipped_count": result.get("skipped_count", 0),
        },
        "issues": issues,
        "review_issues": review_issues,
        "merged_candidates": merged_candidates,
        "guard_adjusted_candidates": guard_adjusted,
        "schema_conflict_candidates": schema_conflicts,
        "review_candidates": reviews,
        "filtered_candidates": filtered,
    }
    if golden_eval is not None:
        payload["golden_evaluation"] = golden_eval
        payload["summary"]["golden_matched_count"] = golden_eval.get("summary", {}).get(
            "matched_count", 0
        )
        payload["summary"]["golden_recall"] = golden_eval.get("summary", {}).get(
            "recall", 0
        )
    write_json(json_out, payload)
    markdown_out.parent.mkdir(parents=True, exist_ok=True)
    markdown_out.write_text(_markdown(payload), encoding="utf-8")
    return payload


def _issues(result: dict[str, Any], *, status: str) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for item in result.get("results", []):
        if item.get("final") != status:
            continue
        candidate = item["candidate"]
        judge = item["judge"]
        prefix = "ISSUE" if status == "issue" else "REVIEW"
        issues.append(
            {
                "id": f"{prefix}-{len(issues) + 1:03d}",
                "title": judge.get("title") or candidate.get("title"),
                "topic": candidate.get("topic"),
                "issue_type": _issue_type(candidate),
                "severity": _issue_severity(judge, candidate),
                "confidence": _issue_confidence(
                    judge,
                    candidate,
                    item.get("consistency_guard", {}),
                ),
                "claim": _issue_claim(judge, candidate),
                "spec_obligation": _issue_spec_obligation(judge, candidate),
                "implementation_behavior": judge.get("implementation_behavior", ""),
                "mismatch_reason": _issue_mismatch_reason(
                    judge,
                    candidate,
                    item.get("consistency_guard", {}),
                ),
                "evidence_quality": judge.get("evidence_quality", "partial"),
                "counter_evidence": item.get("verifier", {}).get("counter_evidence", []),
                "spec_refs": candidate.get("spec_refs", []),
                "code_refs": candidate.get("code_refs", []),
                "context_refs": candidate.get("context_refs", []),
                "counter_refs": candidate.get("counter_refs", []),
                "absence_refs": candidate.get("absence_refs", []),
                "evidence_slots": candidate.get("evidence_slots", {}),
                "candidate_id": candidate.get("candidate_id"),
                "consistency_guard": item.get("consistency_guard", {}),
                "normative_strength": _normative_strength(candidate),
                "optional_capability": _optional_capability(candidate),
                "audit_status": status,
                "reasoning": judge.get("reasoning", ""),
                "verifier_result": item.get("verifier", {}),
            }
        )
    return issues


def _guard_adjusted(result: dict[str, Any]) -> list[dict[str, Any]]:
    adjusted: list[dict[str, Any]] = []
    for item in result.get("results", []):
        guard = item.get("consistency_guard", {})
        if not guard.get("triggered"):
            continue
        adjusted.append(_candidate_summary(item, guard))
    return adjusted


def _schema_conflicts(result: dict[str, Any]) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    for item in result.get("results", []):
        guard = item.get("consistency_guard", {})
        if not guard.get("schema_conflict"):
            continue
        conflicts.append(_candidate_summary(item, guard))
    return conflicts


def _candidate_summary(item: dict[str, Any], guard: dict[str, Any]) -> dict[str, Any]:
    candidate = item.get("candidate", {})
    judge = item.get("judge", {})
    return {
        "candidate_id": candidate.get("candidate_id"),
        "topic": candidate.get("topic"),
        "title": candidate.get("title"),
        "decision": judge.get("decision"),
        "confidence": judge.get("confidence"),
        "original_final": guard.get("original_final"),
        "adjusted_final": guard.get("adjusted_final"),
        "category": guard.get("category", "none"),
        "reason": guard.get("reason"),
    }


def _guard_category_counts(
    guard_adjusted: list[dict[str, Any]],
    schema_conflicts: list[dict[str, Any]],
) -> dict[str, int]:
    counts: dict[str, int] = {}
    seen: set[str] = set()
    for item in guard_adjusted + schema_conflicts:
        item_id = str(item.get("candidate_id", ""))
        if item_id in seen:
            continue
        seen.add(item_id)
        category = str(item.get("category") or "schema_conflict")
        counts[category] = counts.get(category, 0) + 1
    return counts


def _normative_strength(candidate: dict[str, Any]) -> str:
    topic = str(candidate.get("topic", ""))
    if topic == "proxy_na_unsolicited":
        return "MAY"
    if topic == "dhcpv6_capability":
        return "scope_dependent_feature_gap"
    levels: set[str] = set()
    for ref in candidate.get("spec_refs", []):
        if not isinstance(ref, dict):
            continue
        for level in ref.get("normative_level", []):
            levels.add(str(level).upper())
        text = str(ref.get("text", "")).upper()
        for level in ("MUST", "SHOULD", "MAY"):
            if level in text:
                levels.add(level)
    if "MUST" in levels:
        return "MUST"
    if "SHOULD" in levels:
        return "SHOULD"
    if "MAY" in levels:
        return "MAY"
    return "unknown"


def _optional_capability(candidate: dict[str, Any]) -> bool:
    return bool(candidate.get("optional_capability")) or str(candidate.get("topic")) == "proxy_na_unsolicited"


def _issue_type(candidate: dict[str, Any]) -> str:
    topic = str(candidate.get("topic", ""))
    if topic == "proxy_na_unsolicited":
        return "optional_capability_gap"
    if topic == "dhcpv6_capability":
        return "scope_dependent_feature_gap"
    if topic == "mld_kni_routing":
        return "routing_behavior_review"
    return "normative_violation"


def _issue_severity(judge: dict[str, Any], candidate: dict[str, Any]) -> str:
    severity = str(judge.get("severity", "medium") or "medium").strip().lower()
    if _optional_capability(candidate):
        return severity if severity in {"low", "informational", "info"} else "low"
    if str(candidate.get("topic", "")) == "dhcpv6_capability":
        return severity if severity in {"low", "medium", "informational", "info"} else "medium"
    if str(candidate.get("topic", "")) == "mld_kni_routing":
        return severity if severity in {"low", "medium", "informational", "info"} else "medium"
    return severity


def _issue_confidence(
    judge: dict[str, Any],
    candidate: dict[str, Any],
    guard: dict[str, Any],
) -> float:
    try:
        confidence = float(judge.get("confidence", 0) or 0)
    except (TypeError, ValueError):
        confidence = 0.0
    if (
        str(candidate.get("topic", "")) == "mld_kni_routing"
        and guard.get("category") == "evidence_chain_review"
    ):
        return min(confidence, 0.75)
    return confidence


def _issue_claim(judge: dict[str, Any], candidate: dict[str, Any]) -> str:
    if str(candidate.get("topic", "")) == "dhcpv6_capability":
        return (
            "仓库扫描范围内未发现 DHCPv6 client/server capability，"
            "需要确认产品范围是否要求内置支持。"
        )
    return str(judge.get("claim", ""))


def _issue_spec_obligation(judge: dict[str, Any], candidate: dict[str, Any]) -> str:
    if str(candidate.get("topic", "")) == "dhcpv6_capability":
        return "RFC 8415 定义 DHCPv6 client/server 配置交换能力；当前仓库范围内未发现对应实现。"
    return str(judge.get("spec_obligation", ""))


def _issue_mismatch_reason(
    judge: dict[str, Any],
    candidate: dict[str, Any],
    guard: dict[str, Any] | None = None,
) -> str:
    guard = guard or {}
    if (
        str(candidate.get("topic", "")) == "mld_kni_routing"
        and guard.get("category") == "evidence_chain_review"
    ):
        return (
            "Static evidence suggests MLD/ICMPv6 multicast traffic may be classified as "
            "FILTER_MULTI and routed toward KNI before the FreeBSD MLD handler is shown; "
            "the remaining FILTER_MULTI continuation needs human confirmation."
        )
    if str(candidate.get("topic", "")) == "dhcpv6_capability":
        return (
            "这是范围相关的 feature gap：静态 absence evidence 支持仓库内缺少 DHCPv6 能力，"
            "但是否必须内置仍取决于产品边界和外部组件假设。"
        )
    return str(judge.get("mismatch_reason", ""))


def _dedupe_reported_issues(
    reported: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for issue in reported:
        groups.setdefault(_issue_dedupe_key(issue), []).append(issue)

    kept: list[dict[str, Any]] = []
    merged: list[dict[str, Any]] = []
    for issues in groups.values():
        ranked = sorted(issues, key=_issue_rank, reverse=True)
        winner = dict(ranked[0])
        duplicates = ranked[1:]
        if duplicates:
            winner["merged_from"] = [
                {
                    "id": duplicate.get("id"),
                    "candidate_id": duplicate.get("candidate_id"),
                    "title": duplicate.get("title"),
                    "confidence": duplicate.get("confidence"),
                    "audit_status": duplicate.get("audit_status"),
                }
                for duplicate in duplicates
            ]
            merged.extend(winner["merged_from"])
        kept.append(winner)

    kept.sort(key=_issue_rank, reverse=True)
    issues: list[dict[str, Any]] = []
    review_issues: list[dict[str, Any]] = []
    for issue in kept:
        if issue.get("audit_status") == "issue":
            issue["id"] = f"ISSUE-{len(issues) + 1:03d}"
            issues.append(issue)
        else:
            issue["id"] = f"REVIEW-{len(review_issues) + 1:03d}"
            review_issues.append(issue)
    return issues, review_issues, merged


def _issue_rank(issue: dict[str, Any]) -> tuple[int, int, float, int]:
    status_rank = 2 if issue.get("audit_status") == "issue" else 1
    quality_rank = {"complete": 3, "partial": 2, "weak": 1}.get(
        str(issue.get("evidence_quality", "")).lower(),
        0,
    )
    evidence_count = (
        len(issue.get("code_refs", []))
        + len(issue.get("context_refs", []))
        + len(issue.get("absence_refs", []))
    )
    return (
        status_rank,
        quality_rank,
        float(issue.get("confidence", 0) or 0),
        evidence_count,
    )


def _issue_dedupe_key(issue: dict[str, Any]) -> str:
    topic = str(issue.get("topic", ""))
    if topic in {
        "ipv6_fragment_header_walk",
        "proxy_na_random_delay",
        "proxy_na_unsolicited",
        "dhcpv6_capability",
        "mld_kni_routing",
        "nd_option_parsing",
    }:
        return topic
    code_key = "|".join(
        sorted(
            f"{ref.get('path')}:{ref.get('symbol')}"
            for ref in issue.get("code_refs", [])[:3]
            if isinstance(ref, dict)
        )
    )
    claim = _normalize_text(
        str(issue.get("claim") or issue.get("title") or issue.get("mismatch_reason") or "")
    )
    return f"{topic}:{code_key}:{claim[:80]}"


def _normalize_text(text: str) -> str:
    return " ".join(re.findall(r"[A-Za-z0-9_]+", text.lower()))


def _by_status(result: dict[str, Any], status: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in result.get("results", []):
        if item.get("final") == status:
            items.append(
                {
                    "candidate_id": item.get("candidate", {}).get("candidate_id"),
                    "topic": item.get("candidate", {}).get("topic"),
                    "title": item.get("candidate", {}).get("title"),
                    "judge": item.get("judge", {}),
                    "verifier": item.get("verifier", {}),
                }
            )
    return items


def _markdown(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# codei-agent 审计报告",
        "",
        "## 摘要",
        "",
        f"- mode: `{summary['mode']}`",
        f"- repo: `{summary['repo']}`",
        f"- high confidence issues: {summary['issue_count']}",
        f"- review issues: {summary.get('review_issue_count', 0)}",
        f"- merged duplicates: {summary.get('merged_candidate_count', 0)}",
        f"- guard adjusted candidates: {summary.get('guard_adjusted_count', 0)}",
        f"- schema conflicts: {summary.get('schema_conflict_count', 0)}",
        f"- guard categories: `{summary.get('guard_category_counts', {})}`",
        f"- optional capability issues: {summary.get('optional_capability_count', 0)}",
        f"- review candidates: {summary['review_candidate_count']}",
        f"- filtered candidates: {summary['filtered_candidate_count']}",
        f"- evaluated candidates: {summary['evaluated_count']}",
        f"- skipped candidates: {summary['skipped_count']}",
        "",
        "## 高置信 Issue",
        "",
    ]
    if not payload["issues"]:
        lines.append("暂无 verifier 通过的高置信 issue。")
        lines.append("")
    for issue in payload["issues"]:
        lines.extend(_issue_markdown(issue))

    lines.extend(["## 中高置信待复核 Issue", ""])
    if not payload.get("review_issues"):
        lines.extend(["暂无中高置信待复核 issue。", ""])
    for issue in payload.get("review_issues", []):
        lines.extend(_issue_markdown(issue))

    if payload.get("golden_evaluation"):
        lines.extend(_golden_markdown(payload["golden_evaluation"]))

    lines.extend(["## 语义冲突/降级候选", ""])
    if not payload.get("guard_adjusted_candidates") and not payload.get("schema_conflict_candidates"):
        lines.extend(["暂无语义冲突或 guard 降级候选。", ""])
    for item in payload.get("guard_adjusted_candidates", []):
        lines.append(
            f"- `{item.get('candidate_id')}` {item.get('title')} "
            f"{item.get('original_final')} -> {item.get('adjusted_final')}: "
            f"{item.get('category')} / {item.get('reason')}"
        )
    for item in payload.get("schema_conflict_candidates", []):
        if item in payload.get("guard_adjusted_candidates", []):
            continue
        lines.append(
            f"- `{item.get('candidate_id')}` {item.get('title')} schema_conflict: "
            f"{item.get('category')} / {item.get('reason')}"
        )
    lines.append("")

    lines.extend(["## 待复核候选", ""])
    if not payload["review_candidates"]:
        lines.extend(["暂无待复核候选。", ""])
    for item in payload["review_candidates"]:
        lines.append(
            f"- `{item['candidate_id']}` {item['title']} "
            f"({item.get('judge', {}).get('decision', 'unknown')}, "
            f"confidence={item.get('judge', {}).get('confidence', 0)})"
        )
    lines.extend(["", "## 被过滤候选", ""])
    if not payload["filtered_candidates"]:
        lines.extend(["暂无被过滤候选。", ""])
    for item in payload["filtered_candidates"][:50]:
        lines.append(
            f"- `{item['candidate_id']}` {item['title']} "
            f"({item.get('judge', {}).get('decision', 'unknown')})"
        )
    lines.append("")
    return "\n".join(lines)


def _issue_markdown(issue: dict[str, Any]) -> list[str]:
    lines = [
        f"### {issue['id']} {issue['title']}",
        "",
        f"- topic: `{issue['topic']}`",
        f"- issue_type: `{issue.get('issue_type', 'normative_violation')}`",
        f"- severity: `{issue['severity']}`",
        f"- confidence: `{issue['confidence']}`",
        f"- evidence_quality: `{issue.get('evidence_quality', 'partial')}`",
        f"- normative_strength: `{issue.get('normative_strength', 'unknown')}`",
        f"- optional_capability: `{issue.get('optional_capability', False)}`",
        "",
        "**结论**",
        "",
        str(issue.get("claim", "")).strip() or str(issue.get("title", "")).strip(),
        "",
        "**规范要求**",
        "",
        str(issue.get("spec_obligation", "")).strip() or "见规范证据。",
        "",
        "**代码行为**",
        "",
        str(issue.get("implementation_behavior", "")).strip() or "见代码证据。",
        "",
        "**规范证据**",
        "",
    ]
    for ref in issue.get("spec_refs", []):
        lines.append(
            f"- {ref.get('rfc')} {ref.get('section')} "
            f"lines {ref.get('line_start')}-{ref.get('line_end')}"
        )
    lines.extend(["", "**代码证据**", ""])
    for ref in issue.get("code_refs", []):
        lines.append(
            f"- `{ref.get('path')}` `{ref.get('symbol')}` "
            f"lines {ref.get('line_start')}-{ref.get('line_end')}"
        )
    if issue.get("context_refs"):
        lines.extend(["", "**上下文证据**", ""])
        for ref in issue.get("context_refs", []):
            lines.append(
                f"- `{ref.get('path')}` `{ref.get('symbol')}` "
                f"lines {ref.get('line_start')}-{ref.get('line_end')} "
                f"({ref.get('evidence_kind', 'context')})"
            )
    if issue.get("absence_refs"):
        lines.extend(["", "**Absence Evidence**", ""])
        for ref in issue.get("absence_refs", []):
            lines.append(
                f"- `{ref.get('path')}` `{ref.get('symbol')}` "
                f"searched={len(ref.get('searched_terms', []))} "
                f"hits={ref.get('hit_count', 0)} "
                f"protocol_hits={ref.get('protocol_hit_count', 0)}"
            )
    if issue.get("counter_refs"):
        lines.extend(["", "**候选反证/替代路径**", ""])
        for ref in issue.get("counter_refs", []):
            lines.append(
                f"- `{ref.get('path')}` `{ref.get('symbol')}` "
                f"lines {ref.get('line_start')}-{ref.get('line_end')} "
                f"({ref.get('evidence_kind', 'counter')})"
            )
    if issue.get("evidence_slots"):
        lines.extend(["", "**证据槽位**", ""])
        for slot_name, slot_status in issue.get("evidence_slots", {}).items():
            lines.append(f"- `{slot_name}`: {slot_status}")
    if issue.get("consistency_guard"):
        guard = issue.get("consistency_guard", {})
        lines.extend(["", "**ConsistencyGuard**", ""])
        lines.append(
            f"- triggered={guard.get('triggered', False)}, "
            f"schema_conflict={guard.get('schema_conflict', False)}, "
            f"original_final={guard.get('original_final')}, "
            f"adjusted_final={guard.get('adjusted_final')}"
        )
        if guard.get("reason"):
            lines.append(f"- reason: {guard.get('reason')}")
    lines.extend(
        [
            "",
            "**判断过程**",
            "",
            str(issue.get("mismatch_reason", "")).strip()
            or str(issue.get("reasoning", "")).strip()
            or "未提供。",
            "",
            "**Verifier**",
            "",
            str(issue.get("verifier_result", {}).get("notes", "")).strip() or "通过。",
            "",
            "**反证检查**",
            "",
            _counter_evidence_text(issue.get("counter_evidence", [])),
            "",
        ]
    )
    return lines


def _golden_markdown(golden_eval: dict[str, Any]) -> list[str]:
    summary = golden_eval.get("summary", {})
    lines = [
        "## Golden 回归评估",
        "",
        f"- matched: {summary.get('matched_count', 0)}/"
        f"{summary.get('golden_count', 0)}",
        f"- recall: {summary.get('recall', 0)}",
        f"- potential false positives: "
        f"{summary.get('potential_false_positive_count', 0)}",
        "",
    ]
    matches = golden_eval.get("matches", [])
    if matches:
        lines.append("**命中标准答案**")
        lines.append("")
        for match in matches:
            lines.append(
                f"- {match.get('golden_id')} `{match.get('golden_title')}` -> "
                f"{match.get('reported_id')} `{match.get('reported_title')}`"
            )
        lines.append("")
    missed = golden_eval.get("missed_golden_issues", [])
    if missed:
        lines.append("**未命中标准答案**")
        lines.append("")
        for issue in missed:
            lines.append(f"- {issue.get('id')} {issue.get('title')}")
        lines.append("")
    return lines


def _counter_evidence_text(counter_evidence: Any) -> str:
    if not counter_evidence:
        return "未发现反证。"
    if isinstance(counter_evidence, list):
        return "\n".join(f"- {item}" for item in counter_evidence) or "未发现反证。"
    return str(counter_evidence)

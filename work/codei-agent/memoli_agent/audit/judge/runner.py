"""LLM Judge/Verifier 运行器。"""

from __future__ import annotations

import json
import re
from typing import Any

from memoli_agent.audit.config import AuditMode


class JudgeRunner:
    """Compatibility placeholder for the old provider-based runner.

    External Judge/Verifier API execution is disabled in the opencode subagent
    delivery. opencode performs review from local evidence packages.
    """

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError(
            "External JudgeRunner is disabled; use the opencode "
            "codei-rfc-auditor subagent with local evidence packages."
        )

    async def evaluate(self, _candidates: list[dict[str, Any]]) -> dict[str, Any]:
        raise RuntimeError(
            "External JudgeRunner is disabled; use opencode subagent review."
        )


def _judge_prompt(candidate: dict[str, Any]) -> str:
    return (
        "请判断候选 issue 是否成立。只输出 JSON，不要输出 Markdown。\n"
        "JSON 字段：decision, confidence, severity, title, claim, spec_obligation, "
        "implementation_behavior, mismatch_reason, counter_evidence_checked, "
        "evidence_quality, reasoning, missing_evidence。\n"
        "decision 只能是 consistent / inconsistent / insufficient_evidence。\n"
        "confidence 必须是 0.0 到 1.0 的数字，不要输出 high/medium/low。\n"
        "evidence_quality 只能是 complete / partial / weak。\n"
        "必须逐条引用 evidence_slots 中已填充的证据槽位；若关键槽位缺失，"
        "必须选择 insufficient_evidence。\n"
        "absence_refs 是本地受控范围搜索摘要，可用于判断协议能力缺失；"
        "但必须说明搜索范围和可能反证。\n"
        "若候选涉及 MLD/KNI，必须按入口过滤 -> KNI enqueue -> FreeBSD MLD handler "
        "是否被绕过或受影响的链路判断。\n"
        "若证据不足，必须选择 insufficient_evidence。\n\n"
        f"候选证据包：\n{json.dumps(candidate, ensure_ascii=False, indent=2)}"
    )


def _verifier_prompt(candidate: dict[str, Any], judge: dict[str, Any]) -> str:
    return (
        "请复核 Judge 结论，重点寻找误报和反证。只输出 JSON，不要输出 Markdown。\n"
        "JSON 字段：status, passed, confidence, notes, counter_evidence, evidence_quality。\n"
        "status 只能是 passed / needs_human_review / rejected。\n"
        "confidence 必须是 0.0 到 1.0 的数字，不要输出 high/medium/low。\n"
        "只判断静态证据是否足以支撑规范不一致，不要求动态测试复现。\n"
        "当规范证据和代码事实明确、但影响范围或 RFC 解释仍有争议时，"
        "status 使用 needs_human_review，不要 rejected。\n\n"
        "必须核对：规范是否逐字支持；代码是否当前证据中存在；是否存在配置开关、"
        "替代路径、注释解释或其它反证。\n\n"
        "对静态 absence_refs，不要因没有动态测试而否决；只核对搜索范围是否足以"
        "支持候选结论。对 MAY 类问题应降低 severity，但不要仅因 MAY 自动 rejected。\n\n"
        "For dhcpv6_capability, judge whether F-Stack as an IPv6/user-space network stack "
        "contains DHCPv6 client/server capability in the scoped repository evidence. "
        "Do not reject only because DHCPv6 can be implemented by a separate user-space program; "
        "use needs_human_review when repository scope is clear but product scope is debatable.\n\n"
        "For mld_kni_routing, if static evidence shows multicast packets are classified "
        "as FILTER_MULTI before ICMPv6/MLD handling and comments or call paths indicate KNI routing, "
        "but dynamic reproduction or the complete FILTER_MULTI continuation is missing, use "
        "needs_human_review rather than rejected.\n\n"
        f"候选证据包：\n{json.dumps(candidate, ensure_ascii=False, indent=2)}\n\n"
        f"Judge 输出：\n{json.dumps(judge, ensure_ascii=False, indent=2)}"
    )


def _parse_json_response(content: str, fallback: dict[str, Any]) -> dict[str, Any]:
    text = content.strip()
    try:
        raw = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if match is None:
            raw = dict(fallback)
            raw["raw_response"] = content
            return raw
        try:
            raw = json.loads(match.group(0))
        except json.JSONDecodeError:
            raw = dict(fallback)
            raw["raw_response"] = content
            return raw
    if isinstance(raw, dict):
        return raw
    result = dict(fallback)
    result["raw_response"] = content
    return result


def _final_status(
    judge: dict[str, Any],
    verifier: dict[str, Any],
    mode: AuditMode,
    candidate: dict[str, Any] | None = None,
) -> str:
    confidence = _float(judge.get("confidence"))
    evidence_quality = str(judge.get("evidence_quality", "")).lower()
    verifier_status = str(verifier.get("status", "")).lower()
    if candidate is not None and _optional_capability(candidate):
        if (
            judge.get("decision") == "inconsistent"
            and evidence_quality in {"complete", "partial"}
            and confidence >= mode.review_confidence_floor
        ):
            return "review_issue"
        if confidence >= mode.review_confidence_floor:
            return "review"
        return "filtered"
    if (
        judge.get("decision") == "inconsistent"
        and bool(verifier.get("passed"))
        and confidence >= mode.min_report_confidence
        and evidence_quality in {"complete", "partial"}
    ):
        return "issue"
    if (
        judge.get("decision") == "inconsistent"
        and evidence_quality in {"complete", "partial"}
        and (
            verifier_status == "needs_human_review"
            or confidence >= mode.review_confidence_floor
        )
    ):
        return "review_issue"
    if confidence >= mode.review_confidence_floor:
        return "review"
    return "filtered"


def apply_consistency_guard(
    candidate: dict[str, Any],
    judge: dict[str, Any],
    verifier: dict[str, Any],
    original_final: str,
) -> dict[str, Any]:
    """Apply local semantic sanity checks after LLM JSON normalization."""

    text = _combined_decision_text(judge, verifier)
    triggered = False
    schema_conflict = False
    optional_capability = _optional_capability(candidate)
    reason = ""
    category = "none"
    adjusted_final = original_final

    if _explicit_false_positive(text):
        triggered = True
        reason = "verifier or judge text explicitly marks the claim as false positive"
        category = "false_positive"
        adjusted_final = "filtered"
    elif optional_capability and _optional_gap_semantics(text):
        triggered = True
        schema_conflict = False
        reason = "optional MAY capability omitted; reported as informational review only"
        category = "optional_capability"
        adjusted_final = "review_issue"
    elif _explicit_negative_semantics(text):
        triggered = True
        reason = "verifier or judge text says the implementation is compliant or the hypothesis is not established"
        category = "semantic_downgrade"
        adjusted_final = "review" if original_final in {"issue", "review_issue"} else original_final

    if (
        not optional_capability
        and judge.get("decision") == "consistent"
        and _absence_gap_semantics(text)
    ):
        schema_conflict = True
        if adjusted_final == "filtered":
            adjusted_final = "review"
        reason = reason or "decision is consistent but reasoning describes missing capability or absence evidence"
        category = category if category != "none" else "schema_conflict"

    if optional_capability and adjusted_final == "issue":
        triggered = True
        adjusted_final = "review_issue"
        reason = reason or "optional MAY capability is capped at review_issue"
        category = "optional_capability"

    if (
        category != "false_positive"
        and _mld_kni_review_fallback(candidate, judge, verifier)
        and adjusted_final in {
            "filtered",
            "review",
        }
    ):
        triggered = True
        adjusted_final = "review_issue"
        reason = "MLD/KNI routing chain is incomplete but statically plausible; reported for human review"
        category = "evidence_chain_review"
        schema_conflict = False

    return {
        "triggered": triggered,
        "reason": reason,
        "category": category,
        "schema_conflict": schema_conflict,
        "optional_capability": optional_capability,
        "original_final": original_final,
        "adjusted_final": adjusted_final,
    }


def _combined_decision_text(judge: dict[str, Any], verifier: dict[str, Any]) -> str:
    fields = [
        judge.get("decision", ""),
        judge.get("claim", ""),
        judge.get("implementation_behavior", ""),
        judge.get("mismatch_reason", ""),
        judge.get("reasoning", ""),
        verifier.get("status", ""),
        verifier.get("notes", ""),
        " ".join(str(item) for item in verifier.get("counter_evidence", []) or []),
    ]
    return "\n".join(str(field) for field in fields).lower()


def _explicit_false_positive(text: str) -> bool:
    if "未发现误报" in text or "no false positive" in text:
        return False
    phrases = [
        "这是误报",
        "属于误报",
        "结论误报",
        "judge 结论误报",
        "false positive",
        "不构成规范不一致",
        "不构成不一致",
    ]
    return any(phrase in text for phrase in phrases)


def _explicit_negative_semantics(text: str) -> bool:
    phrases = [
        "符合 rfc",
        "符合规范",
        "实现了 rfc",
        "完全符合",
        "假设不成立",
        "不会导致",
        "能够正常处理",
        "consistent with rfc",
        "not a violation",
        "does not violate",
        "not inconsistent",
        "no mismatch",
        "no inconsistency",
    ]
    return any(phrase in text for phrase in phrases)


def _absence_gap_semantics(text: str) -> bool:
    phrases = [
        "能力缺失",
        "缺少",
        "未实现",
        "未发现实际",
        "absence",
        "missing capability",
        "not implemented",
        "no implementation",
    ]
    return any(phrase in text for phrase in phrases)


def _optional_gap_semantics(text: str) -> bool:
    phrases = [
        "may omitted",
        "may be omitted",
        "optional capability",
        "capability omitted",
        "unsolicited",
        "no unsolicited",
        "not send unsolicited",
        "missing capability",
        "未发送",
        "未实现",
        "缺少",
    ]
    return any(phrase in text for phrase in phrases)


def _mld_kni_review_fallback(
    candidate: dict[str, Any],
    judge: dict[str, Any],
    verifier: dict[str, Any],
) -> bool:
    if str(candidate.get("topic", "")) != "mld_kni_routing":
        return False
    if judge.get("decision") != "insufficient_evidence":
        return False
    if str(verifier.get("status", "")).lower() != "needs_human_review":
        return False
    evidence_text = "\n".join(
        [
            json.dumps(candidate.get("code_refs", []), ensure_ascii=False),
            json.dumps(candidate.get("context_refs", []), ensure_ascii=False),
            json.dumps(candidate.get("counter_refs", []), ensure_ascii=False),
            json.dumps(candidate.get("absence_refs", []), ensure_ascii=False),
            json.dumps(candidate.get("evidence_slots", {}), ensure_ascii=False),
            json.dumps(judge, ensure_ascii=False),
            json.dumps(verifier, ensure_ascii=False),
        ]
    ).lower()
    has_filter_multi = "filter_multi" in evidence_text
    has_kni = "kni" in evidence_text
    signal_groups = [
        has_filter_multi,
        has_kni,
        "protocol_filter" in evidence_text,
        "mld" in evidence_text or "icmpv6" in evidence_text or "icmp6" in evidence_text,
    ]
    return has_filter_multi and has_kni and sum(1 for present in signal_groups if present) >= 3


def _optional_capability(candidate: dict[str, Any]) -> bool:
    if candidate.get("optional_capability") is True:
        return True
    topic = str(candidate.get("topic", ""))
    if topic == "proxy_na_unsolicited":
        return True
    refs = candidate.get("spec_refs", [])
    text = "\n".join(str(ref.get("text", "")) for ref in refs if isinstance(ref, dict))
    return " may " in f" {text.lower()} " and " must " not in f" {text.lower()} "


def _evidence_gate(candidate: dict[str, Any]) -> dict[str, Any]:
    if candidate.get("status") == "evidence_incomplete":
        return {"passed": False, "reason": "critical evidence slots are incomplete"}
    spec_refs = candidate.get("spec_refs", [])
    code_refs = candidate.get("code_refs", [])
    if not isinstance(spec_refs, list) or not spec_refs:
        return {"passed": False, "reason": "missing spec evidence"}
    if not isinstance(code_refs, list) or not code_refs:
        return {"passed": False, "reason": "missing code evidence"}
    if not any(str(ref.get("text", "")).strip() for ref in spec_refs if isinstance(ref, dict)):
        return {"passed": False, "reason": "spec evidence has no text"}
    if not any(str(ref.get("text", "")).strip() for ref in code_refs if isinstance(ref, dict)):
        return {"passed": False, "reason": "code evidence has no text"}
    return {"passed": True, "reason": ""}


def _float(value: Any) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        labels = {"high": 0.9, "medium": 0.65, "low": 0.3}
        return labels.get(str(value).strip().lower(), 0.0)


def normalize_judge_result(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize LLM Judge JSON into a stable local schema."""

    result = dict(raw)
    result["decision"] = _normalize_decision(result.get("decision"))
    result["confidence"] = _float(result.get("confidence"))
    result["evidence_quality"] = _normalize_evidence_quality(
        result.get("evidence_quality")
    )
    if result["decision"] == "inconsistent" and result["confidence"] <= 0:
        result["confidence"] = 0.6
    return result


def normalize_verifier_result(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize LLM Verifier JSON into passed/review/rejected semantics."""

    result = dict(raw)
    result["confidence"] = _float(result.get("confidence"))
    status = str(result.get("status", "")).strip().lower()
    if status not in {"passed", "needs_human_review", "rejected"}:
        status = "passed" if bool(result.get("passed")) else "rejected"
    if status == "needs_human_review":
        result["passed"] = False
        result["needs_human_review"] = True
    elif status == "passed":
        result["passed"] = True
        result["needs_human_review"] = False
    else:
        result["passed"] = False
        result["needs_human_review"] = False
    result["status"] = status
    result["evidence_quality"] = _normalize_evidence_quality(
        result.get("evidence_quality")
    )
    return result


def _normalize_decision(value: Any) -> str:
    text = str(value).strip().lower()
    if text in {"consistent", "inconsistent", "insufficient_evidence"}:
        return text
    if "inconsistent" in text:
        return "inconsistent"
    if "consistent" in text:
        return "consistent"
    return "insufficient_evidence"


def _normalize_evidence_quality(value: Any) -> str:
    text = str(value).strip().lower()
    if text in {"complete", "partial", "weak"}:
        return text
    return "partial"

from __future__ import annotations

import json
from pathlib import Path

from memoli_agent.audit.candidate.generator import generate_candidates
from memoli_agent.audit.candidate.absence import build_absence_refs
from memoli_agent.audit.code.code_map import build_code_map
from memoli_agent.audit.config import AUDIT_MODES
from memoli_agent.audit.golden import evaluate_golden
from memoli_agent.audit.golden import _match_score
from memoli_agent.audit.judge.runner import (
    _final_status,
    apply_consistency_guard,
    normalize_judge_result,
    normalize_verifier_result,
)
from memoli_agent.audit.spec.chunker import chunk_file
from memoli_agent.audit.spec.retriever import SpecRetriever
from memoli_agent.audit.report.writer import write_reports


ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parents[1]
FSTACK = PROJECT / "f-stack"
RFC_DIR = ROOT / "references" / "rfc"


def test_code_map_scans_protocol_paths(tmp_path: Path) -> None:
    code_map = build_code_map(FSTACK, tmp_path / "code_map.json")
    paths = {item["path"] for item in code_map["files"]}

    assert "freebsd/netinet6/nd6.c" in paths
    assert "freebsd/netinet6/nd6_nbr.c" in paths
    assert "lib/ff_dpdk_if.c" in paths
    assert "dpdk/lib/ip_frag/rte_ip_frag.h" in paths

    nd6 = next(item for item in code_map["files"] if item["path"] == "freebsd/netinet6/nd6.c")
    assert nd6["file_snippets"]
    assert nd6["declarations"]
    assert "nd6_maxndopt" in json.dumps(nd6, ensure_ascii=False)


def test_spec_chunks_include_protocol_metadata() -> None:
    chunks = chunk_file(RFC_DIR / "rfc4861.txt")
    text = json.dumps(chunks, ensure_ascii=False)

    assert "section_title" in chunks[0]
    assert "normative_level" in chunks[0]
    assert "Prefix Information" in text
    assert "Neighbor Discovery" in text


def test_candidate_generation_is_deduplicated(tmp_path: Path) -> None:
    chunks = (
        chunk_file(RFC_DIR / "rfc4861.txt")
        + chunk_file(RFC_DIR / "rfc8200.txt")
        + chunk_file(RFC_DIR / "rfc8415.txt")
        + chunk_file(RFC_DIR / "rfc2710.txt")
    )
    retriever = SpecRetriever.from_chunks(chunks)
    code_map = build_code_map(FSTACK, tmp_path / "code_map.json")

    candidates = generate_candidates(
        retriever,
        code_map,
        AUDIT_MODES["balanced"],
        tmp_path / "candidates.jsonl",
    )
    keys = {
        (candidate["topic"], candidate["code_refs"][0]["path"], candidate["code_refs"][0]["symbol"])
        for candidate in candidates
    }

    assert len(keys) == len(candidates)
    assert any(candidate["topic"] == "nd_option_parsing" for candidate in candidates)
    assert any(candidate["topic"] == "ipv6_fragment_header_walk" for candidate in candidates)
    nd_candidate = next(
        candidate for candidate in candidates if candidate["topic"] == "nd_option_parsing"
    )
    evidence_text = json.dumps(nd_candidate, ensure_ascii=False)
    assert "nd6_maxndopt" in evidence_text
    assert "VNET_DEFINE_STATIC" in evidence_text
    assert "static:NULL" not in json.dumps(nd_candidate["context_refs"][:3])
    assert nd_candidate["evidence_completeness"] in {"complete", "partial"}

    proxy_candidate = next(
        candidate for candidate in candidates if candidate["topic"] == "proxy_na_random_delay"
    )
    proxy_text = json.dumps(proxy_candidate, ensure_ascii=False)
    assert "nd6_ns_input" in proxy_text
    assert "nd6_na_output_fib" in proxy_text

    mld_candidate = next(
        candidate for candidate in candidates if candidate["topic"] == "mld_kni_routing"
    )
    mld_text = json.dumps(mld_candidate, ensure_ascii=False)
    assert "protocol_filter" in mld_text
    assert "protocol_filter_icmp6" in mld_text
    assert "ff_kni_enqueue" in mld_text
    assert "icmp6_input" in mld_text or "mld_input" in mld_text

    dhcp_candidate = next(
        candidate for candidate in candidates if candidate["topic"] == "dhcpv6_capability"
    )
    dhcp_context_text = json.dumps(dhcp_candidate.get("context_refs", []), ensure_ascii=False)
    assert "dpdk/lib/ip_frag" not in dhcp_context_text


def test_dhcpv6_absence_scanner_is_scoped(tmp_path: Path) -> None:
    code_map = build_code_map(FSTACK, tmp_path / "code_map.json")
    topic = {
        "id": "dhcpv6_capability",
        "absence_terms": ["dhcp6", "DHCPv6", "UDP_PORT_DHCPV6", "546", "547"],
    }
    refs = build_absence_refs(code_map, topic)
    text = json.dumps(refs, ensure_ascii=False)

    assert refs[0]["scanned_file_count"] > 0
    assert "protocol_implementation_hits" in refs[0]
    assert "incidental_hits" in refs[0]
    assert "excluded_noise_hits" in refs[0]
    assert "scanned_scope" in refs[0]
    assert "excluded_scope" in refs[0]
    assert "not_full_dhcpv6_implementation" in refs[0]
    assert "app/nginx" not in text
    assert "dpdk/drivers" not in text
    assert "freebsd/contrib" not in text
    assert "Controlled absence search" in refs[0]["text"]


def test_judge_and_verifier_normalization() -> None:
    judge = normalize_judge_result(
        {
            "decision": "inconsistent",
            "confidence": "medium",
            "evidence_quality": "complete",
        }
    )
    verifier = normalize_verifier_result(
        {
            "status": "needs_human_review",
            "confidence": 10,
            "evidence_quality": "partial",
        }
    )

    assert judge["confidence"] == 0.65
    assert verifier["confidence"] == 1.0
    assert verifier["needs_human_review"] is True
    assert _final_status(judge, verifier, AUDIT_MODES["balanced"]) == "review_issue"


def test_consistency_guard_downgrades_negative_verifier() -> None:
    judge = {
        "decision": "inconsistent",
        "confidence": 0.95,
        "evidence_quality": "complete",
        "reasoning": "candidate issue appears plausible",
    }
    verifier = {
        "status": "passed",
        "passed": True,
        "notes": "代码能够正常处理该消息，因此假设不成立。",
    }
    original = _final_status(judge, verifier, AUDIT_MODES["balanced"])
    guard = apply_consistency_guard(
        {"topic": "mld_kni_routing"},
        judge,
        verifier,
        original,
    )

    assert original == "issue"
    assert guard["triggered"] is True
    assert guard["adjusted_final"] == "review"


def test_consistency_guard_filters_false_positive() -> None:
    judge = {
        "decision": "inconsistent",
        "confidence": 0.9,
        "evidence_quality": "complete",
        "reasoning": "possible issue",
    }
    verifier = {
        "status": "passed",
        "passed": True,
        "notes": "Judge 结论误报，不构成规范不一致。",
    }
    guard = apply_consistency_guard(
        {"topic": "proxy_na_unsolicited"},
        judge,
        verifier,
        "review_issue",
    )

    assert guard["triggered"] is True
    assert guard["adjusted_final"] == "filtered"


def test_consistency_guard_does_not_treat_no_false_positive_as_false_positive() -> None:
    judge = {
        "decision": "inconsistent",
        "confidence": 0.9,
        "evidence_quality": "complete",
        "reasoning": "possible issue",
    }
    verifier = {
        "status": "passed",
        "passed": True,
        "notes": "未发现误报或其它反证。",
    }
    guard = apply_consistency_guard(
        {"topic": "nd_option_parsing"},
        judge,
        verifier,
        "issue",
    )

    assert guard["triggered"] is False
    assert guard["adjusted_final"] == "issue"


def test_schema_conflict_is_marked_for_absence_gap() -> None:
    judge = {
        "decision": "consistent",
        "confidence": 0.6,
        "evidence_quality": "partial",
        "reasoning": "absence evidence strongly suggests DHCPv6 capability is missing.",
    }
    verifier = {"status": "needs_human_review", "passed": False, "notes": ""}
    guard = apply_consistency_guard(
        {"topic": "dhcpv6_capability"},
        judge,
        verifier,
        "review",
    )

    assert guard["schema_conflict"] is True
    assert guard["adjusted_final"] == "review"


def test_optional_capability_is_capped_at_review() -> None:
    judge = {
        "decision": "inconsistent",
        "confidence": 0.95,
        "evidence_quality": "complete",
    }
    verifier = {"status": "passed", "passed": True, "notes": "No counter evidence."}

    assert (
        _final_status(
            judge,
            verifier,
            AUDIT_MODES["balanced"],
            {"topic": "proxy_na_unsolicited", "optional_capability": True},
        )
        == "review_issue"
    )


def test_proxy_na_unsolicited_consistent_gap_becomes_review_issue() -> None:
    judge = {
        "decision": "consistent",
        "confidence": 0.9,
        "evidence_quality": "partial",
        "reasoning": "RFC 4861 MAY capability is omitted; no unsolicited NA path was found. This is not a violation.",
    }
    verifier = {"status": "needs_human_review", "passed": False, "notes": ""}
    guard = apply_consistency_guard(
        {"topic": "proxy_na_unsolicited", "optional_capability": True},
        judge,
        verifier,
        "review",
    )

    assert guard["triggered"] is True
    assert guard["category"] == "optional_capability"
    assert guard["adjusted_final"] == "review_issue"
    assert "false positive" not in guard["reason"]


def test_mld_kni_review_fallback_promotes_static_chain_to_review_issue() -> None:
    judge = {
        "decision": "insufficient_evidence",
        "confidence": 0.7,
        "evidence_quality": "partial",
        "reasoning": "FILTER_MULTI and protocol_filter evidence show a partial MLD chain.",
    }
    verifier = {
        "status": "needs_human_review",
        "passed": False,
        "notes": "KNI path needs human review because ICMPv6/MLD continuation is incomplete.",
    }
    guard = apply_consistency_guard(
        {
            "topic": "mld_kni_routing",
            "code_refs": [
                {"text": "protocol_filter returns FILTER_MULTI for multicast traffic"},
                {"text": "ff_kni_enqueue sends packets toward KNI"},
                {"text": "icmp6_input and mld_input are FreeBSD stack handlers"},
            ],
        },
        judge,
        verifier,
        "review",
    )

    assert guard["triggered"] is True
    assert guard["category"] == "evidence_chain_review"
    assert guard["adjusted_final"] == "review_issue"
    assert "human review" in guard["reason"]


def test_mld_kni_review_fallback_requires_kni_signal() -> None:
    judge = {
        "decision": "insufficient_evidence",
        "confidence": 0.7,
        "evidence_quality": "partial",
        "reasoning": "FILTER_MULTI and protocol_filter mention multicast traffic.",
    }
    verifier = {
        "status": "needs_human_review",
        "passed": False,
        "notes": "MLD and ICMPv6 evidence is incomplete.",
    }
    guard = apply_consistency_guard(
        {
            "topic": "mld_kni_routing",
            "code_refs": [
                {"text": "protocol_filter returns FILTER_MULTI for multicast traffic"},
                {"text": "icmp6_input and mld_input are FreeBSD stack handlers"},
            ],
        },
        judge,
        verifier,
        "review",
    )

    assert guard["triggered"] is False
    assert guard["adjusted_final"] == "review"


def test_evaluate_golden_matches_report_issue(tmp_path: Path) -> None:
    report = {
        "issues": [],
        "review_issues": [
            {
                "id": "REVIEW-001",
                "title": "ND 10-Option Limit",
                "spec_refs": [{"rfc": "RFC 4861"}],
                "code_refs": [{"path": "freebsd/netinet6/nd6.c"}],
            }
        ]
    }
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")

    payload = evaluate_golden(
        report_path,
        PROJECT / "result" / "issues",
        tmp_path / "golden.md",
        tmp_path / "golden.json",
    )

    assert payload["summary"]["matched_count"] >= 1
    assert payload["matches"][0]["reported_id"] == "REVIEW-001"


def test_evaluate_golden_matches_dhcpv6_alias(tmp_path: Path) -> None:
    report = {
        "issues": [],
        "review_issues": [
            {
                "id": "REVIEW-003",
                "title": "DHCPv6 protocol capability",
                "topic": "dhcpv6_capability",
                "spec_refs": [{"rfc": "RFC 8415"}],
                "code_refs": [{"path": "repository-scoped-search"}],
                "claim": "The repository appears to have a DHCPv6 capability gap.",
            }
        ],
    }
    report_path = tmp_path / "report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")

    payload = evaluate_golden(
        report_path,
        PROJECT / "result" / "issues",
        tmp_path / "golden.md",
        tmp_path / "golden.json",
    )

    assert any(
        match["golden_title"] == "No DHCPv6 Support"
        and match["reported_id"] == "REVIEW-003"
        for match in payload["matches"]
    )


def test_golden_alias_prevents_proxy_cross_match() -> None:
    reported = {
        "title": "Proxy NA unsolicited advertisement",
        "topic": "proxy_na_unsolicited",
        "spec_refs": [{"rfc": "RFC 4861"}],
        "code_refs": [{"path": "freebsd/netinet6/nd6_nbr.c"}],
    }
    golden = {
        "title": "Proxy NA — No Random Delay",
        "rfcs": ["RFC 4861"],
        "paths": ["freebsd/netinet6/nd6_nbr.c"],
        "keywords": ["proxy", "random", "delay"],
    }

    assert _match_score(reported, golden) < 0.35


def test_report_caps_optional_and_feature_gap_fields(tmp_path: Path) -> None:
    result = {
        "evaluated_count": 2,
        "skipped_count": 0,
        "results": [
            {
                "candidate": {
                    "candidate_id": "CAND-OPT",
                    "topic": "proxy_na_unsolicited",
                    "title": "Proxy NA unsolicited advertisement",
                    "optional_capability": True,
                    "spec_refs": [{"rfc": "RFC 4861", "text": "MAY send unsolicited NA"}],
                    "code_refs": [{"path": "freebsd/netinet6/nd6_nbr.c", "text": "proxy"}],
                },
                "judge": {
                    "decision": "consistent",
                    "confidence": 0.9,
                    "severity": "high",
                    "title": "Proxy NA unsolicited advertisement",
                    "claim": "MAY capability omitted.",
                    "evidence_quality": "partial",
                },
                "verifier": {"status": "needs_human_review", "passed": False, "notes": ""},
                "consistency_guard": {
                    "triggered": True,
                    "category": "optional_capability",
                    "reason": "optional MAY capability omitted; reported as informational review only",
                    "schema_conflict": False,
                    "original_final": "review",
                    "adjusted_final": "review_issue",
                },
                "final": "review_issue",
            },
            {
                "candidate": {
                    "candidate_id": "CAND-DHCP",
                    "topic": "dhcpv6_capability",
                    "title": "DHCPv6 protocol capability",
                    "spec_refs": [{"rfc": "RFC 8415", "text": "MUST process DHCPv6"}],
                    "code_refs": [{"path": "repository-scoped-search", "text": "absence"}],
                },
                "judge": {
                    "decision": "inconsistent",
                    "confidence": 0.85,
                    "severity": "high",
                    "title": "DHCPv6 protocol capability",
                    "claim": "Missing DHCPv6 support violates RFC 8415.",
                    "evidence_quality": "partial",
                },
                "verifier": {"status": "needs_human_review", "passed": False, "notes": ""},
                "consistency_guard": {
                    "triggered": False,
                    "category": "none",
                    "reason": "",
                    "schema_conflict": False,
                    "original_final": "review_issue",
                    "adjusted_final": "review_issue",
                },
                "final": "review_issue",
            },
        ],
    }
    payload = write_reports(
        result,
        tmp_path / "audit.md",
        tmp_path / "audit.json",
        mode="test",
        repo=FSTACK,
    )
    by_topic = {issue["topic"]: issue for issue in payload["review_issues"]}

    assert by_topic["proxy_na_unsolicited"]["severity"] == "low"
    assert by_topic["proxy_na_unsolicited"]["normative_strength"] == "MAY"
    assert by_topic["proxy_na_unsolicited"]["issue_type"] == "optional_capability_gap"
    assert by_topic["dhcpv6_capability"]["severity"] == "medium"
    assert by_topic["dhcpv6_capability"]["normative_strength"] == "scope_dependent_feature_gap"
    assert by_topic["dhcpv6_capability"]["issue_type"] == "scope_dependent_feature_gap"
    assert "违反 RFC 8415" not in by_topic["dhcpv6_capability"]["claim"]


def test_report_caps_mld_fallback_fields(tmp_path: Path) -> None:
    result = {
        "evaluated_count": 1,
        "skipped_count": 0,
        "results": [
            {
                "candidate": {
                    "candidate_id": "CAND-MLD",
                    "topic": "mld_kni_routing",
                    "title": "MLD packet routing through KNI",
                    "spec_refs": [{"rfc": "RFC 2710", "text": "MLD uses ICMPv6"}],
                    "code_refs": [
                        {
                            "path": "lib/ff_dpdk_if.c",
                            "text": "protocol_filter returns FILTER_MULTI",
                        },
                        {
                            "path": "lib/ff_dpdk_kni.c",
                            "text": "ff_kni_enqueue sends packets to KNI",
                        },
                    ],
                },
                "judge": {
                    "decision": "insufficient_evidence",
                    "confidence": 0.95,
                    "severity": "high",
                    "title": "MLD packet routing through KNI",
                    "claim": "Static MLD/KNI routing chain is incomplete but plausible.",
                    "evidence_quality": "partial",
                    "mismatch_reason": "Partial static chain.",
                },
                "verifier": {
                    "status": "needs_human_review",
                    "passed": False,
                    "notes": "FILTER_MULTI/KNI/MLD chain needs human review.",
                },
                "consistency_guard": {
                    "triggered": True,
                    "category": "evidence_chain_review",
                    "reason": "MLD/KNI routing chain is incomplete but statically plausible; reported for human review",
                    "schema_conflict": False,
                    "original_final": "review",
                    "adjusted_final": "review_issue",
                },
                "final": "review_issue",
            }
        ],
    }
    payload = write_reports(
        result,
        tmp_path / "audit.md",
        tmp_path / "audit.json",
        mode="test",
        repo=FSTACK,
    )
    issue = payload["review_issues"][0]

    assert issue["topic"] == "mld_kni_routing"
    assert issue["issue_type"] == "routing_behavior_review"
    assert issue["severity"] == "medium"
    assert issue["confidence"] == 0.75
    assert "human confirmation" in issue["mismatch_reason"]


def test_report_deduplicates_fragment_chain(tmp_path: Path) -> None:
    result = {
        "evaluated_count": 3,
        "skipped_count": 0,
        "results": [
            _mock_fragment_result("CAND-0001", "issue", 0.9),
            _mock_fragment_result("CAND-0002", "issue", 0.95),
            _mock_fragment_result("CAND-0003", "review_issue", 0.85),
        ],
    }
    payload = write_reports(
        result,
        tmp_path / "audit.md",
        tmp_path / "audit.json",
        mode="test",
        repo=FSTACK,
    )

    assert payload["summary"]["issue_count"] == 1
    assert payload["summary"]["review_issue_count"] == 0
    assert payload["summary"]["merged_candidate_count"] == 2
    assert len(payload["merged_candidates"]) == 2


def _mock_fragment_result(candidate_id: str, final: str, confidence: float) -> dict[str, object]:
    return {
        "candidate": {
            "candidate_id": candidate_id,
            "topic": "ipv6_fragment_header_walk",
            "title": "IPv6 Fragment Header chain walk",
            "spec_refs": [{"rfc": "RFC 8200", "text": "Fragment Header"}],
            "code_refs": [
                {
                    "path": "dpdk/lib/ip_frag/rte_ip_frag.h",
                    "symbol": "rte_ipv6_frag_get_ipv6_fragment_header",
                    "line_start": 142,
                    "line_end": 150,
                    "text": "rte_ipv6_frag_get_ipv6_fragment_header",
                }
            ],
            "context_refs": [],
            "counter_refs": [],
            "absence_refs": [],
            "evidence_slots": {"helper_definition": "filled"},
        },
        "judge": {
            "decision": "inconsistent",
            "confidence": confidence,
            "title": "IPv6 Fragment Header chain walk",
            "claim": "Fragment header chain is not walked.",
            "evidence_quality": "partial",
        },
        "verifier": {"status": "passed", "passed": True, "notes": "ok"},
        "consistency_guard": {
            "triggered": False,
            "schema_conflict": False,
            "original_final": final,
            "adjusted_final": final,
        },
        "final": final,
    }

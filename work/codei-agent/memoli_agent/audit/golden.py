"""Golden answer regression evaluation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from memoli_agent.audit.io import write_json


_RFC_RE = re.compile(r"RFC\s+(\d+)", re.IGNORECASE)
_PATH_RE = re.compile(r"`?([A-Za-z0-9_./\\-]+\.(?:c|h|cc|cpp|hpp))`?")
_WORD_RE = re.compile(r"[A-Za-z0-9_]+")


def evaluate_golden(
    report_path: Path,
    golden_dir: Path,
    markdown_out: Path,
    json_out: Path,
) -> dict[str, Any]:
    """Compare an audit JSON report against a golden issues directory."""

    report = json.loads(report_path.read_text(encoding="utf-8"))
    reported = list(report.get("issues", [])) + list(report.get("review_issues", []))
    golden = load_golden_issues(golden_dir)
    matches = _match_issues(reported, golden)
    matched_golden = {match["golden_id"] for match in matches}
    matched_reported = {match["reported_id"] for match in matches}
    payload = {
        "summary": {
            "golden_count": len(golden),
            "reported_issue_count": len(reported),
            "matched_count": len(matches),
            "recall": round(len(matched_golden) / max(1, len(golden)), 4),
            "potential_false_positive_count": max(0, len(reported) - len(matched_reported)),
        },
        "matches": matches,
        "missed_golden_issues": [
            issue for issue in golden if issue["id"] not in matched_golden
        ],
        "unmatched_reported_issues": [
            issue for issue in reported if issue.get("id") not in matched_reported
        ],
    }
    write_json(json_out, payload)
    markdown_out.parent.mkdir(parents=True, exist_ok=True)
    markdown_out.write_text(_markdown(payload), encoding="utf-8")
    return payload


def load_golden_issues(golden_dir: Path) -> list[dict[str, Any]]:
    """Load golden issues from 00-summary.md and per-issue markdown files."""

    summary = golden_dir / "00-summary.md"
    issues: list[dict[str, Any]] = []
    if summary.exists():
        current: list[str] = []
        for line in summary.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("# ") and not line.startswith("## "):
                continue
            if line.startswith("## ") and current:
                issues.append(_golden_from_block(len(issues) + 1, current))
                current = []
            if line.strip():
                current.append(line)
        if current:
            issues.append(_golden_from_block(len(issues) + 1, current))
    for path in sorted(golden_dir.glob("[0-9][0-9]-*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        issue = _golden_from_block(len(issues) + 1, text.splitlines())
        issue["source"] = str(path)
        if not any(_same_golden_issue(issue, item) for item in issues):
            issues.append(issue)
    return issues


def _golden_from_block(index: int, lines: list[str]) -> dict[str, Any]:
    text = "\n".join(lines)
    title = next((line.lstrip("# ").strip() for line in lines if line.startswith("#")), "")
    if not title:
        title = lines[0].strip() if lines else f"Golden Issue {index}"
    rfcs = sorted({f"RFC {match.group(1)}" for match in _RFC_RE.finditer(text)})
    paths = sorted({match.group(1).replace("\\", "/") for match in _PATH_RE.finditer(text)})
    return {
        "id": f"GOLDEN-{index:03d}",
        "title": title,
        "rfcs": rfcs,
        "paths": paths,
        "keywords": sorted(_keywords(title + "\n" + text)),
        "source": "",
    }


def _match_issues(
    reported: list[dict[str, Any]],
    golden: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    used_reported: set[str] = set()
    for golden_issue in golden:
        best: tuple[float, dict[str, Any] | None] = (0.0, None)
        for reported_issue in reported:
            reported_id = str(reported_issue.get("id", ""))
            if reported_id in used_reported:
                continue
            score = _match_score(reported_issue, golden_issue)
            if score > best[0]:
                best = (score, reported_issue)
        if best[1] is not None and best[0] >= 0.35:
            used_reported.add(str(best[1].get("id", "")))
            matches.append(
                {
                    "golden_id": golden_issue["id"],
                    "golden_title": golden_issue["title"],
                    "reported_id": best[1].get("id"),
                    "reported_title": best[1].get("title"),
                    "score": round(best[0], 4),
                }
            )
    return matches


def _match_score(reported: dict[str, Any], golden: dict[str, Any]) -> float:
    reported_text = json.dumps(reported, ensure_ascii=False)
    reported_rfcs = set(_RFC_RE.findall(reported_text))
    golden_rfcs = {rfc.replace("RFC ", "") for rfc in golden.get("rfcs", [])}
    rfc_score = _jaccard(reported_rfcs, golden_rfcs)
    reported_paths = {
        ref.get("path", "").replace("\\", "/")
        for ref in reported.get("code_refs", [])
        if isinstance(ref, dict)
    }
    path_score = _path_overlap(reported_paths, set(golden.get("paths", [])))
    title_score = _jaccard(
        _keywords(str(reported.get("title", ""))),
        set(golden.get("keywords", [])),
    )
    reported_aliases = _reported_aliases(reported)
    golden_aliases = _golden_aliases(golden)
    alias_score = 0.72 if reported_aliases & golden_aliases else 0.0
    weighted_score = max(
        alias_score,
        0.40 * path_score + 0.30 * rfc_score + 0.20 * title_score + 0.10 * alias_score,
    )
    if reported_aliases and golden_aliases and not (reported_aliases & golden_aliases):
        return min(weighted_score, 0.34)
    return weighted_score


def _reported_aliases(reported: dict[str, Any]) -> set[str]:
    return _issue_aliases(
        " ".join(
            [
                str(reported.get("topic", "")),
                str(reported.get("title", "")),
                str(reported.get("claim", "")),
                str(reported.get("mismatch_reason", "")),
            ]
        )
    )


def _golden_aliases(golden: dict[str, Any]) -> set[str]:
    return _issue_aliases(
        " ".join(
            [
                str(golden.get("title", "")),
                " ".join(str(keyword) for keyword in golden.get("keywords", [])),
            ]
        )
    )


def _issue_aliases(text: str) -> set[str]:
    normalized = " ".join(_keywords(text))
    aliases: set[str] = set()
    if "dhcpv6" in normalized and any(
        term in normalized
        for term in {
            "capability",
            "feature",
            "gap",
            "implemented",
            "missing",
            "protocol",
            "support",
        }
    ):
        aliases.add("dhcpv6_support_gap")
    if "proxy" in normalized and "unsolicited" in normalized:
        aliases.add("proxy_na_unsolicited")
    if "proxy" in normalized and "random" in normalized and "delay" in normalized:
        aliases.add("proxy_na_random_delay")
    if "fragment" in normalized and any(term in normalized for term in {"chain", "walked", "walk"}):
        aliases.add("fragment_chain_not_walked")
    if "mld" in normalized and "kni" in normalized:
        aliases.add("mld_kni_routing")
    if (
        "nd_option_parsing" in normalized
        or "nd6_maxndopt" in normalized
        or (
            "option" in normalized
            and any(term in normalized for term in {"limit", "parsing", "maxndopt"})
            and any(term in normalized for term in {"nd", "neighbor", "discovery"})
        )
    ):
        aliases.add("nd_option_limit")
    return aliases


def _keywords(text: str) -> set[str]:
    stop = {"issue", "rfc", "the", "and", "for", "with", "no", "not"}
    return {
        word.lower()
        for word in _WORD_RE.findall(text)
        if len(word) >= 3 and word.lower() not in stop
    }


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _path_overlap(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    hits = 0
    for left_path in left:
        for right_path in right:
            if left_path.endswith(right_path) or right_path.endswith(left_path):
                hits += 1
                break
    return hits / max(len(right), 1)


def _similar_title(left: str, right: str) -> bool:
    return _jaccard(_keywords(left), _keywords(right)) >= 0.6


def _same_golden_issue(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if _similar_title(left["title"], right["title"]):
        return True
    left_rfcs = set(left.get("rfcs", []))
    right_rfcs = set(right.get("rfcs", []))
    left_paths = set(left.get("paths", []))
    right_paths = set(right.get("paths", []))
    return bool(left_rfcs & right_rfcs) and _path_overlap(left_paths, right_paths) > 0


def _markdown(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# Golden Regression Evaluation",
        "",
        "## Summary",
        "",
        f"- golden issues: {summary['golden_count']}",
        f"- reported issues: {summary['reported_issue_count']}",
        f"- matched: {summary['matched_count']}",
        f"- recall: {summary['recall']}",
        f"- potential false positives: {summary['potential_false_positive_count']}",
        "",
        "## Matches",
        "",
    ]
    if not payload["matches"]:
        lines.append("No matches.")
    for match in payload["matches"]:
        lines.append(
            f"- {match['golden_id']} `{match['golden_title']}` -> "
            f"{match['reported_id']} `{match['reported_title']}` "
            f"(score={match['score']})"
        )
    lines.extend(["", "## Missed Golden Issues", ""])
    if not payload["missed_golden_issues"]:
        lines.append("None.")
    for issue in payload["missed_golden_issues"]:
        lines.append(f"- {issue['id']} {issue['title']}")
    lines.extend(["", "## Unmatched Reported Issues", ""])
    if not payload["unmatched_reported_issues"]:
        lines.append("None.")
    for issue in payload["unmatched_reported_issues"]:
        lines.append(f"- {issue.get('id')} {issue.get('title')}")
    lines.append("")
    return "\n".join(lines)

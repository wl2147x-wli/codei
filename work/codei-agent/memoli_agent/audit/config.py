"""审计模式与路径配置。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AuditMode:
    """审计运行模式。"""

    name: str
    max_topics: int
    max_code_candidates_per_topic: int
    max_judge_candidates: int
    max_llm_concurrency: int
    min_report_confidence: float = 0.75
    review_confidence_floor: float = 0.55
    max_wall_clock_hours: float = 6.0


AUDIT_MODES: dict[str, AuditMode] = {
    "fast": AuditMode(
        name="fast",
        max_topics=8,
        max_code_candidates_per_topic=8,
        max_judge_candidates=12,
        max_llm_concurrency=2,
    ),
    "balanced": AuditMode(
        name="balanced",
        max_topics=10,
        max_code_candidates_per_topic=20,
        max_judge_candidates=40,
        max_llm_concurrency=3,
    ),
    "deep": AuditMode(
        name="deep",
        max_topics=12,
        max_code_candidates_per_topic=40,
        max_judge_candidates=80,
        max_llm_concurrency=4,
    ),
}


SOURCE_SUFFIXES = {".c", ".h", ".cc", ".cpp", ".cxx", ".hpp"}

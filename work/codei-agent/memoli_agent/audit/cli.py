"""codei-agent 审计 CLI。"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from memoli_agent.audit.candidate.generator import generate_candidates
from memoli_agent.audit.code.code_map import build_code_map, load_code_map
from memoli_agent.audit.config import AUDIT_MODES
from memoli_agent.audit.golden import evaluate_golden
from memoli_agent.audit.io import read_jsonl
from memoli_agent.audit.report.writer import write_reports
from memoli_agent.audit.spec.chunker import build_spec_index
from memoli_agent.audit.spec.retriever import SpecRetriever


def main(argv: list[str] | None = None) -> None:
    """CLI 入口。"""

    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "build-index":
            _cmd_build_index(args)
        elif args.command == "map-code":
            _cmd_map_code(args)
        elif args.command == "run":
            asyncio.run(_cmd_run(args))
        elif args.command == "evaluate-golden":
            _cmd_evaluate_golden(args)
        else:
            parser.print_help()
    except KeyboardInterrupt:
        raise SystemExit(130) from None


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m memoli_agent.audit",
        description="codei-agent RFC/设计文档一致性审计 CLI。",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_index = subparsers.add_parser("build-index", help="构建规范文档索引。")
    build_index.add_argument("--docs", required=True, type=Path)
    build_index.add_argument("--out", required=True, type=Path)

    map_code = subparsers.add_parser("map-code", help="构建代码地图。")
    map_code.add_argument("--repo", required=True, type=Path)
    map_code.add_argument("--out", required=True, type=Path)

    run = subparsers.add_parser("run", help="运行完整审计流水线。")
    run.add_argument("--repo", required=True, type=Path)
    run.add_argument("--docs", required=True, type=Path)
    run.add_argument("--mode", choices=sorted(AUDIT_MODES), default="balanced")
    run.add_argument("--out", required=True, type=Path)
    run.add_argument("--json-out", required=True, type=Path)
    run.add_argument("--index-dir", type=Path, default=Path("workspace/indexes"))
    run.add_argument("--audit-dir", type=Path, default=Path("workspace/audit"))
    run.add_argument(
        "--golden",
        type=Path,
        help="可选：赛方标准答案目录，仅用于回归评估，不参与审计判断。",
    )
    run.add_argument(
        "--skip-llm",
        action="store_true",
        help="兼容参数；当前 subagent 架构始终只生成本地证据，不调用外部 API。",
    )

    golden = subparsers.add_parser("evaluate-golden", help="用标准答案评估审计报告。")
    golden.add_argument("--report", required=True, type=Path)
    golden.add_argument("--golden", required=True, type=Path)
    golden.add_argument("--out", required=True, type=Path)
    golden.add_argument("--json-out", required=True, type=Path)
    return parser


def _cmd_build_index(args: argparse.Namespace) -> None:
    chunks = build_spec_index(args.docs, args.out)
    print(f"已生成规范 chunk：{len(chunks)}，输出目录：{args.out}")


def _cmd_map_code(args: argparse.Namespace) -> None:
    code_map = build_code_map(args.repo, args.out)
    print(
        "已生成代码地图："
        f"{code_map['file_count']} 个文件，"
        f"{code_map['function_count']} 个函数，输出：{args.out}"
    )


def _cmd_evaluate_golden(args: argparse.Namespace) -> None:
    payload = evaluate_golden(args.report, args.golden, args.out, args.json_out)
    summary = payload["summary"]
    print(
        "golden 评估完成："
        f"matched={summary['matched_count']}/"
        f"{summary['golden_count']} recall={summary['recall']} "
        f"Markdown={args.out} JSON={args.json_out}"
    )


async def _cmd_run(args: argparse.Namespace) -> None:
    mode = AUDIT_MODES[args.mode]
    args.index_dir.mkdir(parents=True, exist_ok=True)
    args.audit_dir.mkdir(parents=True, exist_ok=True)

    chunks_path = args.index_dir / "spec_chunks.jsonl"
    if not chunks_path.exists():
        print("未发现规范索引，正在构建 build-index ...")
        chunks = build_spec_index(args.docs, args.index_dir)
    else:
        chunks = read_jsonl(chunks_path)
        if not _spec_index_current(chunks):
            print("发现旧版规范索引，正在重建 build-index ...")
            chunks = build_spec_index(args.docs, args.index_dir)

    code_map_path = args.audit_dir / "code_map.json"
    if not code_map_path.exists():
        print("未发现代码地图，正在构建 map-code ...")
        code_map = build_code_map(args.repo, code_map_path)
    else:
        code_map = load_code_map(code_map_path)
        if not _code_map_current(code_map):
            print("发现旧版代码地图，正在重建 map-code ...")
            code_map = build_code_map(args.repo, code_map_path)

    retriever = SpecRetriever.from_chunks(chunks)
    candidates_path = args.audit_dir / "candidates.jsonl"
    candidates = generate_candidates(retriever, code_map, mode, candidates_path)
    print(f"已生成候选证据包：{len(candidates)}，输出：{candidates_path}")

    skipped_reason = "skip_llm" if args.skip_llm else "opencode_subagent_no_api"
    result = _offline_result(candidates, skipped_reason=skipped_reason)
    _write_reports_with_optional_golden(
        result=result,
        markdown_out=args.out,
        json_out=args.json_out,
        mode=f"{mode.name}-local-evidence",
        repo=args.repo,
        golden=args.golden,
    )
    print(f"本地证据生成完成：Markdown={args.out} JSON={args.json_out}")


def _offline_result(
    candidates: list[dict[str, object]],
    *,
    skipped_reason: str,
) -> dict[str, object]:
    return {
        "evaluated_count": 0,
        "skipped_count": len(candidates),
        "results": [
            {
                "candidate": candidate,
                "judge": {
                    "decision": "not_evaluated",
                    "confidence": 0,
                    "reasoning": f"Subagent review pending; local evidence only: {skipped_reason}",
                },
                "verifier": {
                    "passed": False,
                    "notes": "External API verifier disabled; opencode subagent performs review.",
                },
                "final": "review",
            }
            for candidate in candidates
        ],
    }


def _write_reports_with_optional_golden(
    *,
    result: dict[str, object],
    markdown_out: Path,
    json_out: Path,
    mode: str,
    repo: Path,
    golden: Path | None,
) -> None:
    write_reports(result, markdown_out, json_out, mode=mode, repo=repo)
    if golden is None:
        return
    golden_md = markdown_out.with_name("golden-eval.md")
    golden_json = json_out.with_name("golden-eval.json")
    golden_eval = evaluate_golden(json_out, golden, golden_md, golden_json)
    write_reports(
        result,
        markdown_out,
        json_out,
        mode=mode,
        repo=repo,
        golden_eval=golden_eval,
    )
    _write_output_summary(markdown_out.parent / "output.md", golden_eval)


def _write_output_summary(path: Path, golden_eval: dict[str, object]) -> None:
    summary = golden_eval.get("summary", {})
    lines = [
        "# codei-agent 自验证输出",
        "",
        "## Golden 回归评估",
        "",
        f"- 标准答案数量：{summary.get('golden_count', 0)}",
        f"- 报告 issue 数量：{summary.get('reported_issue_count', 0)}",
        f"- 命中数量：{summary.get('matched_count', 0)}",
        f"- 召回率：{summary.get('recall', 0)}",
        f"- 潜在误报数量：{summary.get('potential_false_positive_count', 0)}",
        "",
        "## 输出文件",
        "",
        "- [f-stack-audit.md](f-stack-audit.md)",
        "- [f-stack-audit.json](f-stack-audit.json)",
        "- [golden-eval.md](golden-eval.md)",
        "- [golden-eval.json](golden-eval.json)",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def _spec_index_current(chunks: list[dict[str, object]]) -> bool:
    if not chunks:
        return False
    first = chunks[0]
    return "section_title" in first and "protocol_keywords" in first


def _code_map_current(code_map: dict[str, object]) -> bool:
    if code_map.get("schema_version") != 3:
        return False
    files = code_map.get("files")
    if not isinstance(files, list) or not files:
        return False
    return any(
        isinstance(file_entry, dict)
        and "file_snippets" in file_entry
        and "declarations" in file_entry
        for file_entry in files
    )

"""C/C++ 代码地图构建。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from memoli_agent.audit.config import SOURCE_SUFFIXES
from memoli_agent.audit.io import write_json


_INCLUDE_RE = re.compile(r"^\s*#\s*include\s+[<\"]([^>\"]+)[>\"]")
_DEFINE_RE = re.compile(r"^\s*#\s*define\s+([A-Za-z_]\w*)")
_STATIC_RE = re.compile(
    r"^\s*(?:static\s+)?(?:const\s+)?[A-Za-z_][\w\s\*]*\s+"
    r"([A-Za-z_]\w*)\s*(?:=|\[|;)"
)
_VNET_DEFINE_RE = re.compile(
    r"^\s*VNET_DEFINE(?:_STATIC)?\s*\(\s*[^,]+,\s*([A-Za-z_]\w*)\s*\)"
)
_FUNC_RE = re.compile(
    r"^\s*(?!if\b|for\b|while\b|switch\b|return\b|else\b)"
    r"(?:[A-Za-z_][\w\s\*\(\),]*\s+)+([A-Za-z_]\w*)\s*\([^;]*\)\s*\{"
)
_KNR_FUNC_RE = re.compile(r"^\s*([A-Za-z_]\w*)\s*\([^;]*\)\s*$")
_CONTROL_NAMES = {"if", "for", "while", "switch", "return", "sizeof"}
_DECLARATION_EXCLUDED_PREFIXES = (
    "goto ",
    "return ",
    "case ",
    "break",
    "continue",
    "else",
    "if ",
    "for ",
    "while ",
    "switch ",
)
_KEYWORDS = {
    "fragment",
    "frag",
    "overlap",
    "reassembly",
    "neighbor",
    "router",
    "advertisement",
    "solicitation",
    "icmp6",
    "mld",
    "multicast",
    "flow",
    "label",
    "extension",
    "hop",
    "socket",
    "IPPROTO_FRAGMENT",
    "ND_OPT",
    "MLD",
    "DHCP",
    "DHCPv6",
    "KNI",
    "proxy",
    "random",
    "unsolicited",
    "nd6_maxndopt",
    "rte_ipv6_frag_get_ipv6_fragment_header",
}


def build_code_map(repo: Path, out: Path) -> dict[str, Any]:
    """扫描仓库并生成代码地图。"""

    files = list(_iter_source_files(repo))
    file_entries = [_scan_file(repo, path) for path in files]
    payload = {
        "schema_version": 3,
        "repo": str(repo),
        "file_count": len(file_entries),
        "function_count": sum(len(file.get("functions", [])) for file in file_entries),
        "files": file_entries,
    }
    write_json(out, payload)
    return payload


def load_code_map(path: Path) -> dict[str, Any]:
    """读取代码地图。"""

    import json

    return json.loads(path.read_text(encoding="utf-8"))


def _iter_source_files(repo: Path) -> list[Path]:
    preferred_roots = [
        repo / "examples",
        repo / "freebsd" / "netinet",
        repo / "freebsd" / "netinet6",
        repo / "lib",
        repo / "dpdk" / "lib" / "ip_frag",
        repo / "tools",
    ]
    files: list[Path] = []
    if repo.exists():
        for root_file in repo.iterdir():
            if not root_file.is_file():
                continue
            if root_file.name in {"Makefile", "README.md", "start.sh"}:
                files.append(root_file)
            elif root_file.name.startswith("config"):
                files.append(root_file)
    for root in preferred_roots:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if path.suffix.lower() not in SOURCE_SUFFIXES or not path.is_file():
                continue
            if root == repo / "lib" and not path.name.startswith("ff_"):
                continue
            files.append(path)

    if files:
        return sorted(files)

    excluded = {"app", "dpdk", ".git", "workspace", "build", "dist"}
    for path in repo.rglob("*"):
        if path.suffix.lower() not in SOURCE_SUFFIXES or not path.is_file():
            continue
        if any(part in excluded for part in path.parts):
            continue
        files.append(path)
    return sorted(files)


def _scan_file(repo: Path, path: Path) -> dict[str, Any]:
    rel_path = path.relative_to(repo).as_posix()
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    includes = _matches(lines, _INCLUDE_RE)
    macros = _matches(lines, _DEFINE_RE)
    statics = _static_symbols(lines)
    declarations = _declaration_snippets(rel_path, lines)
    functions = _extract_functions(rel_path, lines)
    file_snippets = _file_snippets(rel_path, lines)
    keywords = _keyword_hits(text)
    return {
        "path": rel_path,
        "language": _language(path),
        "line_count": len(lines),
        "includes": includes,
        "macros": macros[:80],
        "static_symbols": statics[:80],
        "declarations": declarations[:120],
        "keywords": keywords,
        "file_snippets": file_snippets,
        "functions": functions,
    }


def _matches(lines: list[str], pattern: re.Pattern[str]) -> list[str]:
    found: list[str] = []
    for line in lines:
        match = pattern.match(line)
        if match:
            found.append(match.group(1))
    return sorted(set(found))


def _extract_functions(rel_path: str, lines: list[str]) -> list[dict[str, Any]]:
    functions: list[dict[str, Any]] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        match = _FUNC_RE.match(line)
        start_index = index
        name = match.group(1) if match else ""
        if match is None:
            knr_match = _KNR_FUNC_RE.match(line)
            if knr_match is not None and _looks_like_return_type(lines, index - 1):
                brace_index = _next_nonempty_line(lines, index + 1)
                if brace_index is not None and lines[brace_index].lstrip().startswith("{"):
                    name = knr_match.group(1)
                    start_index = index - 1
                    match = knr_match

        if match is None or name in _CONTROL_NAMES:
            index += 1
            continue
        start = start_index + 1
        end_index = _find_function_end(lines, index)
        snippet_lines = lines[start_index : end_index + 1]
        snippet = "\n".join(snippet_lines[:220])
        functions.append(
            {
                "path": rel_path,
                "symbol": name,
                "line_start": start,
                "line_end": end_index + 1,
                "keywords": _keyword_hits(snippet),
                "text": snippet,
            }
        )
        index = max(end_index + 1, index + 1)
    return functions


def _static_symbols(lines: list[str]) -> list[str]:
    found: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith(("*", "/*", "//", "#include")):
            continue
        if stripped.startswith(_DECLARATION_EXCLUDED_PREFIXES):
            continue
        match = _VNET_DEFINE_RE.match(line) or _STATIC_RE.match(line)
        if match:
            found.append(match.group(1))
    return sorted(set(found))


def _declaration_snippets(rel_path: str, lines: list[str]) -> list[dict[str, Any]]:
    snippets: list[dict[str, Any]] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(_DECLARATION_EXCLUDED_PREFIXES):
            continue
        symbol = ""
        kind = ""
        if stripped.startswith("#define"):
            match = _DEFINE_RE.match(line)
            if match:
                symbol = match.group(1)
                kind = "macro_definition"
        else:
            match = _VNET_DEFINE_RE.match(line) or _STATIC_RE.match(line)
            if match:
                symbol = match.group(1)
                kind = "declaration"
        if not symbol:
            continue
        start = max(0, index - 2)
        end = min(len(lines), index + 3)
        text = "\n".join(lines[start:end])
        snippets.append(
            {
                "path": rel_path,
                "symbol": symbol,
                "line_start": start + 1,
                "line_end": end,
                "keywords": _keyword_hits(text + "\n" + symbol),
                "evidence_kind": kind,
                "text": text,
            }
        )
    return snippets


def _file_snippets(rel_path: str, lines: list[str]) -> list[dict[str, Any]]:
    snippets: list[dict[str, Any]] = []
    for index, line in enumerate(lines):
        window = "\n".join(lines[index : min(len(lines), index + 10)])
        hits = _keyword_hits(window)
        if not hits:
            continue
        if not _is_file_level_snippet(line, window):
            continue
        start = index + 1
        end = min(len(lines), index + 10)
        snippets.append(
            {
                "path": rel_path,
                "symbol": f"file-scope:{start}",
                "line_start": start,
                "line_end": end,
                "keywords": hits,
                "text": window,
            }
        )
        if len(snippets) >= 24:
            break
    return snippets


def _is_file_level_snippet(line: str, window: str) -> bool:
    stripped = line.strip()
    if stripped.startswith(("#", "/*", "*", "//")):
        return True
    if "VNET_DEFINE" in window or "static" in stripped or "inline" in stripped:
        return True
    return any(keyword.lower() in window.lower() for keyword in _KEYWORDS)


def _find_function_end(lines: list[str], start_index: int) -> int:
    balance = 0
    seen_open = False
    for index in range(start_index, len(lines)):
        line = _strip_comments(lines[index])
        balance += line.count("{")
        if "{" in line:
            seen_open = True
        balance -= line.count("}")
        if seen_open and balance <= 0:
            return index
    return min(len(lines) - 1, start_index + 220)


def _looks_like_return_type(lines: list[str], index: int) -> bool:
    if index < 0:
        return False
    line = lines[index].strip()
    if not line or line.startswith("*") or line.startswith("#"):
        return False
    if line.endswith(";") or "(" in line or ")" in line:
        return False
    return bool(re.search(r"[A-Za-z_]", line))


def _next_nonempty_line(lines: list[str], start_index: int) -> int | None:
    for index in range(start_index, len(lines)):
        if lines[index].strip():
            return index
    return None


def _strip_comments(line: str) -> str:
    return line.split("//", 1)[0]


def _keyword_hits(text: str) -> list[str]:
    lowered = text.lower()
    hits = [keyword for keyword in _KEYWORDS if keyword.lower() in lowered]
    return sorted(set(hits), key=str.lower)


def _language(path: Path) -> str:
    if path.suffix.lower() in {".c", ".h"}:
        return "c"
    return "cpp"

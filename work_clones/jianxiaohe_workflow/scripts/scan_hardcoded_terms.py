from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Pattern


DEFAULT_TERMS: tuple[str, ...] = (
    "工资",
    "奖金",
    "报销",
    "借款",
    "还款",
    "货款",
    "餐饮",
    "交通",
    "房租",
    "水电",
    "手续费",
    "社保",
    "公积金",
    "理财",
    "退款",
    "采购",
    "差旅",
    "福利",
    "税费",
    "服务费",
    "咨询费",
    "工程款",
    "材料款",
)
_EXCLUDED_DIRS = {"tests", "__pycache__", ".venv", "venv", "build", "dist", "scripts"}
_EXCLUDED_FILENAMES = {"config.toml", "settings.toml"}


def scan_hardcoded_terms(
    src_dir: Path, terms_file: Path | None = None
) -> dict[str, list[str]]:
    """扫描源码中硬编码业务词。

    terms_file: 可选外部词表，默认使用内置检测规则。
    返回 {文件路径: [违规行描述]}。空dict=通过。
    """
    terms = _load_terms(terms_file)
    if not terms:
        return {}
    pattern = _compile_terms_pattern(terms)
    findings: dict[str, list[str]] = {}
    for filepath in _iter_python_files(src_dir):
        violations = _scan_file(filepath, pattern)
        if violations:
            findings[str(filepath)] = violations
    return findings


class _TermVisitor(ast.NodeVisitor):
    def __init__(self, pattern: Pattern[str], docstring_nodes: set[int]) -> None:
        self.pattern = pattern
        self.docstring_nodes = docstring_nodes
        self.violations: list[str] = []

    def visit_Constant(self, node: ast.Constant) -> None:
        if id(node) in self.docstring_nodes or not isinstance(node.value, str):
            return
        matches = _unique_matches(self.pattern, node.value)
        for term in matches:
            self.violations.append(f"line {node.lineno}: 硬编码业务词 {term!r}")


def _scan_file(filepath: Path, pattern: Pattern[str]) -> list[str]:
    source = filepath.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(filepath), type_comments=True)
    except SyntaxError as exc:
        return [f"line {exc.lineno or 0}: 语法错误：{exc.msg}"]
    visitor = _TermVisitor(pattern, _docstring_node_ids(tree))
    visitor.visit(tree)
    return visitor.violations


def _load_terms(terms_file: Path | None) -> tuple[str, ...]:
    if terms_file is None:
        return DEFAULT_TERMS
    lines = Path(terms_file).read_text(encoding="utf-8").splitlines()
    return tuple(line.strip() for line in lines if line.strip() and not line.startswith("#"))


def _compile_terms_pattern(terms: tuple[str, ...]) -> Pattern[str]:
    escaped = [re.escape(term) for term in sorted(set(terms), key=len, reverse=True)]
    return re.compile("|".join(escaped))


def _iter_python_files(src_dir: Path) -> list[Path]:
    root = Path(src_dir)
    if root.is_file():
        return [root] if _is_scannable(root) else []
    return sorted(path for path in root.rglob("*.py") if _is_scannable(path))


def _is_scannable(path: Path) -> bool:
    lowered_parts = {part.lower() for part in path.parts}
    if lowered_parts.intersection(_EXCLUDED_DIRS):
        return False
    return path.name.lower() not in _EXCLUDED_FILENAMES


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                if isinstance(first.value.value, str):
                    ids.add(id(first.value))
    return ids


def _unique_matches(pattern: Pattern[str], text: str) -> list[str]:
    seen: set[str] = set()
    matches: list[str] = []
    for match in pattern.finditer(text):
        term = match.group(0)
        if term not in seen:
            seen.add(term)
            matches.append(term)
    return matches

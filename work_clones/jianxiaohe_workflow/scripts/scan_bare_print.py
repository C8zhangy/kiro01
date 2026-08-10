from __future__ import annotations

import ast
from pathlib import Path


def scan_bare_print(src_dir: Path) -> dict[str, list[str]]:
    """检测裸print调用（非logging）。返回 {文件路径: [违规描述]}。"""
    findings: dict[str, list[str]] = {}
    for filepath in _iter_python_files(src_dir):
        violations = _scan_file(filepath)
        if violations:
            findings[str(filepath)] = violations
    return findings


class _BarePrintVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.violations: list[str] = []

    def visit_Call(self, node: ast.Call) -> None:
        qualname = _qualified_name(node.func)
        if qualname in {"print", "builtins.print"}:
            self.violations.append(f"line {node.lineno}: 裸 print 调用")
        self.generic_visit(node)


def _scan_file(filepath: Path) -> list[str]:
    source = filepath.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(filepath), type_comments=True)
    except SyntaxError as exc:
        return [f"line {exc.lineno or 0}: 语法错误：{exc.msg}"]
    visitor = _BarePrintVisitor()
    visitor.visit(tree)
    return visitor.violations


def _iter_python_files(src_dir: Path) -> list[Path]:
    root = Path(src_dir)
    if root.is_file():
        return [root] if root.suffix == ".py" else []
    return sorted(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)


def _qualified_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _qualified_name(node.value)
        if parent:
            return f"{parent}.{node.attr}"
    return None

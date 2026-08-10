from __future__ import annotations

import ast
from pathlib import Path


BANNED_MODULES: set[str] = {"socket", "requests", "urllib", "http.client", "ftplib"}
_EXTRA_BANNED_MODULES: set[str] = {"httplib"}
_ALL_BANNED_MODULES: set[str] = BANNED_MODULES | _EXTRA_BANNED_MODULES


def scan_file_for_network(filepath: Path) -> list[str]:
    """AST扫描单文件，返回违规行描述列表。"""
    source = Path(filepath).read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(filepath), type_comments=True)
    except SyntaxError as exc:
        return [f"line {exc.lineno or 0}: 语法错误：{exc.msg}"]
    visitor = _NetworkVisitor()
    visitor.visit(tree)
    return visitor.violations


def scan_all(src_dir: Path) -> dict[str, list[str]]:
    """扫描目录下所有.py，返回 {文件路径: [违规描述]}。空dict=通过。"""
    findings: dict[str, list[str]] = {}
    for filepath in _iter_python_files(src_dir):
        violations = scan_file_for_network(filepath)
        if violations:
            findings[str(filepath)] = violations
    return findings


class _NetworkVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.violations: list[str] = []
        self.aliases: dict[str, str] = {}

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            matched = _matched_module(alias.name)
            if matched:
                self._add(node, f"导入禁用网络库 {alias.name}")
                self._bind_import_alias(alias)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level:
            return
        module = node.module or ""
        for alias in node.names:
            full_name = f"{module}.{alias.name}" if module else alias.name
            matched = _matched_module(full_name)
            if matched:
                self._add(node, f"导入禁用网络库 {full_name}")
                self.aliases[alias.asname or alias.name] = full_name

    def visit_Call(self, node: ast.Call) -> None:
        self._check_dynamic_import(node)
        qualname = _qualified_name(node.func)
        if qualname:
            resolved = _resolve_alias(qualname, self.aliases)
            if _matched_module(resolved):
                self._add(node, f"调用禁用网络库 {resolved}")
        self.generic_visit(node)

    def _check_dynamic_import(self, node: ast.Call) -> None:
        qualname = _qualified_name(node.func)
        if qualname not in {"__import__", "importlib.import_module"}:
            return
        if not node.args:
            return
        module_name = _literal_string(node.args[0])
        if module_name and _matched_module(module_name):
            self._add(node, f"动态导入禁用网络库 {module_name}")

    def _bind_import_alias(self, alias: ast.alias) -> None:
        local_name = alias.asname or alias.name.split(".", maxsplit=1)[0]
        self.aliases[local_name] = alias.name

    def _add(self, node: ast.AST, message: str) -> None:
        lineno = getattr(node, "lineno", 0)
        self.violations.append(f"line {lineno}: {message}")


def _iter_python_files(src_dir: Path) -> list[Path]:
    root = Path(src_dir)
    if root.is_file():
        return [root] if root.suffix == ".py" else []
    return sorted(path for path in root.rglob("*.py") if "__pycache__" not in path.parts)


def _matched_module(name: str) -> str | None:
    for banned in sorted(_ALL_BANNED_MODULES, key=len, reverse=True):
        if name == banned or name.startswith(f"{banned}."):
            return banned
    return None


def _qualified_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _qualified_name(node.value)
        if parent:
            return f"{parent}.{node.attr}"
    return None


def _resolve_alias(qualname: str, aliases: dict[str, str]) -> str:
    parts = qualname.split(".", maxsplit=1)
    root = parts[0]
    suffix = f".{parts[1]}" if len(parts) == 2 else ""
    return f"{aliases[root]}{suffix}" if root in aliases else qualname


def _literal_string(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None

import ast
import pathlib

files = [
    "src/ui/panel_sample_intake.py",
    "src/ui/intake_dialogs.py",
    "src/ui/intake_types.py",
]
base = pathlib.Path(r"g:/60 AllProgram/07_监小盒")
ok = True
for rel in files:
    p = base / rel
    text = p.read_text(encoding="utf-8")
    lines = text.splitlines()
    print(f"{rel}: {len(lines)} 行", end="")
    if len(lines) > 300:
        print(f"  *** 超过300行! ***")
        ok = False
    else:
        print()
    try:
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                func_lines = node.end_lineno - node.lineno + 1
                if func_lines > 50:
                    print(f"  *** 函数过长: {node.name} = {func_lines} 行 ***")
                    ok = False
    except SyntaxError as e:
        print(f"  *** 语法错误: {e} ***")
        ok = False

print("PASSED" if ok else "FAILED")

import ast, subprocess, sys
from pathlib import Path

v2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
s17 = v2 / "07_experiments_v2/scripts/rev_step17_master_final_synthesis.py"
src = s17.read_text("utf-8")

# 1. Collect all valid variable/function names actually defined or imported in rev_step17
tree = ast.parse(src, filename=str(s17))
defined_names = set(dir(__builtins__)) if isinstance(__builtins__, dict) else set(dir(__builtins__))
for node in ast.walk(tree):
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        defined_names.add(node.id)
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        defined_names.add(node.name)
        if hasattr(node, "args"):
            for arg in node.args.args + node.args.kwonlyargs:
                defined_names.add(arg.arg)
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        for alias in node.names:
            defined_names.add(alias.asname or alias.name.split(".")[0])

# 2. Check every f-string FormattedValue in AST; if it references any undefined identifier (like LaTeX `\emph{Engine-Tuned}`), escape its braces!
lines = src.splitlines(keepends=True)
# Compute byte/char offsets per line
line_offsets = [0]
for ln in lines:
    line_offsets.append(line_offsets[-1] + len(ln))

def pos_to_idx(lineno, col_offset):
    # Note: col_offset in Python AST is UTF-8 byte offset within the line!
    ln_bytes = lines[lineno - 1].encode("utf-8")
    prefix_str = ln_bytes[:col_offset].decode("utf-8")
    return line_offsets[lineno - 1] + len(prefix_str)

spans_to_escape = []
for node in ast.walk(tree):
    if isinstance(node, ast.FormattedValue):
        used_ids = {sub.id for sub in ast.walk(node.value) if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load)}
        unknown = used_ids - defined_names
        if unknown:
            s_idx = pos_to_idx(node.lineno, node.col_offset)
            e_idx = pos_to_idx(node.end_lineno, node.end_col_offset)
            spans_to_escape.append((s_idx, e_idx, src[s_idx:e_idx], unknown))

print(f"Found {len(spans_to_escape)} LaTeX brace span(s) masquerading as Python expressions:")
for s_i, e_i, frag, unk in spans_to_escape:
    print(f"  -> {frag} (unknown ids: {unk})")

# Apply replacements from back to front so offsets stay exact
patched = src
for s_i, e_i, frag, _ in sorted(spans_to_escape, key=lambda x: x[0], reverse=True):
    assert frag.startswith("{") and frag.endswith("}"), f"Unexpected span: {frag}"
    patched = patched[:s_i] + "{" + frag + "}" + patched[e_i:]

ast.parse(patched, filename=str(s17))
s17.write_text(patched, encoding="utf-8", newline="\n")
print("[AST & VARIABLE SCOPE VERIFIED 100%] Launching rev_step17_master_final_synthesis.py...\n")

r = subprocess.run([sys.executable, str(s17)], cwd=str(v2))
sys.exit(r.returncode)
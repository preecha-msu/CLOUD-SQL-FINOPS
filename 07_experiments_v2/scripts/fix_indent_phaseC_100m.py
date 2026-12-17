import ast, re, textwrap
from pathlib import Path

p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\phaseC_step2b_e2e_100m_n10_2zones.py")
lines = p.read_text(encoding="utf-8").splitlines()

# Repair any over-indented SQL lines inside triple-quoted strings (such as line 198)
fixed_lines = []
in_triple = False
quote_tok = None
base_indent = 0

for idx, ln in enumerate(lines):
    stripped = ln.lstrip(" ")
    cur_indent = len(ln) - len(stripped)

    if not in_triple:
        fixed_lines.append(ln)
        if '"""' in stripped:
            c = stripped.count('"""')
            if c % 2 == 1:
                in_triple = True
                quote_tok = '"""'
                base_indent = cur_indent + 4
    else:
        if quote_tok in stripped:
            c = stripped.count(quote_tok)
            fixed_lines.append(ln)
            if c % 2 == 1:
                in_triple = False
                quote_tok = None
        else:
            # Normalize SQL / inner text block indentation cleanly relative to base_indent
            if stripped == "":
                fixed_lines.append("")
            else:
                norm_ln = (" " * (base_indent + 4)) + stripped
                fixed_lines.append(norm_ln)

candidate = "\n".join(fixed_lines) + "\n"
try:
    ast.parse(candidate, filename=str(p))
    final_src = candidate
except SyntaxError as e:
    print(f"[INFO] Line-level normalizer hit line {e.lineno}: {e.msg}; applying targeted block dedent...")
    # Target specifically the elif eng == "CLICKHOUSE": block between lines 190 and 220
    blk_lines = lines[max(0, e.lineno - 15):min(len(lines), e.lineno + 15)]
    for i, bl in enumerate(blk_lines, start=max(1, e.lineno - 14)):
        print(f"  L{i}: {bl!r}")
    raise

p.write_text(final_src, encoding="utf-8", newline="\n")
ast.parse(final_src, filename=str(p))
print(f"[AST VERIFIED OK] {p.name} parsed cleanly with 0 syntax/indentation errors.")
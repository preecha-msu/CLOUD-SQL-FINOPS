import ast
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
p = V2 / "07_experiments_v2/scripts/rev4_step04_surgical_manuscript_tables_and_fig1.py"
txt = p.read_text(encoding="utf-8-sig").replace("\ufeff", "")

# Parse AST and wrap every string replacement arg in re.sub / re.subn (except \1 backrefs) with `lambda _: ...`
# Easier & cleaner: replace the 4 specific LaTeX re.sub calls in section 5.5-5.7 with callable lambda _:
targets = [
    (
        '        "whereas MySQL~8.4.9 utilizes parallel sort-index loaders "',
        '    lambda _: (\n        "whereas MySQL~8.4.9 utilizes parallel sort-index loaders "'
    ),
    (
        '        "refactoring \\\\texttt{M4\\\\_BASE} to \\\\texttt{M4\\\\_OPT} delivers $1.86\\\\times$--$3.28\\\\times$ speedups across every disk tier; "',
        '    lambda _: (\n        "refactoring \\\\texttt{M4\\\\_BASE} to \\\\texttt{M4\\\\_OPT} delivers $1.86\\\\times$--$3.28\\\\times$ speedups across every disk tier; "'
    ),
    (
        '    "and \\\\FinOpsRealTpchParqRatio{} on DuckDB Parquet \\\\texttt{ZSTD(3)} ($26.0\\\\text{ B/row}$; end-to-end raw-CSV-to-Parquet materialization $39.02\\\\text{ s}$ for $1{,}825.5\\\\text{ MiB}$, warm \\\\texttt{Q6} $0.32\\\\text{ s}$),",',
        '    lambda _: "and \\\\FinOpsRealTpchParqRatio{} on DuckDB Parquet \\\\texttt{ZSTD(3)} ($26.0\\\\text{ B/row}$; end-to-end raw-CSV-to-Parquet materialization $39.02\\\\text{ s}$ for $1{,}825.5\\\\text{ MiB}$, warm \\\\texttt{Q6} $0.32\\\\text{ s}$),",'
    ),
    (
        '    r"\\\\caption{Out-of-sample local-to-cloud resource-vector calibration (\\\\FinOpsRvMatchedWarmCells{} warm cells + $100\\\\text{M}$ extrapolation)',
        '    lambda _: r"\\\\caption{Out-of-sample local-to-cloud resource-vector calibration (\\\\FinOpsRvMatchedWarmCells{} warm cells + $100\\\\text{M}$ extrapolation)'
    ),
]

# Use AST transformation so we don't depend on exact string escaping
tree = ast.parse(txt)
lines = txt.splitlines(keepends=True)

# Find all re.sub(...) calls where 2nd arg is not already a Lambda and does not contain \1
edits = []
for node in ast.walk(tree):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if isinstance(node.func.value, ast.Name) and node.func.value.id == "re" and node.func.attr in ("sub", "subn"):
            if len(node.args) >= 2 and not isinstance(node.args[1], ast.Lambda):
                arg2 = node.args[1]
                # Extract exact source segment of arg2
                seg = ast.get_source_segment(txt, arg2)
                if seg and r"\1" not in seg:
                    edits.append((arg2.lineno, arg2.col_offset, arg2.end_lineno, arg2.end_col_offset, seg))

# Apply from bottom to top so line/col offsets remain exact
line_offsets = [0]
for ln in lines:
    line_offsets.append(line_offsets[-1] + len(ln))

txt_mod = txt
for sl, sc, el, ec, seg in sorted(edits, reverse=True):
    start_idx = line_offsets[sl - 1] + sc
    end_idx = line_offsets[el - 1] + ec
    txt_mod = txt_mod[:start_idx] + f"(lambda _: {seg})" + txt_mod[end_idx:]

ast.parse(txt_mod)
p.write_text(txt_mod, encoding="utf-8", newline="\n")
print(f"[OK] Wrapped {len(edits)} LaTeX re.sub replacement arguments in safe callables & AST-verified!")
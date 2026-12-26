import ast, re
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

s17_txt = (EXP / "scripts/rev_step17_master_final_synthesis.py").read_text(encoding="utf-8")
s17_lines = s17_txt.splitlines()
i_start = next(i for i, ln in enumerate(s17_lines) if "fig, ax = plt.subplots(figsize=(11.6, 4.25))" in ln)
i_end = next(i for i in range(i_start, len(s17_lines)) if "fig1_dev = SUB_DEV / " in s17_lines[i])

print(f"=== [INSPECT] rev_step17 Figure 1 block (L{i_start+1}..L{i_end+3}) free variables ===")
raw_block = s17_lines[i_start : i_end + 3]
base_indent = len(raw_block[0]) - len(raw_block[0].lstrip())
dedented = "\n".join(
    (ln[base_indent:] if ln.startswith(" " * base_indent) else ln) if ln.strip() else ""
    for ln in raw_block
)
tree = ast.parse(dedented)
assigned = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
loaded = sorted({n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)} - assigned - set(dir(__builtins__)))
print("  Required external names:", loaded)

for idx, ln in enumerate(raw_block, i_start + 1):
    if any(v in ln for v in loaded if v not in ("plt", "FancyBboxPatch", "FancyArrowPatch", "SUB_DEV")):
        print(f"  L{idx:03d}: {ln.strip()}")

# Check definitions of those variables earlier in rev_step17
print("\n=== [DEFINITIONS IN rev_step17] ===")
for v in loaded:
    if v in ("plt", "FancyBboxPatch", "FancyArrowPatch", "SUB_DEV", "grand_runs", "total_csv_cnt"):
        continue
    for idx, ln in enumerate(s17_lines[:i_start], 1):
        if re.search(rf"\b{re.escape(v)}\s*=", ln):
            print(f"  {v:<18} @ L{idx:03d}: {ln.strip()}")
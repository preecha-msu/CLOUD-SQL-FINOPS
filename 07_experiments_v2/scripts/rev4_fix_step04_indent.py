import ast, re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
p = V2 / "07_experiments_v2/scripts/rev4_step04_surgical_manuscript_tables_and_fig1.py"

# Read with utf-8-sig to strip any Windows PowerShell UTF-8 BOM (U+FEFF) automatically
txt = p.read_text(encoding="utf-8-sig").replace("\ufeff", "")

pattern = re.compile(
    r"(?:import textwrap\s*)?m_f1\s*=\s*re\.search\([\s\S]*?exec\(f1_code,\s*ns_f1\)"
)

safe_fig1_runner = '''s17_lines = s17_txt.splitlines()
i_start = next(i for i, ln in enumerate(s17_lines) if "fig, ax = plt.subplots(figsize=(11.6, 4.25))" in ln)
i_end = next(i for i in range(i_start, len(s17_lines)) if "fig1_dev = SUB_DEV / " in s17_lines[i])
raw_block = s17_lines[i_start : i_end + 3]
base_indent = len(raw_block[0]) - len(raw_block[0].lstrip())
wrapped_lines = ["def _draw_pure_vector_fig1():"]
for rln in raw_block:
    if rln.strip() == "":
        wrapped_lines.append("")
    else:
        ded = rln[base_indent:] if rln.startswith(" " * base_indent) else rln
        wrapped_lines.append("    " + ded)
wrapped_lines.append("_draw_pure_vector_fig1()")
f1_code = "\\n".join(wrapped_lines)
ast.parse(f1_code)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
ns_f1 = {
    "plt": plt,
    "FancyBboxPatch": FancyBboxPatch,
    "FancyArrowPatch": FancyArrowPatch,
    "grand_runs": GRAND_RUNS,
    "total_csv_cnt": GRAND_CSVS,
    "SUB_DEV": SUB,
}
exec(f1_code, ns_f1)'''

assert pattern.search(txt) is not None, "Could not locate Fig 1 exec block in rev4_step04!"
if "import ast," not in txt and "import ast\n" not in txt:
    txt = "import ast\n" + txt

txt_fixed = pattern.sub(lambda _: safe_fig1_runner, txt, count=1)
ast.parse(txt_fixed)
p.write_text(txt_fixed, encoding="utf-8", newline="\n")
print("[OK] Stripped BOM & AST-verified rev4_step04_surgical_manuscript_tables_and_fig1.py!")
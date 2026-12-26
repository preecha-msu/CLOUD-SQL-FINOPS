import ast, re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
p = V2 / "07_experiments_v2/scripts/rev4_step04_surgical_manuscript_tables_and_fig1.py"

# 1) Inspect actual lines around fig7 in main.tex so we verify exact anchor
mt_now = (SUB / "main.tex").read_text(encoding="utf-8")
idx_f7 = mt_now.find("figures/fig7")
print("=== [INSPECT main.tex BEFORE figures/fig7] ===")
snippet = mt_now[max(0, idx_f7 - 900) : idx_f7 + 120]
for ln in snippet.splitlines():
    print("  ", ln[:130])

# 2) Patch rev4_step04 anchor to match the calibration \item right before \end{itemize} + fig7 regardless of figure width
txt = p.read_text(encoding="utf-8-sig").replace("\ufeff", "")
old_line_pat = re.compile(r'old_sec72_bullet\s*=\s*re\.search\([^\n]+\n')

flexible_anchor = (
    r'old_sec72_bullet = re.search('
    r'r"\\item \\textbf\{(?:Within-Scale Rank|Two-Regime Local-to-Cloud|Out-of-Sample Local-to-Cloud|Local-to-Cloud)[\s\S]*?(?=\\end\{itemize\}\s*\\begin\{figure\*\}\[!t\][\s\S]{0,180}?figures/fig7)", '
    r'mt)' + "\n"
)

assert old_line_pat.search(txt) is not None, "Could not locate old_sec72_bullet line in rev4_step04!"
txt_fixed = old_line_pat.sub(lambda _: flexible_anchor, txt, count=1)
ast.parse(txt_fixed)
p.write_text(txt_fixed, encoding="utf-8", newline="\n")
print("\n[OK] Updated Sec 7.2 regex anchor cleanly & AST-verified!")
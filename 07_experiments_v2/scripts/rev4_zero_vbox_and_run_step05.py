import re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
STEP4 = V2 / "07_experiments_v2/scripts/rev4_step04_surgical_manuscript_tables_and_fig1.py"
STEP5 = V2 / "07_experiments_v2/scripts/rev4_step05_fulltext_verifier_and_final_seal.py"

# 1) Inspect main.log briefly to confirm exact page where the 5.30pt \vbox occurred
log_p = SUB / "main.log"
if log_p.exists():
    ltxt = log_p.read_text(encoding="utf-8", errors="replace")
    for m in re.finditer(r".{0,120}Overfull \\vbox.{0,120}", ltxt, flags=re.DOTALL):
        snip = " ".join(m.group(0).splitlines())
        print("  [LOG DIAG]:", snip[:180])

# 2) Apply uniform compact \arraystretch{0.85} across ALL 9 tables (especially tab1 + tab2 stacked pair!)
#    and widen tab2 pre-resizebox columns slightly so \resizebox{\textwidth}{!} scales height down cleanly by ~15pt.
for tp in sorted((SUB / "tables").glob("tab*.tex")):
    tt = tp.read_text(encoding="utf-8")
    if r"\renewcommand{\arraystretch}" in tt:
        tt = re.sub(r"\\renewcommand\{\\arraystretch\}\{[0-9.]+\}", r"\\renewcommand{\\arraystretch}{0.85}", tt)
    elif r"\scriptsize" in tt:
        tt = tt.replace("\\scriptsize\n", "\\scriptsize\n\\renewcommand{\\arraystretch}{0.85}\n", 1)
    elif r"\centering" in tt:
        tt = tt.replace("\\centering\n", "\\centering\n\\renewcommand{\\arraystretch}{0.85}\n", 1)

    if tp.name == "tab2_hardware_taxonomy_parity.tex":
        tt = tt.replace(
            r"\begin{tabular}{llL{4.8cm}L{5.1cm}L{3.4cm}}",
            r"\begin{tabular}{llL{5.2cm}L{5.5cm}L{3.6cm}}"
        )
    tp.write_text(tt, encoding="utf-8", newline="\n")
    print(f"  [COMPACTED TABLE] {tp.name}")

# Sync the same tab2 geometry into rev4_step04 so single-command reproduction stays 100% deterministic
s4_txt = STEP4.read_text(encoding="utf-8")
s4_txt = s4_txt.replace(r"\renewcommand{\arraystretch}{0.88}", r"\renewcommand{\arraystretch}{0.85}")
s4_txt = s4_txt.replace(
    r"\begin{tabular}{llL{4.8cm}L{5.1cm}L{3.4cm}}",
    r"\begin{tabular}{llL{5.2cm}L{5.5cm}L{3.6cm}}"
)
STEP4.write_text(s4_txt, encoding="utf-8", newline="\n")

# 3) Also set \dbltopfraction{0.88} (preventing LaTeX from over-packing two giant tables > \textheight on one page)
s5_txt = STEP5.read_text(encoding="utf-8")
s5_txt = s5_txt.replace(r"\renewcommand{\topfraction}{0.92}", r"\renewcommand{\topfraction}{0.88}")
s5_txt = s5_txt.replace(r"\renewcommand{\dbltopfraction}{0.92}", r"\renewcommand{\dbltopfraction}{0.88}")
s5_txt = s5_txt.replace(r"\renewcommand{\floatpagefraction}{0.88}", r"\renewcommand{\floatpagefraction}{0.82}")
s5_txt = s5_txt.replace(r"\renewcommand{\dblfloatpagefraction}{0.88}", r"\renewcommand{\dblfloatpagefraction}{0.82}")
STEP5.write_text(s5_txt, encoding="utf-8", newline="\n")
print("  [READY] Updated float-page fractions & all 9 tables. Executing rev4_step05 now...")
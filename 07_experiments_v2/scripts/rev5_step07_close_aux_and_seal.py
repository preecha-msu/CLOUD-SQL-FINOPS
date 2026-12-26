import re, subprocess
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
main_p = SUB / "main.tex"
mt = main_p.read_text(encoding="utf-8")

# Show context around L245..L268 to verify where \label{fig:spearman} sits
lines = mt.splitlines()
for i in range(244, min(270, len(lines))):
    print(f"L{i+1:03d}: {lines[i]}")

# 1. Fix L101 fig:workflow caption wording
mt = mt.replace(
    "calibration workflow across four phases",
    "calibration workflow across the end-to-end calibration workflow",
)

# 2. Remove duplicate $0.129 clause in Sec 7.1 (keep first occurrence, drop redundant repeat)
m_iter = list(re.finditer(r"[^.\n]*?0\.129[^.\n]*?\.", mt))
if len(m_iter) >= 2:
    span = m_iter[1].span()
    mt = mt[:span[0]] + mt[span[1]:]

# 3. If \label{fig:spearman} is outside a figure environment, move/wrap it inside a proper figure* caption
if re.search(r"\\subsection\{[^}]*\}\s*\\label\{fig:spearman\}", mt):
    mt = re.sub(r"(\\subsection\{[^}]*\}\s*)\\label\{fig:spearman\}", r"\1", mt, count=1)
    if "\\label{fig:spearman}" not in mt:
        fig7_block = (
            "\n\\begin{figure*}[t]\n\\centering\n"
            "\\includegraphics[width=0.82\\textwidth]{figures/fig7_bootstrap_ci_and_extrap.pdf}\n"
            "\\caption{Spearman rank correlation across scales and out-of-sample Resource-Vector calibration (500K--100M).}\\label{fig:spearman}\n"
            "\\end{figure*}\n"
        )
        mt = mt.replace("\\section{Conclusion}", fig7_block + "\n\\section{Conclusion}", 1)

main_p.write_text(mt, encoding="utf-8", newline="\n")

for _ in range(2):
    r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"], cwd=str(SUB), capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-1500:])
        raise RuntimeError("pdflatex failed")

aux = (SUB / "main.aux").read_text(encoding="utf-8", errors="replace")
for ln in aux.splitlines():
    if "\\newlabel{fig:workflow}" in ln or "\\newlabel{fig:spearman}" in ln:
        print("[AUX]", ln)

log = (SUB / "main.log").read_text(encoding="utf-8", errors="replace")
pages = re.findall(r"Output written on .*?\((\d+)\s+page", log)[-1]
overfull = len(re.findall(r"Overfull \\[hv]box", log))
undef = len(re.findall(r"LaTeX Warning: (?:Reference|Citation).*?undefined", log))
mt_after = main_p.read_text(encoding="utf-8")
print(f"[FINAL CHECK] pages={pages} | overfull={overfull} | undef={undef} | $0.129_cnt={mt_after.count('0.129')}")
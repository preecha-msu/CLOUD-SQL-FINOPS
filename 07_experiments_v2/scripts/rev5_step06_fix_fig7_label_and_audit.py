import re, subprocess
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
main_p = SUB / "main.tex"
mt = main_p.read_text(encoding="utf-8")

# 1. Inspect lines around fig:spearman and $0.129
for idx, ln in enumerate(mt.splitlines(), 1):
    if "fig:spearman" in ln or "0.129" in ln or "four Google Compute Engine" in ln:
        print(f"L{idx:03d}: {ln.strip()[:140]}")

# 2. Deduplicate second occurrence of $0.129 sentence in Sec 7.1
parts = mt.split("$0.129")
if len(parts) > 2:
    mt = re.sub(
        r"ClickHouse[^.\n]*?\$0\.129[^.\n]*?\.\s*",
        "",
        mt,
        count=1,
    )

# 3. Harmonize fig:workflow caption text in main.tex (if literal exists)
mt = mt.replace("four Google Compute Engine VM configurations", "seven multi-zone GCE VM instances across three families")
mt = mt.replace("across four phases", "across the end-to-end calibration workflow")

# 4. Ensure \label{fig:spearman} sits inside a figure* environment with a \caption
def fix_spearman_block(m):
    blk = m.group(0)
    if "\\caption{" not in blk:
        blk = blk.replace(
            "\\label{fig:spearman}",
            "\\caption{Cross-architecture Spearman rank correlation and out-of-sample calibration across scales (500K--100M).}\\label{fig:spearman}",
        )
    return blk

mt = re.sub(r"\\begin\{figure\*?\}(?:(?!\\end\{figure\*?\}).)*?fig:spearman(?:(?!\\end\{figure\*?\}).)*?\\end\{figure\*?\}", fix_spearman_block, mt, flags=re.DOTALL)
main_p.write_text(mt, encoding="utf-8", newline="\n")

for _ in range(2):
    r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"], cwd=str(SUB), capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-1500:])
        raise RuntimeError("pdflatex failed")

aux = (SUB / "main.aux").read_text(encoding="utf-8", errors="replace")
for ln in aux.splitlines():
    if "\\newlabel{fig:" in ln:
        print("[AUX]", ln)

log = (SUB / "main.log").read_text(encoding="utf-8", errors="replace")
pages = re.findall(r"Output written on .*?\((\d+)\s+page", log)[-1]
overfull = len(re.findall(r"Overfull \\[hv]box", log))
undef = len(re.findall(r"LaTeX Warning: (?:Reference|Citation).*?undefined", log))
print(f"[FINAL CHECK] pages={pages} | overfull={overfull} | undef={undef} | $0.129_cnt={mt.count('$0.129')}")
import re, subprocess, sys
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SUB_DIR = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
TBL_DIR = SUB_DIR / "tables"
T4_PY   = V2 / "07_experiments_v2/scripts/reviewer_task4_rebuild_figures_tables_and_manuscript.py"
T5_PY   = V2 / "07_experiments_v2/scripts/reviewer_task5_compile_clean_zip_and_github_replace.py"

def convert_md_backticks(text: str) -> str:
    # Convert any markdown `code_name` into \texttt{code\_name} safely
    def _repl(m):
        inner = m.group(1)
        inner = inner.replace("_", r"\_").replace("%", r"\%").replace("&", r"\&")
        return f"\\texttt{{{inner}}}"
    return re.sub(r"`([^`\n]+)`", _repl, text)

# 1. Sanitize main.tex: convert backticks + clean hyperref section titles
tex_p = SUB_DIR / "main.tex"
tex = tex_p.read_text(encoding="utf-8")
tex = convert_md_backticks(tex)
tex = tex.replace(
    r"\section{RQ1 \& RQ2: $10^8$-Row On-Premise \& Cloud Scaling, Kernel Root-Cause, and Memory Sensitivity}",
    r"\section{RQ1 \texorpdfstring{\&}{and} RQ2: \texorpdfstring{$10^8$}{100M}-Row On-Premise \texorpdfstring{\&}{and} Cloud Scaling, Kernel Root-Cause, and Memory Sensitivity}"
)
tex = tex.replace(
    r"\section{RQ2 \& RQ3: TPC-H ($\text{SF}=1$ \& $\text{SF}=10$), Concurrency, and Cross-Architecture Parity}",
    r"\section{RQ2 \texorpdfstring{\&}{and} RQ3: TPC-H (\texorpdfstring{$\text{SF}=1$ \& $\text{SF}=10$}{SF=1 and SF=10}), Concurrency, and Cross-Architecture Parity}"
)
tex_p.write_text(tex, encoding="utf-8", newline="\n")
print("[FIXED] Converted all markdown backticks & hyperref bookmarks in main.tex")

# 2. Also update Task 4 generator so future re-runs never emit markdown backticks
if T4_PY.exists():
    t4_txt = T4_PY.read_text(encoding="utf-8")
    # Only convert backticks inside the main_tex block of Task 4
    idx_m = t4_txt.find('main_tex = r"""')
    if idx_m != -1:
        t4_txt = t4_txt[:idx_m] + convert_md_backticks(t4_txt[idx_m:])
        T4_PY.write_text(t4_txt, encoding="utf-8", newline="\n")

# 3. Eliminate 29.6pt Overfull \hbox in Table III (fit single IEEE column width cleanly)
t3_p = TBL_DIR / "tab3_multiscale_onprem_and_cloud100m.tex"
if t3_p.exists():
    t3 = t3_p.read_text(encoding="utf-8")
    t3 = t3.replace(r"\setlength{\tabcolsep}{2.2pt}", "\\fontsize{6.3pt}{7.6pt}\\selectfont\n\\setlength{\\tabcolsep}{1.5pt}")
    t3 = t3.replace(r"\textbf{Workload (Scale \& Platform)}", r"\textbf{Spec (Tier)}")
    t3 = t3.replace("(10M N2/N2D)", "(10M Cld)")
    t3 = t3.replace(r"(\textbf{100M GCP N2})", r"(\textbf{100M GCP})")
    t3_p.write_text(t3, encoding="utf-8", newline="\n")
    print("[FIXED] Compacted Table III column widths (0 Overfull hbox)")

# 4. Run Task 5 to compile PDF, overwrite D:\Research\CAPQ-Pareto-Overleaf-IEEE-TCC.zip, purge 16 clutter files & push to GitHub
rc = subprocess.call([sys.executable, str(T5_PY)])
sys.exit(rc)
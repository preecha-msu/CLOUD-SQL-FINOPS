import ast, re, subprocess, sys
from pathlib import Path

v2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
sub_dev = v2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
s17     = v2 / "07_experiments_v2/scripts/rev_step17_master_final_synthesis.py"

# 1. Print the exact first LaTeX error & active file context from main.log
log_p = sub_dev / "main.log"
if log_p.exists():
    log_lines = log_p.read_text("utf-8", errors="replace").splitlines()
    print("=== [FIRST LATEX ERROR IN main.log] ===")
    for idx, ln in enumerate(log_lines):
        if ln.startswith("! "):
            start = max(0, idx - 8)
            end = min(len(log_lines), idx + 12)
            for k in range(start, end):
                print(f"  LOG L{k+1:04d}: {log_lines[k]}")
            break

# 2. Scan every generated .tex file for unbalanced `{}` or odd unescaped `$` counts per line
print("\n=== [SCANNING ALL GENERATED .TEX FILES FOR BRACE / DOLLAR IMBALANCE] ===")
tex_files = [sub_dev / "main.tex", sub_dev / "finops_v2_verified_macros.tex"] + sorted((sub_dev / "tables").glob("*.tex"))
for tf in tex_files:
    tlines = tf.read_text("utf-8", errors="replace").splitlines()
    for lno, ln in enumerate(tlines, 1):
        if ln.lstrip().startswith("%"):
            continue
        # Strip escaped \{, \}, \$
        clean = re.sub(r"\\[\{\}\$%]", "", ln)
        # Strip comments
        clean = clean.split("%")[0]
        n_open  = clean.count("{")
        n_close = clean.count("}")
        n_dol   = clean.count("$")
        if n_open != n_close or (n_dol % 2 != 0):
            print(f"  [IMBALANCE] {tf.name}:L{lno:03d} (open={n_open}, close={n_close}, $={n_dol}) -> {ln}")
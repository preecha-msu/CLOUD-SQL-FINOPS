import subprocess, sys
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ANA_DIR = V2 / "08_analysis_and_manuscript_v2"
SUB_DIR = ANA_DIR / "ieee_tcc_submission"
T3_PY   = V2 / "07_experiments_v2/scripts/reviewer_task3_rigorous_stats_and_finops.py"
T5_PY   = V2 / "07_experiments_v2/scripts/reviewer_task5_compile_clean_zip_and_github_replace.py"

# 1. Patch Task 3 generator so future re-runs always emit \ensuremath{\times}
if T3_PY.exists():
    t3_txt = T3_PY.read_text(encoding="utf-8")
    t3_txt = t3_txt.replace(r"\times}", r"\ensuremath{\times}}")
    T3_PY.write_text(t3_txt, encoding="utf-8", newline="\n")

# 2. Patch both copies of finops_v2_verified_macros.tex (works safely in BOTH text mode and $math$ mode!)
for mp in (ANA_DIR / "finops_v2_verified_macros.tex", SUB_DIR / "finops_v2_verified_macros.tex"):
    if mp.exists():
        m_txt = mp.read_text(encoding="utf-8")
        m_txt = m_txt.replace(r"\ensuremath{\times}", "__ENS_TIMES__")
        m_txt = m_txt.replace(r"\times", r"\ensuremath{\times}")
        m_txt = m_txt.replace("__ENS_TIMES__", r"\ensuremath{\times}")
        mp.write_text(m_txt, encoding="utf-8", newline="\n")
        print(f"[FIXED MACRO] {mp}")

# 3. Also ensure Task 5 stages the updated Task 3 script & patch helper cleanly
rc = subprocess.call([sys.executable, str(T5_PY)])
sys.exit(rc)
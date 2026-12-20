import subprocess
from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
p3 = v2 / "07_experiments_v2/raw_logs_5engines_oss"

print("=== [1] LOCAL PHASE 3 LIVE PROGRESS ===")
for fp in sorted(p3.glob("telemetry_rev_local_*.csv")):
    n = len(fp.read_text("utf-8", errors="replace").splitlines()) - 1
    print(f"  {fp.name:<54} | rows={n:>4}")
llog = p3 / "rev_phase3_local_all.log"
if llog.exists():
    for ln in llog.read_text("utf-8", errors="replace").splitlines()[-8:]:
        print(" ", ln[:130])

print("\n=== [2] main.tex L0075..L0145 (Section 2/3 Taxonomy & FinOps Equations) ===")
m_tex = v2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission/main.tex"
mlines = m_tex.read_text("utf-8", errors="replace").splitlines()
for i in range(74, min(145, len(mlines))):
    print(f"L{i+1:04d}: {mlines[i]}")

print("\n=== [3] tab2_hardware_and_taxonomy.tex ===")
t2 = v2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission/tables/tab2_hardware_and_taxonomy.tex"
if t2.exists():
    for i, ln in enumerate(t2.read_text("utf-8", errors="replace").splitlines(), 1):
        print(f"L{i:03d}: {ln}")
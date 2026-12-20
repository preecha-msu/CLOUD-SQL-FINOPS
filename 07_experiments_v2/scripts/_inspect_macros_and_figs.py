from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
p3 = v2 / "07_experiments_v2/raw_logs_5engines_oss"
sub_dir = v2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

print("=== [1] LOCAL PHASE 3 LIVE PROGRESS ===")
for fp in sorted(p3.glob("telemetry_rev_local_*.csv")):
    print(f"  {fp.name:<54} | rows={len(fp.read_text('utf-8', errors='replace').splitlines())-1:>4}")
llog = p3 / "rev_phase3_local_all.log"
if llog.exists():
    for ln in llog.read_text("utf-8", errors="replace").splitlines()[-6:]:
        print(" ", ln[:130])

print("\n=== [2] main.tex L0001..L0075 (PREAMBLE, TITLE, ABSTRACT, INTRO) ===")
mlines = (sub_dir / "main.tex").read_text("utf-8", errors="replace").splitlines()
for i in range(0, min(75, len(mlines))):
    print(f"L{i+1:04d}: {mlines[i]}")

print("\n=== [3] macros_finops_v2.tex ===")
mac_files = list(sub_dir.rglob("*macro*.tex"))
for mf in mac_files:
    print(f"--- {mf.relative_to(sub_dir)} ---")
    for j, ln in enumerate(mf.read_text("utf-8", errors="replace").splitlines(), 1):
        print(f"L{j:03d}: {ln}")

print("\n=== [4] HEAD OF rev_step11 & rev_step13 (FIRST 90 LINES EACH) ===")
for nm in ("rev_step11_patch_manuscript_and_compile.py", "rev_step13_rebuild_vector_figs_and_package.py"):
    sp = v2 / "07_experiments_v2/scripts" / nm
    if sp.exists():
        print(f"\n--- {nm} ---")
        for j, ln in enumerate(sp.read_text("utf-8", errors="replace").splitlines()[:90], 1):
            print(f"L{j:03d}: {ln}")
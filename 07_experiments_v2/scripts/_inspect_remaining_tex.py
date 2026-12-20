from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
p3 = v2 / "07_experiments_v2/raw_logs_5engines_oss"
sub_dir = v2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

print("=== [1] LOCAL PHASE 3 CURRENT ROWS ===")
for fp in sorted(p3.glob("telemetry_rev_local_*.csv")):
    print(f"  {fp.name:<54} | rows={len(fp.read_text('utf-8', errors='replace').splitlines())-1:>4}")

print("\n=== [2] main.tex L0146..END ===")
mlines = (sub_dir / "main.tex").read_text("utf-8", errors="replace").splitlines()
for i in range(145, len(mlines)):
    print(f"L{i+1:04d}: {mlines[i]}")

print("\n=== [3] EXISTING TABLE FILES IN tables/ ===")
for tf in sorted((sub_dir / "tables").glob("*.tex")):
    tlines = tf.read_text("utf-8", errors="replace").splitlines()
    print(f"\n--- {tf.name} ({len(tlines)} lines) ---")
    for j, ln in enumerate(tlines, 1):
        print(f"L{j:03d}: {ln}")

print("\n=== [4] EXISTING SYNTHESIS SCRIPTS IN 07_experiments_v2/scripts/ ===")
for sp in sorted((v2 / "07_experiments_v2/scripts").glob("rev_step1*.py")):
    print(f"  {sp.name:<52} | {sp.stat().st_size:>8,} B")
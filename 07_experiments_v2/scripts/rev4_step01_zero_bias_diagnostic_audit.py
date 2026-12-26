import hashlib, json, re
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

main_txt = (SUB / "main.tex").read_text(encoding="utf-8", errors="replace")
main_lines = main_txt.splitlines()

print("======================================================================")
print(" [AUDIT 1] ABSTRACT, INTRO & CONCLUSION vs. SEC 7.2 (ISSUES 1 & 3)")
print("======================================================================")
for i, ln in enumerate(main_lines, 1):
    if i <= 85 or i >= 240:
        if any(k in ln for k in ("abstract", "0.63", "0.97", "7.6", "Audit", "11,", "Conclusion", "calibrate", "rank")):
            print(f"  L{i:03d}: {ln.strip()}")

print("\n======================================================================")
print(" [AUDIT 2] DUPLICATE PARAGRAPHS, LEFTOVERS & SPACING BUGS (ISSUES 0, 4, 8)")
print("======================================================================")
for i, ln in enumerate(main_lines, 1):
    if any(k in ln for k in ("Furthermore, a controlled 48-run", "four GCE", "Engine-Tuned", "engine-tuned")):
        print(f"  [HIT L{i:03d}]: {ln.strip()[:140]}")

space_bugs = []
for tf in sorted([SUB / "main.tex"] + list((SUB / "tables").glob("*.tex"))):
    for i, ln in enumerate(tf.read_text(encoding="utf-8").splitlines(), 1):
        clean_ln = re.sub(r"(?<!\\)%.*$", "", ln)
        for m in re.finditer(r"(\w|\}|\$)\s+([.,;:\)])", clean_ln):
            snippet = clean_ln[max(0, m.start()-20):min(len(clean_ln), m.end()+15)]
            space_bugs.append((tf.name, i, m.group(0), snippet))
print(f"  [PUNCTUATION SPACING BUGS FOUND]: {len(space_bugs)}")
for fn, ln_no, tok, snip in space_bugs[:20]:
    print(f"    -> {fn}:{ln_no} | '{tok}' in: ...{snip}...")

print("\n======================================================================")
print(" [AUDIT 3] TABLES 2, 4, 5A, 6A, 9 INSPECTION (ISSUES 0, 2, 5, 6, 8, 9)")
print("======================================================================")
for tname in ["tab2_hardware_taxonomy_parity.tex", "tab4_multiscale_all_tiers_onprem_cloud100m.tex",
              "tab5_kernel_diagnostics_and_memory_parity.tex", "tab6_disjoint_finops_100m.tex",
              "tab9_decision_matrix.tex"]:
    tp = SUB / "tables" / tname
    if tp.exists():
        print(f"--- {tname} ---")
        for i, ln in enumerate(tp.read_text(encoding="utf-8").splitlines(), 1):
            print(f"  {i:02d}: {ln}")

print("\n======================================================================")
print(" [AUDIT 4] RAW CSV CORPUS LEDGER RECONCILIATION (ISSUE 2)")
print("======================================================================")
all_csvs = sorted(EXP.rglob("telemetry_*.csv"))
total_rows_all = 0
with_sha = 0
by_folder = {}
for cp in all_csvs:
    rel = str(cp.relative_to(EXP)).replace("\\", "/")
    folder = rel.split("/")[1] if "/" in rel else rel
    n_r = len(pd.read_csv(cp))
    has_s = Path(str(cp) + ".sha256").exists()
    total_rows_all += n_r
    with_sha += int(has_s)
    by_folder.setdefault(folder, [0, 0, 0])
    by_folder[folder][0] += 1
    by_folder[folder][1] += n_r
    by_folder[folder][2] += int(has_s)
print(f"  Total telemetry_*.csv found under 07_experiments_v2: {len(all_csvs)} files | {with_sha} with .sha256 | sum_rows={total_rows_all:,}")
for fld, (cnt, rsum, scnt) in sorted(by_folder.items()):
    print(f"    Folder {fld:<38} : files={cnt:>2} (sha256={scnt:>2}) | rows={rsum:>6,}")

print("\n======================================================================")
print(" [AUDIT 5] RV PREDICTOR & 100M EXTRAPOLATION DATA AVAILABILITY (ISSUE 7)")
print("======================================================================")
s_rv = EXP / "scripts/rev2_step06_clean_dups_m4_summary_and_bootstrap_predictor.py"
if s_rv.exists():
    rv_txt = s_rv.read_text(encoding="utf-8", errors="replace")
    print(f"  Found {s_rv.name} ({len(rv_txt.splitlines())} lines). Printing lines 1..130:")
    for i, ln in enumerate(rv_txt.splitlines()[:130], 1):
        print(f"  {i:03d}: {ln}")

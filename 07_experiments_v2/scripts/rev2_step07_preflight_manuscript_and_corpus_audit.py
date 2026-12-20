import re
from pathlib import Path
import pandas as pd

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
EXP = V2 / "07_experiments_v2"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

# 1) Full active CSV corpus count (matching rev_step17 logic + new rev2 files)
print("=== [1/4] Complete Active CSV Corpus & SHA-256 Inventory ===")
csv_dirs = [EXP / "raw_logs", EXP / "raw_logs_5engines_oss"]
all_csvs = []
for d in csv_dirs:
    if d.exists():
        for p in sorted(d.rglob("*.csv")):
            if "_archived" in str(p) or "archive" in str(p).lower():
                continue
            all_csvs.append(p)

base_rows, rev1_rows, rev2_rows = 0, 0, 0
missing_sha = []
for p in all_csvs:
    n = len(pd.read_csv(p))
    if not Path(str(p) + ".sha256").exists():
        missing_sha.append(p.relative_to(EXP))
    if "rev2" in p.name:
        rev2_rows += n
    elif "_rev_" in p.name or "gcp_rev_" in str(p):
        rev1_rows += n
    else:
        base_rows += n

print(f"  Total Active CSVs = {len(all_csvs)} | Missing .sha256 = {len(missing_sha)}")
print(f"  Baseline Runs = {base_rows:,} | Rev-1 Runs = {rev1_rows:,} | Rev-2 Runs = {rev2_rows:,} | GRAND TOTAL = {base_rows + rev1_rows + rev2_rows:,}")
if missing_sha:
    for m in missing_sha[:10]:
        print("   [NO SHA256]", m)

# 2) Check the single TPC-H SF=10 checksum difference
print("\n=== [2/4] Inspecting TPC-H SF=10 Cross-Engine Checksum Precision ===")
p_tpch = EXP / "raw_logs/gcp_rev2_controlled_campaigns/telemetry_rev2_cloud_tpch_sf10_6configs_N2D_ZC_TPCH10.csv"
dt = pd.read_csv(p_tpch)
for qid, g in dt.groupby("query_id"):
    u = g.groupby("engine_config")["checksum"].first().to_dict()
    vals = list(u.values())
    rel_span = (max(vals) - min(vals)) / max(abs(max(vals)), 1e-9)
    if g["checksum"].nunique() > 1:
        print(f"  Query {qid}: rel_span={rel_span:.3e} | per_config={u}")
    else:
        print(f"  Query {qid}: EXACT IDENTICAL ({vals[0]}) across all 6 configs")

# 3) Inspect current ieee_tcc_submission structure (sections, tables, figures, page count)
print("\n=== [3/4] Current LaTeX Manuscript Structure in ieee_tcc_submission ===")
main_tex = SUB / "main.tex"
if main_tex.exists():
    txt = main_tex.read_text("utf-8", errors="ignore")
    lines = txt.splitlines()
    print(f"  main.tex lines = {len(lines)} | bytes = {main_tex.stat().st_size:,}")
    for i, ln in enumerate(lines, 1):
        if any(k in ln for k in ("\\title", "\\section", "\\subsection", "\\input{", "\\includegraphics", "\\bibliography")):
            print(f"    L{i:04d}: {ln.strip()[:115]}")
else:
    print("  [WARN] main.tex not found at", main_tex)

print("\n  Tables in tables/:")
if (SUB / "tables").exists():
    for t in sorted((SUB / "tables").glob("*.tex")):
        print(f"    {t.name:<52} ({len(t.read_text('utf-8', errors='ignore').splitlines()):>3} lines)")

print("\n  Figures in figures/:")
if (SUB / "figures").exists():
    for f in sorted((SUB / "figures").glob("*.pdf")):
        print(f"    {f.name:<52} ({f.stat().st_size:>9,} B)")

# 4) Check latest rev_step17 / synthesis script to see how macros, figures & PDF compile are wired
print("\n=== [4/4] Checking Existing Synthesis Scripts & Last Build Log ===")
for s in sorted((EXP / "scripts").glob("*rev*step*.py")):
    print(f"  {s.name:<56} ({s.stat().st_size:>8,} B)")
main_log = SUB / "main.log"
if main_log.exists():
    ltxt = main_log.read_text("utf-8", errors="ignore")
    m_pg = re.findall(r"Output written on main\.pdf \((\d+) pages?, (\d+) bytes\)", ltxt)
    errs = [ln for ln in ltxt.splitlines() if ln.startswith("! ")]
    print(f"  Last main.log: output_match={m_pg} | errors={errs[:5]}")
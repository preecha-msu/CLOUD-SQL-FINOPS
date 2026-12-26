import hashlib, json, re
from pathlib import Path
import numpy as np
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
CLOS = EXP / "raw_logs/gcp_rev5_empirical_closure"
SYN_DIR = EXP / "synthesis_rev5"

# 1. Count updated CSV ledger (existing 76 CSVs + new Rev-5 CSVs)
new_csvs = sorted(CLOS.glob("*.csv"))
new_total_rows = 0
print("=== [1] NEW REV-5 CSV TELEMETRY FILES & ROW COUNTS ===")
for fp in new_csvs:
    df_t = pd.read_csv(fp)
    new_total_rows += len(df_t)
    print(f"  {fp.name:<68} | rows={len(df_t):>4}")
print(f"  New Rev-5 CSV count = {len(new_csvs)} files | New rows = {new_total_rows:,}")
print(f"  Updated Grand Total (76 + {len(new_csvs)} CSVs) = {76 + len(new_csvs)} CSVs | {11273 + new_total_rows:,} executed rows")

# 2. Evaluate 20M Cloud-Anchor Out-of-Scale Transfer to 50M Cloud (N2D 150G pd-ssd)
print("\n=== [2] 20M CLOUD-ANCHOR CALIBRATION -> 50M OUT-OF-SCALE PREDICTION ACCURACY ===")
rv_all = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_rev2_local_warm_resource_vectors.csv")
rv_20 = pd.read_csv(CLOS / "telemetry_rev5_local_20m_warm_resource_vectors.csv")
cld_20 = pd.read_csv(CLOS / "telemetry_rev5_cloud_anchor_20m_warm_N2D_R5_360G.csv")

# Locate 50M cloud warm dataset
cld_50_candidates = list((EXP / "raw_logs").rglob("*warm*.csv")) + list((EXP / "raw_logs_5engines_oss").rglob("*cloud*.csv"))
cld50_frames = []
for cp in sorted(set(cld_50_candidates)):
    if "rev5" in str(cp):
        continue
    try:
        dfc = pd.read_csv(cp)
    except Exception:
        continue
    cols = set(dfc.columns)
    if "tier_rows" in cols and 50_000_000 in set(dfc["tier_rows"].dropna().astype(int).unique()):
        print(f"  Found 50M telemetry source: {cp.relative_to(EXP)} ({len(dfc)} rows) | envs={dfc['env'].unique().tolist() if 'env' in cols else 'N/A'}")
        cld50_frames.append((cp.name, dfc))

# Check existing synthesis_rev5 files from Step 2A / Eq7 ablation to match exact Eq. (7) predictor formula
print("\n=== [3] EXISTING synthesis_rev5 FILES & SCRIPTS ===")
for fp in sorted(SYN_DIR.glob("*")):
    print(f"  {fp.name:<52} | {fp.stat().st_size:>8,} B")
for sp in sorted((EXP / "scripts").glob("rev5_*.py")):
    print(f"  script: {sp.name}")

# 4. Inspect main.tex structure, headings, tables, and lines 155-205
tex_candidates = list(V2.rglob("main.tex"))
print("\n=== [4] LOCATED main.tex FILES ===")
for tp in tex_candidates:
    print(f"  {tp.relative_to(V2)} ({tp.stat().st_size:,} B)")

# Pick primary IEEE TCC journal main.tex
main_tex = None
for tp in tex_candidates:
    if "IEEE_TCC" in str(tp) or "manuscript" in str(tp).lower() or "paper" in str(tp).lower() or "08_" in str(tp) or "09_" in str(tp):
        main_tex = tp
        break
if main_tex is None and tex_candidates:
    main_tex = sorted(tex_candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0]

if main_tex:
    print(f"\n=== [5] INSPECTING PRIMARY MANUSCRIPT: {main_tex.relative_to(V2)} ===")
    lines = main_tex.read_text("utf-8", errors="replace").splitlines()
    print(f"  Total lines = {len(lines)}")
    print("\n  -- Lines 155..200 (Abstract / Intro Underfull hbox check) --")
    for idx in range(154, min(200, len(lines))):
        print(f"  L{idx+1:04d}: {lines[idx][:130]}")
    print("\n  -- All Section/Subsection Headings & Table Captions/Labels --")
    for idx, ln in enumerate(lines, 1):
        if any(k in ln for k in ("\\section", "\\subsection", "\\subsubsection", "\\caption{", "\\label{tab:", "\\label{fig:", "11,273", "76 CSV")):
            print(f"  L{idx:04d}: {ln[:135]}")
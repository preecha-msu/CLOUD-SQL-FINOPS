import hashlib, json, re
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
SUB_TEX = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/latex_source"
OUT_DIR = EXP / "synthesis_rev6_tcc85"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# 1. Locate existing master synthesis / verifier script to use the EXACT canonical CSV inclusion rule
print("=== [1] LOCATING EXISTING VERIFIER & FIGURE GENERATION SCRIPTS ===")
py_scripts = sorted(V2.rglob("*.py"))
for sp in py_scripts:
    if any(k in sp.name.lower() for k in ("phasee", "master_synthesis", "fig1", "fig7", "workflow", "spearman", "reproduce_all")):
        print(f"  {str(sp.relative_to(V2)):<78} | {sp.stat().st_size:>8,} B")

# 2. Scan all telemetry CSVs in 07_experiments_v2 (excluding synthetic input data tpch_sf10_verified_data & synthesis outputs)
print("\n=== [2] FULL CSV PROVENANCE & DEDUPLICATION AUDIT ===")
all_csvs = []
for cp in sorted(EXP.rglob("*.csv")):
    rel = cp.relative_to(EXP).as_posix()
    if "tpch_sf10_verified_data" in rel or "synthesis_rev6_tcc85" in rel:
        continue
    dg = hashlib.sha256(cp.read_bytes()).hexdigest()
    try:
        df = pd.read_csv(cp)
        nrows = len(df)
        cols = list(df.columns)
        envs = sorted(df["env"].dropna().astype(str).unique().tolist())[:10] if "env" in df.columns else (
               sorted(df["vm_id"].dropna().astype(str).unique().tolist())[:10] if "vm_id" in df.columns else [])
    except Exception as e:
        nrows = -1
        cols = [f"ERR:{e}"]
        envs = []
    all_csvs.append({
        "rel_path": rel,
        "file": cp.name,
        "bytes": cp.stat().st_size,
        "rows": nrows,
        "sha256": dg,
        "envs": envs,
        "cols": cols[:8],
    })

df_inv = pd.DataFrame(all_csvs)
print(f"  Total candidate CSVs found in 07_experiments_v2 : {len(df_inv)}")
print(f"  Unique SHA-256 digests across candidate CSVs    : {df_inv['sha256'].nunique()}")
print(f"  Sum of rows across all candidate CSVs           : {df_inv['rows'].sum():,}")
print(f"  Sum of rows across unique-SHA256 CSVs           : {df_inv.drop_duplicates('sha256')['rows'].sum():,}")

# Breakdown by top-level subfolder inside 07_experiments_v2
df_inv["folder"] = df_inv["rel_path"].apply(lambda s: "/".join(s.split("/")[:-1]) or ".")
grp = df_inv.groupby("folder", as_index=False).agg(n_files=("file", "count"), unique_sha=("sha256", "nunique"), sum_rows=("rows", "sum"))
print("\n  -- Breakdown by Directory --")
print(grp.to_string(index=False))

# Check if any duplicate SHA-256 exists
dups = df_inv[df_inv.duplicated("sha256", keep=False)].sort_values("sha256")
if len(dups) > 0:
    print(f"\n  -- Duplicate SHA-256 CSVs detected ({len(dups)} files) --")
    for _, r in dups.iterrows():
        print(f"    {r['sha256'][:12]}... | rows={r['rows']:>5} | {r['rel_path']}")

# 3. Inspect text embedded inside fig1_unified_5engine_dualcloud_workflow.pdf and find scripts referencing fig1_unified
print("\n=== [3] INSPECTING FIGURE 1 SCRIPTS & STRINGS ===")
for sp in py_scripts:
    try:
        txt = sp.read_text("utf-8", errors="ignore")
    except Exception:
        continue
    if "fig1_unified_5engine_dualcloud_workflow" in txt or "11,273" in txt or "Four Google Compute Engine" in txt:
        print(f"  [MATCH] {sp.relative_to(V2)}")

# 4. Inspect Multi-VM datasets available for Leave-One-VM-Out (LOVO) & Mixed-Effects Modeling
print("\n=== [4] MULTI-VM DATASETS AVAILABLE FOR LOVO & MIXED-EFFECTS ===")
for item in all_csvs:
    if any(k in item["rel_path"].lower() for k in ("multivm", "clickbench", "7vm", "warm_daemon", "3tier", "storage", "conc")):
        print(f"  {item['rel_path']:<75} | rows={item['rows']:>5} | envs={item['envs']}")

# Save raw audit snapshot
audit_json = OUT_DIR / "step01_raw_corpus_inventory.json"
audit_json.write_text(json.dumps(all_csvs, indent=2), encoding="utf-8")
print(f"\n[SAVED] {audit_json.relative_to(V2)}")
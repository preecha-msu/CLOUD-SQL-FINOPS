import hashlib, json, re
from pathlib import Path
import numpy as np
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

# ----------------------------------------------------------------------
# [A1] Exact Run-Count Reconciliation (Find the 8-run discrepancy: 11,164 vs 11,172)
# ----------------------------------------------------------------------
print("=== [A1] EXACT 68-CSV RUN-COUNT RECONCILIATION (FINDING THE 8-RUN GAP) ===")
seen = {}
csv_rows = []
exclude = {"telemetry_onprem_tpch_sf10_90runs.csv", "telemetry_onprem_smoke100k_5engines_72runs.csv"}
for d in (EXP / "raw_logs_5engines_oss", EXP / "raw_logs"):
    if d.exists():
        for p in sorted(d.rglob("telemetry_*.csv")):
            if "_archived" in str(p) or "archive" in str(p).lower() or p.name in exclude:
                continue
            dg = sha256_file(p)
            if dg not in seen:
                seen[dg] = p
                df = pd.read_csv(p)
                csv_rows.append((str(p.relative_to(EXP)).replace("\\", "/"), len(df), list(df.columns)))

print(f"  Deduplicated telemetry_*.csv count = {len(csv_rows)} | Sum of rows = {sum(x[1] for x in csv_rows):,}")
# Group by campaign bucket to expose the exact breakdown vs Table 2's sum (11,164)
buckets = {}
for rel, n, _ in csv_rows:
    if "rev2" in rel:
        b = "8_Rev2_New"
    elif "clickbench10m_n10" in rel:
        b = "3_Rev1_7VM_ClickBench10M"
    elif "warm_daemon" in rel:
        b = "2_Rev1_WarmDaemon_LocalAndCloud"
    elif "uniform65_vs" in rel:
        b = "4_Rev1_EngineTuned_10M"
    elif "rev_" in rel and "concurrency_10m" in rel:
        b = "5_Rev1_Concurrency_10M"
    elif "rev_" in rel and "warm_tpch_sf1" in rel:
        b = "6_Rev1_Warm_TPCH_SF1"
    elif "gcs_parquet" in rel:
        b = "7_Rev1_GCS_Parquet_10M"
    elif "fullddl_m4_10m_100m" in rel:
        b = "7b_Rev1_FullDDL_M4_10M_100M (THE MISSING 8 RUNS?)"
    else:
        b = "1_Baseline_PhaseABC"
    buckets[b] = buckets.get(b, 0) + n

for k in sorted(buckets):
    print(f"    {k:<52}: {buckets[k]:>6,} runs")
print(f"    {'TOTAL ACROSS ALL BUCKETS':<52}: {sum(buckets.values()):>6,} runs")

# ----------------------------------------------------------------------
# [A2] Provisioned Disk Size & Lifecycle Ledger Audit Across All Cloud Campaigns
# ----------------------------------------------------------------------
print("\n=== [A2] PROVISIONED DISK SIZE & TARIFF AUDIT ACROSS ALL JSON LEDGERS & CSVs ===")
for jf in sorted(EXP.rglob("*.json")):
    if "_archived" in str(jf) or "local_warm_lake" in str(jf):
        continue
    try:
        data = json.loads(jf.read_text("utf-8", errors="ignore"))
    except Exception:
        continue
    txt_preview = json.dumps(data)
    if any(k in txt_preview.lower() for k in ("disk", "ssd", "pd-", "boot", "tariff", "spend", "machine_type")):
        print(f"  [JSON] {jf.relative_to(EXP)} ({jf.stat().st_size:,} B)")
        if isinstance(data, dict):
            for k, v in list(data.items())[:12]:
                if not isinstance(v, (list, dict)):
                    print(f"     {k}: {v}")
                elif isinstance(v, list) and v and isinstance(v[0], dict):
                    print(f"     {k}: list[{len(v)}] sample keys={list(v[0].keys())[:10]}")
                    for item in v[:8]:
                        summary_kv = {ik: item[ik] for ik in item if any(w in ik.lower() for w in ("vm", "tag", "zone", "type", "disk", "gb", "gib", "tier", "cost", "usd", "sec"))}
                        if summary_kv:
                            print(f"       -> {summary_kv}")

# Also check ssd_gb / disk columns inside telemetry CSVs
for rel, n, cols in csv_rows:
    dcols = [c for c in cols if any(w in c.lower() for w in ("ssd", "disk", "pd_", "stor"))]
    if dcols:
        df_tmp = pd.read_csv(EXP / rel)
        uvals = {c: df_tmp[c].dropna().unique().tolist()[:6] for c in dcols}
        print(f"  [CSV DISK COLS] {rel}: {uvals}")

# ----------------------------------------------------------------------
# [A3] Identifiability Audit of Spill Feature phi_buf in Eq.(3) & 100M Extrapolation Data Check
# ----------------------------------------------------------------------
print("\n=== [A3] FEATURE IDENTIFIABILITY (phi_buf AT <=10M vs 50M) & 100M DATA AVAILABILITY ===")
p_rv = EXP / "raw_logs_5engines_oss/telemetry_rev2_local_warm_resource_vectors.csv"
drv = pd.read_csv(p_rv)
drv_w = drv[drv["cache_mode"] == "WARM_INPROC"].copy()
med_rv = drv_w.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(
    loc_warm_s=("elapsed_s", "median"),
    eff_w_mib=("eff_w_mib", "median"),
    eff_r_mib=("eff_r_mib", "median"),
    mem_mib=("mem_mib", "max"),
)
med_rv["phi_buf"] = np.clip((med_rv["mem_mib"] - 9500.0) / (16384.0 - 9500.0), 0.0, 1.0)
med_rv["spill_w_active"] = (med_rv["phi_buf"] > 0) & (med_rv["eff_w_mib"] > 0)
med_rv["spill_r_active"] = (med_rv["phi_buf"] > 0) & (med_rv["eff_r_mib"] > 0)
for tr, g in med_rv.groupby("tier_rows"):
    print(
        f"  Tier {tr:>10,} (cells={len(g):>2}): max_mem={g['mem_mib'].max():7.1f} MiB | "
        f"phi_buf>0 cells={(g['phi_buf']>0).sum():>2} | spill_w>0 cells={g['spill_w_active'].sum():>2} | spill_r>0 cells={g['spill_r_active'].sum():>2}"
    )

# Check existing 100M datasets (Local & Cloud) for <=10M -> 100M upward extrapolation
print("\n  Existing 100M-row CSV rows across Local & Cloud:")
for rel, n, cols in csv_rows:
    if any(k in rel.lower() for k in ("100m", "ultrascale", "multiscale")):
        df_m = pd.read_csv(EXP / rel)
        print(f"    {rel:<75} | rows={n:>4} | cols={cols[:8]}")

# ----------------------------------------------------------------------
# [A4] Manuscript Self-Contradiction & Residual Defect Scanner (main.tex & tables/*.tex)
# ----------------------------------------------------------------------
print("\n=== [A4] MANUSCRIPT TEXT/TABLE DISCREPANCY & DUPLICATE PARAGRAPH SCAN ===")
mt = (SUB / "main.tex").read_text("utf-8")
checks = [
    ("Duplicate 'Furthermore, a controlled 48-run'", mt.count("Furthermore, a controlled $48$-run")),
    ("Abstract 'Cloud Audit Logs' claim", mt.count("Cloud Audit Logs") + mt.count("Cloud Audit Log")),
    ("Outdated 'four GCE configurations' / 'four Google Compute Engine'", mt.count("four GCE configurations") + mt.count("four Google Compute Engine")),
    ("§7.1 outdated '$0.120' / '0.45 GiB' / '$1.44'", sum(mt.count(x) for x in ("0.120", "0.45\\text{ GiB}", "1.44", "3.80", "20.12"))),
    ("Conclusion 'CTAS dominates +70%' overclaim", mt.count("dominates $+70\\%$")),
    ("Fig 6c caption 'cursor pool vs. container-spawn'", mt.count("cursor pool vs.\\ container-spawn")),
]
for label, cnt in checks:
    print(f"  [SCAN] {label:<62}: count = {cnt}")

for tf in sorted((SUB / "tables").glob("*.tex")):
    tt = tf.read_text("utf-8")
    for kw in ("Zero Missing Cloud Engines", "500 GB", "500 GiB", "150 GiB", "120 GiB", "60 GiB", "CB_LOAD_10M"):
        if kw in tt:
            print(f"  [TABLE HIT] {tf.name:<48} contains '{kw}'")
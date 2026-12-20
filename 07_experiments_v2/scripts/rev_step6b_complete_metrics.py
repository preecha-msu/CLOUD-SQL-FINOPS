#!/usr/bin/env python3
"""
Completes summary statistics for synced Phase 4 CSVs (handling 'env' vs 'vm_tag')
and computes cross-instance rank agreement (Spearman rho & Kendall tau_b) on ClickBench-10M.
"""
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
P4 = V2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"
OUT = V2 / "07_experiments_v2/rev_synthesis_reports"
OUT.mkdir(parents=True, exist_ok=True)

# 1. Warm Daemon CSVs
wd_frames = []
for fp in sorted(P4.glob("telemetry_rev_cloud_warm_daemon_*.csv")):
    df = pd.read_csv(fp)
    if "vm_tag" not in df.columns and "env" in df.columns:
        df["vm_tag"] = df["env"]
    df["source_file"] = fp.name
    wd_frames.append(df)

if wd_frames:
    df_wd = pd.concat(wd_frames, ignore_index=True)
    df_wd["elapsed_s"] = pd.to_numeric(df_wd["elapsed_s"], errors="coerce")
    wd_sum = (
        df_wd.groupby(["vm_tag", "cache_mode", "tier_rows", "engine", "spec"], dropna=False)["elapsed_s"]
        .agg(n="count", median_s="median", mean_s="mean", min_s="min", max_s="max")
        .reset_index()
    )
    wd_sum.to_csv(OUT / "warm_daemon_cloud_summary.csv", index=False)
    print(f"[OK] Warm Daemon summary written ({len(wd_sum)} cells from {len(df_wd)} raw rows).")
    print(wd_sum.groupby(["cache_mode", "engine"])["median_s"].agg(["count", "median"]).round(4))

# 2. Full-DDL M4 (N2D_ZC_1)
m4_fp = P4 / "telemetry_rev_cloud_fullddl_m4_10m_100m_N2D_ZC_1.csv"
if m4_fp.exists():
    df_m4 = pd.read_csv(m4_fp)
    print("\n[OK] Full-DDL M4 (N2D_ZC_1):")
    print(df_m4[["pattern", "scale_rows", "data_phase_s", "index_analyze_s", "total_elapsed_s", "wal_redo_mib", "rows_clean", "checksum"]])

# 3. Cross-machine rank correlation on ClickBench-10M summary
cb_sum_fp = OUT / "clickbench10m_vm_engine_query_summary.csv"
if cb_sum_fp.exists():
    df_s = pd.read_csv(cb_sum_fp)
    piv = df_s.groupby(["machine_type", "engine"])["median_s"].median().unstack("machine_type")
    print("\n[OK] ClickBench-10M engine median (s) across VM families:")
    print(piv.round(4))
    cols = list(piv.columns)
    print("\n[OK] Pairwise engine-rank agreement across VM families:")
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            a, b = cols[i], cols[j]
            sub = piv[[a, b]].dropna()
            rho, p_r = stats.spearmanr(sub[a], sub[b])
            tau, p_t = stats.kendalltau(sub[a], sub[b])
            print(f"  {a} vs {b}: Spearman rho={rho:.4f} (p={p_r:.4f}), Kendall tau_b={tau:.4f} (p={p_t:.4f})")
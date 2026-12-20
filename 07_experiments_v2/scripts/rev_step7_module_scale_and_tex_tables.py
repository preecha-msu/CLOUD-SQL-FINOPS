#!/usr/bin/env python3
"""
Builds per-query ClickBench-10M tables (CB_Q1/Q2/Q3 with 95% bootstrap CI),
per-(tier_rows, engine, spec) Warm Daemon tables, and a Markdown summary report
in 07_experiments_v2/rev_synthesis_reports/.
"""
from pathlib import Path
import numpy as np
import pandas as pd

V2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
P4  = V2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"
OUT = V2 / "07_experiments_v2/rev_synthesis_reports"
OUT.mkdir(parents=True, exist_ok=True)

def ci95_med(vals, n_boot=2000, seed=2026):
    arr = np.asarray(vals, dtype=float)
    arr = arr[~np.isnan(arr)]
    if len(arr) == 0:
        return (np.nan, np.nan)
    rng = np.random.default_rng(seed)
    meds = [np.median(rng.choice(arr, size=len(arr), replace=True)) for _ in range(n_boot)]
    return (float(np.percentile(meds, 2.5)), float(np.percentile(meds, 97.5)))

# 1. ClickBench-10M per (machine_type, engine, query_id) across all synced rows
cb_list = [pd.read_csv(fp) for fp in sorted(P4.glob("telemetry_rev_cloud_clickbench10m_n10_*.csv"))]
md_parts = ["# CLOUD-SQL-FINOPS Empirical Synthesis Report\n"]

if cb_list:
    df_cb = pd.concat(cb_list, ignore_index=True)
    df_cb["elapsed_s"] = pd.to_numeric(df_cb["elapsed_s"], errors="coerce")
    q_rows = []
    for (mtype, eng, qid), grp in df_cb.groupby(["machine_type", "engine", "query_id"], dropna=False):
        s = grp["elapsed_s"].dropna().values
        lo, hi = ci95_med(s)
        q_rows.append({
            "machine_type": mtype, "engine": eng, "query_id": qid,
            "n_runs": len(s), "median_s": round(float(np.median(s)), 5),
            "ci95_lo_s": round(lo, 5), "ci95_hi_s": round(hi, 5),
            "iqr_s": round(float(np.percentile(s, 75) - np.percentile(s, 25)), 5),
        })
    df_q = pd.DataFrame(q_rows)
    df_q.to_csv(OUT / "clickbench10m_by_vm_engine_query.csv", index=False)
    md_parts.append("## ClickBench-10M Query Breakdown (95% Bootstrap CI)\n")
    md_parts.append(df_q.to_markdown(index=False) + "\n")
    print(f"[OK] Wrote clickbench10m_by_vm_engine_query.csv ({len(df_q)} rows).")

# 2. Warm Daemon per (tier_rows, cache_mode, engine, spec)
wd_list = []
for fp in sorted(P4.glob("telemetry_rev_cloud_warm_daemon_*.csv")):
    d = pd.read_csv(fp)
    if "vm_tag" not in d.columns and "env" in d.columns:
        d["vm_tag"] = d["env"]
    wd_list.append(d)

if wd_list:
    df_wd = pd.concat(wd_list, ignore_index=True)
    df_wd["elapsed_s"] = pd.to_numeric(df_wd["elapsed_s"], errors="coerce")
    w_rows = []
    for (tier, cmode, eng, sp), grp in df_wd.groupby(["tier_rows", "cache_mode", "engine", "spec"], dropna=False):
        s = grp["elapsed_s"].dropna().values
        lo, hi = ci95_med(s)
        w_rows.append({
            "tier_rows": int(tier), "cache_mode": cmode, "engine": eng, "spec": sp,
            "n_runs": len(s), "median_s": round(float(np.median(s)), 5),
            "ci95_lo_s": round(lo, 5), "ci95_hi_s": round(hi, 5),
        })
    df_w = pd.DataFrame(w_rows)
    df_w.to_csv(OUT / "warm_daemon_by_tier_mode_engine_spec.csv", index=False)
    md_parts.append("\n## Warm Daemon Breakdown by Tier, Cache Mode, Engine & Spec\n")
    md_parts.append(df_w.to_markdown(index=False) + "\n")
    print(f"[OK] Wrote warm_daemon_by_tier_mode_engine_spec.csv ({len(df_w)} rows).")

(OUT / "CLOUD_SQL_FINOPS_SYNTHESIS_SUMMARY.md").write_text("\n".join(md_parts), encoding="utf-8", newline="\n")
print("[OK] Wrote CLOUD_SQL_FINOPS_SYNTHESIS_SUMMARY.md")
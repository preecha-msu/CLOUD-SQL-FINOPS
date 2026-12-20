#!/usr/bin/env python3
"""Read-only statistical preview of newly completed Phase 3/4 datasets & BigQuery Billing Export check."""
import json, subprocess
from pathlib import Path
import pandas as pd
from scipy.stats import spearmanr, kendalltau

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
p3 = v2 / "07_experiments_v2/raw_logs_5engines_oss"
p4 = v2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"

print("=== [1] WARM DAEMON CORRELATIONS (LOC vs N2 vs N2D — ZERO COLD-SPAWN ARTIFACT) ===")
df_loc = pd.read_csv(p3 / "telemetry_rev_local_warm_daemon_multiscale.csv")
df_n2  = pd.read_csv(p4 / "telemetry_rev_cloud_warm_daemon_N2_ZB_1.csv")
df_n2d = pd.read_csv(p4 / "telemetry_rev_cloud_warm_daemon_N2D_ZB_1.csv")

print("  N2  tier counts:", df_n2.groupby("tier_rows")["elapsed_s"].count().to_dict())
print("  N2D tier counts:", df_n2d.groupby("tier_rows")["elapsed_s"].count().to_dict())

for cmode in ("WARM_INPROC", "COLD_CACHE_WARM_DAEMON"):
    print(f"\n  --- Cache Mode: {cmode} ---")
    m_loc = df_loc[df_loc["cache_mode"] == cmode].groupby(["tier_rows", "engine", "spec"])["elapsed_s"].median().rename("LOC")
    m_n2  = df_n2[df_n2["cache_mode"] == cmode].groupby(["tier_rows", "engine", "spec"])["elapsed_s"].median().rename("N2")
    m_n2d = df_n2d[df_n2d["cache_mode"] == cmode].groupby(["tier_rows", "engine", "spec"])["elapsed_s"].median().rename("N2D")
    j_all = pd.concat([m_loc, m_n2, m_n2d], axis=1)
    for tier in (500_000, 1_000_000, 10_000_000, 50_000_000):
        sub = j_all.loc[tier].dropna() if tier in j_all.index.get_level_values(0) else pd.DataFrame()
        sub_cloud = pd.concat([m_n2, m_n2d], axis=1).loc[tier].dropna()
        if len(sub) >= 10:
            r_ln2  = spearmanr(sub["LOC"], sub["N2"]).statistic
            r_ln2d = spearmanr(sub["LOC"], sub["N2D"]).statistic
            r_c    = spearmanr(sub_cloud["N2"], sub_cloud["N2D"]).statistic
            t_ln2d = kendalltau(sub["LOC"], sub["N2D"]).statistic
            mape_t = ((sub["LOC"] - sub["N2D"]).abs() / sub["N2D"]).mean() * 100.0
            print(f"    Tier {tier:>10,} (n={len(sub):>2}): rho(LOC,N2)={r_ln2:.4f} | rho(LOC,N2D)={r_ln2d:.4f} | tau_b(LOC,N2D)={t_ln2d:.4f} | rho(N2,N2D)={r_c:.4f} | RawTimeMAPE={mape_t:.1f}%")
        elif len(sub_cloud) >= 10:
            r_c = spearmanr(sub_cloud["N2"], sub_cloud["N2D"]).statistic
            print(f"    Tier {tier:>10,} (cloud complete n={len(sub_cloud):>2}, LOC running): rho(N2,N2D)={r_c:.4f}")

print("\n=== [2] UNIFORM_65PCT vs ENGINE_TUNED AT 10M ROWS (WARM_INPROC MEDIANS, s) ===")
for tag, fp in [("LOC", p3 / "telemetry_rev_local_uniform65_vs_enginetuned_10m.csv"),
                ("N2D", p4 / "telemetry_rev_cloud_uniform65_vs_tuned_N2D_ZB_1.csv")]:
    dt = pd.read_csv(fp)
    dt = dt[dt["cache_mode"] == "WARM_INPROC"]
    piv = dt.pivot_table(index="engine", columns=["spec", "profile"], values="elapsed_s", aggfunc="median")
    print(f"\n  [{tag} 10M Uniform-65% vs Engine-Tuned]")
    print(piv.round(3).to_string())

print("\n=== [3] SAME-SCALE 10M 5-ENGINE CONCURRENCY (GCE N2D_ZB_1: MEDIAN QPS & P95 ms AT C=1,8) ===")
dc = pd.read_csv(p4 / "telemetry_rev_cloud_concurrency_10m_N2D_ZB_1.csv")
dc_sub = dc[dc["concurrency_c"].isin([1, 8])].groupby(["workload_mode", "engine", "concurrency_c"])[["throughput_qps", "client_p95_ms"]].median()
print(dc_sub.round(2).to_string())

print("\n=== [4] WARM TPC-H-DERIVED SF=1 ON GCE N2D_ZB_1 (WARM_INPROC MEDIAN LATENCY, s) ===")
dtp = pd.read_csv(p4 / "telemetry_rev_cloud_warm_tpch_sf1_N2D_ZB_1.csv")
piv_tp = dtp[dtp["cache_mode"] == "WARM_INPROC"].pivot_table(index="query_id", columns="engine", values="elapsed_s", aggfunc="median")
print(piv_tp.round(4).to_string())

print("\n=== [5] 7-VM HARDWARE MANIFESTS & LIFECYCLE LEDGER CHECK ===")
for mf in sorted(p4.glob("vm_hardware_manifest_*.json")):
    info = json.loads(mf.read_text("utf-8"))
    print(f"  {info['vm_tag']:<10} | {info['machine_type']:<15} | {info['zone']:<18} | CPU={info['cpu_model']}")
led_p = p4 / "gcp_rev_phase4_7vm_lifecycle_ledger.json"
if led_p.exists():
    led = json.loads(led_p.read_text("utf-8"))
    tot_usd = sum(x.get("modeled_eq4_cost_usd", 0.0) for x in led)
    print(f"  Lifecycle ledger entries = {len(led)} | Modeled Phase-4 active VM+PD spend = ${tot_usd:.4f}")

sdk = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
bq_py = sdk / "platform/bq/bq.py"
bpy = sdk / "platform/bundledpython/python.exe"
bq_cmd = sdk / "bin/bq.cmd"
if bq_cmd.exists():
    r_bq = subprocess.run([str(bq_cmd), "ls", "--project_id=cascade-sql-v4-msu-2026", "finops_billing_export"],
                          capture_output=True, text=True, errors="replace")
    print("\n=== [6] BIGQUERY finops_billing_export TABLES ===")
    clean_lines = [ln for ln in r_bq.stdout.splitlines() if ln.strip()]
    print(" ", "\n  ".join(clean_lines) if clean_lines else "(0 tables in finops_billing_export)")
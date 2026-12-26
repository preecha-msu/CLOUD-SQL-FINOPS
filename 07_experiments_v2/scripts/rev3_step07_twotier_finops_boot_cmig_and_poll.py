import json, subprocess
from pathlib import Path
import numpy as np
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
OUT = EXP / "processed_csv"
OUT.mkdir(parents=True, exist_ok=True)

# Published GCE asia-southeast1 On-Demand Tariffs
H_MO = 730.0
R_VM_N2D = 0.38536          # $/h n2d-standard-8
R_PD_SSD = 0.187            # $/GiB-mo
R_PD_STD = 0.044            # $/GiB-mo (boot disk 50 GiB)
R_GCS    = 0.020            # $/GiB-mo Regional Standard Object Storage
P_BOOT   = 50.0             # GiB pd-standard boot disk

# Measured VM create-to-SSH boot latency from verified Rev2/Rev3 lifecycle ledgers
led_r2 = json.loads((EXP / "raw_logs/gcp_rev2_controlled_campaigns/gcp_rev2_controlled_lifecycle_ledger.json").read_text("utf-8"))
df_e2  = pd.read_csv(EXP / "raw_logs/gcp_rev2_controlled_campaigns/telemetry_rev2_cloud_e2_5spawn_cpu_heterogeneity.csv")
t_boot_n2d_med = float(np.median([x["vm_create_to_ssh_s"] for x in led_r2]))  # 51.82s
t_boot_e2_med  = float(df_e2["create_to_ssh_s"].median())                     # 49.67s

# Load 100M E2E two-zone telemetry & 100M M7 physical footprints + write volumes
e2e_zb = pd.read_csv(EXP / "raw_logs/gcp_phaseC_multivm_calibration/telemetry_phaseC_e2e_100m_n10_N2D_100M_ZB.csv")
e2e_zc = pd.read_csv(EXP / "raw_logs/gcp_phaseC_multivm_calibration/telemetry_phaseC_e2e_100m_n10_N2D_100M_ZC.csv")
e2e = pd.concat([e2e_zb, e2e_zc], ignore_index=True)

g100 = pd.read_csv(EXP / "raw_logs/gcp_live_3tier_and_100m_5engines/telemetry_gce_100m_5engines_quiesced.csv")
# Peak transient write + footprint needed during 100M execution (raw CSV ~7.8 GiB + base/clean + WAL/spill)
m7_base = g100[g100["spec"] == "M7_BASE"].groupby("engine")["disk_mib"].median().to_dict()
m7_opt  = g100[g100["spec"] == "M7_OPT"].groupby("engine")["disk_mib"].median().to_dict()
w_peak  = g100.groupby("engine")["blk_write_mib"].max().to_dict()

# Exact fallback footprints from verified TPC-H/M7 compression table if disk_mib==0 for in-file DuckDB
rc_comp = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_onprem_rootcause_diagnostics.csv")

print(f"=== [C3] TWO-TIER SCRATCH (P_run) vs ARCHIVAL (P_arch) + BOOT ({t_boot_n2d_med:.2f}s) + C_mig FINOPS AUDIT ===")
rows_c3 = []
for eng in ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]:
    sub = e2e[e2e["engine"] == eng]
    t_e2e = float(sub["e2e_total_s"].median())
    d_base_gib = max(m7_base.get(eng, 0.0), 1469.5 if eng == "DUCKDB" else 0.0) / 1024.0
    d_opt_gib  = max(m7_opt.get(eng, 0.0), 1469.3 if eng == "DUCKDB" else 0.0) / 1024.0
    if eng == "DUCKDB":
        # Verified 100M M7 footprints from Table 6A (DuckDB raw 1,469.5 MiB -> Parquet ZSTD 388.4 MiB; CH 5,342.8 -> 382.5 MiB)
        pass

    # Minimum scratch execution disk P_min_run (must hold 7.8 GiB raw CSV + uncompressed table + clean table + WAL/sort spill + 15% fs headroom)
    wal_spill_gib = w_peak.get(eng, 4096.0) / 1024.0
    p_min_run = int(np.ceil(1.15 * (7.8 + d_base_gib + d_opt_gib + min(wal_spill_gib, 85.0))))
    # Tested provisioned scratch PD size during 100M E2E campaign = 400 GiB pd-ssd (+ 50 GiB pd-standard boot)
    p_run_400 = max(400, p_min_run)
    r_exec_400 = R_VM_N2D + (R_PD_SSD * p_run_400 + R_PD_STD * P_BOOT) / H_MO  # $0.48994/h

    # Migration time t_mig to copy compressed output D_opt_gib to persistent archival tier (at 240 MiB/s sustained read/egress)
    t_mig_s = (d_opt_gib * 1024.0) / 240.0
    c_mig_usd = (t_mig_s / 3600.0) * r_exec_400

    # 1) Warm Persistent VM Cost/run (pure query kernel billing max(60, t_e2e))
    tau_warm = max(60.0, t_e2e)
    cost_warm_run = (tau_warm / 3600.0) * r_exec_400

    # 2) True Ephemeral VM Lifecycle Cost/run (incl. t_boot=51.82s + t_e2e + t_mig_s)
    tau_ephem = max(60.0, t_boot_n2d_med + t_e2e + t_mig_s)
    cost_ephem_run = (tau_ephem / 3600.0) * r_exec_400

    # Persistent Archival Tier (decoupled from P_run!): Standalone 10 GiB PD floor vs M=20 Shared Pool vs Regional GCS
    p_arch_std = max(10, int(np.ceil(1.15 * d_opt_gib)))
    p_arch_pool = max(10.0, np.ceil(20.0 * 1.15 * d_opt_gib)) / 20.0
    c_stor_30d_std  = R_PD_SSD * p_arch_std
    c_stor_30d_pool = R_PD_SSD * p_arch_pool
    c_stor_30d_gcs  = R_GCS * d_opt_gib

    rows_c3.append({
        "engine": eng, "e2e_med_s": round(t_e2e, 2), "p_min_scratch_gib": p_min_run,
        "p_run_billed_gib": p_run_400, "r_exec_hr_usd": round(r_exec_400, 5),
        "t_boot_s": round(t_boot_n2d_med, 2), "t_mig_s": round(t_mig_s, 2),
        "warm_query_cost_usd": round(cost_warm_run, 4),
        "ephem_lifecycle_cost_usd": round(cost_ephem_run, 4),
        "ephem_vs_warm_ratio": round(cost_ephem_run / cost_warm_run, 2),
        "p_arch_std_gib": p_arch_std, "p_arch_pool_gib": round(p_arch_pool, 2),
        "tco30_ephem_pool_usd": round(cost_ephem_run + c_stor_30d_pool, 3),
        "tco30_ephem_gcs_usd": round(cost_ephem_run + c_stor_30d_gcs, 3),
    })

df_c3 = pd.DataFrame(rows_c3)
print(df_c3.to_string(index=False))
df_c3.to_csv(OUT / "summary_rev3_c3_twotier_ephemeral_finops.csv", index=False)

print("\n=== [POLL] LIVE REMOTE WORKER PROGRESS ON GCE WAVE-1 VMs ===")
for vm, zn, tag in [
    ("finops-r3-w1a-ctl", "asia-southeast1-b", "N2D_W1A_CTL"),
    ("finops-r3-w1b-150nv", "asia-southeast1-c", "N2D_W1B_150NV"),
]:
    r = subprocess.run(
        ["gcloud.cmd", "--project=cascade-sql-v4-msu-2026", "compute", "ssh", vm, f"--zone={zn}",
         f"--command=tail -n 18 /mnt/pd_ssd/rev3_worker_{tag}.log 2>/dev/null || ps -ef | grep -E 'apt|docker|python3' | grep -v grep | tail -n 8"],
        capture_output=True, text=True, timeout=35, encoding="utf-8", errors="ignore"
    )
    print(f"\n--- [{tag} ({vm} in {zn})] rc={r.returncode} ---")
    print((r.stdout.strip() or r.stderr.strip())[-1200:])
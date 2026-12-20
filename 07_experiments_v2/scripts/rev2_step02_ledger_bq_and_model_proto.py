import json, math, subprocess
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import least_squares

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
EXP = V2 / "07_experiments_v2"

print("=== [B1.a] 7-VM LIFECYCLE LEDGER & PROVISIONING/BOOT OVERHEAD AUDIT ===")
ledger_p = EXP / "raw_logs/gcp_rev_phase4_multivm_warm/gcp_rev_phase4_7vm_lifecycle_ledger.json"
if ledger_p.exists():
    ldg = json.loads(ledger_p.read_text("utf-8"))
    print(json.dumps(ldg, indent=2)[:2400])

# Also extract docker pull / VM boot durations from orchestrator log
orch_log = EXP / "raw_logs/gcp_rev_phase4_orchestrator_resume.log"
if orch_log.exists():
    lines = orch_log.read_text("utf-8", errors="replace").splitlines()
    boot_hits = [ln for ln in lines if any(k in ln.lower() for k in ("create", "boot", "pull", "elapsed", "billing", "delete", "ready"))]
    print(f"\n  Orchestrator lifecycle lines matched: {len(boot_hits)} (showing first 10 & last 10):")
    for ln in boot_hits[:10] + ["  ..."] + boot_hits[-10:]:
        print("   ", ln[:135])

print("\n=== [B1.b] BIGQUERY DATASETS & BILLING EXPORT TABLE CHECK ===")
for cmd in [
    "bq ls --project_id=cascade-sql-v4-msu-2026",
    "bq ls --project_id=cascade-sql-v4-msu-2026 finops_billing_export",
]:
    r = subprocess.run(cmd, capture_output=True, text=True, shell=True, timeout=20)
    out = (r.stdout + " " + r.stderr).strip().replace("\n", " | ")
    print(f"  $ {cmd}\n    -> {out[:300]}")

print("\n=== [C1-PROTO] ZERO-LEAKAGE RESOURCE-VECTOR PREDICTOR & EDGE-CASE AUDIT ===")
# Load local multiscale (with cgroup_cpu_s, blk_read_mb, blk_write_mb) & match against GCE N2D 100M / Warm N2D
p_loc_ms = list(EXP.rglob("telemetry_onprem_multiscale_5engines.csv"))[0]
p_loc_500 = list(EXP.rglob("telemetry_onprem_core500k_5engines_720runs.csv"))[0]
p_gce_100 = list(EXP.rglob("telemetry_gce_100m_5engines_quiesced.csv"))[0]
p_warm_l  = EXP / "raw_logs_5engines_oss/telemetry_rev_local_warm_daemon_multiscale.csv"
p_warm_c  = list(EXP.rglob("telemetry_rev_cloud_warm_daemon_N2D_ZB_1.csv"))[0]

df_ms  = pd.read_csv(p_loc_ms)
df_500 = pd.read_csv(p_loc_500)
df_g100 = pd.read_csv(p_gce_100)
df_wl  = pd.read_csv(p_warm_l)
df_wc  = pd.read_csv(p_warm_c)

print(f"  loc_ms cols : {list(df_ms.columns)}")
print(f"  gce_100 cols: {list(df_g100.columns)}")

# Normalize columns across local 500K + multiscale (1M, 10M, 50M, 100M)
def norm_loc(df, default_rows=None):
    d = df.copy()
    if "rows" not in d.columns and "tier_rows" in d.columns:
        d["rows"] = d["tier_rows"]
    if "rows" not in d.columns and "scale_rows" in d.columns:
        d["rows"] = d["scale_rows"]
    if "rows" not in d.columns and default_rows is not None:
        d["rows"] = default_rows
    rc = "blk_read_mib" if "blk_read_mib" in d.columns else "blk_read_mb"
    wc = "blk_write_mib" if "blk_write_mib" in d.columns else "blk_write_mb"
    dc = "disk_mib" if "disk_mib" in d.columns else ("disk_mb" if "disk_mb" in d.columns else None)
    d["r_mib"] = pd.to_numeric(d[rc], errors="coerce").fillna(0.0)
    d["w_mib"] = pd.to_numeric(d[wc], errors="coerce").fillna(0.0)
    d["cpu_s"] = pd.to_numeric(d["cgroup_cpu_s"], errors="coerce").fillna(0.0)
    d["d_mib"] = pd.to_numeric(d[dc], errors="coerce").fillna(0.0) if dc else 0.0
    d["t_loc_cold"] = pd.to_numeric(d["elapsed_s"], errors="coerce")
    return d[["rows", "engine", "spec", "t_loc_cold", "cpu_s", "r_mib", "w_mib", "d_mib"]].dropna()

loc_feat = pd.concat([norm_loc(df_500, 500000), norm_loc(df_ms)], ignore_index=True)
loc_agg = loc_feat.groupby(["rows", "engine", "spec"], as_index=False).median()

# Target 1: Warm Cloud N2D (500K, 1M, 10M, 50M) paired with Warm Local elapsed_s + Local kernel IO/CPU ratios
wl_w = df_wl[df_wl["cache_mode"] == "WARM_INPROC"].groupby(["tier_rows", "engine", "spec"], as_index=False).agg(
    t_loc=("elapsed_s", "median"), disk_loc=("disk_mib", "median")
).rename(columns={"tier_rows": "rows"})
wc_w = df_wc[df_wc["cache_mode"] == "WARM_INPROC"].groupby(["tier_rows", "engine", "spec"], as_index=False).agg(
    t_cld=("elapsed_s", "median")
).rename(columns={"tier_rows": "rows"})

# Append 100M Quiesced Cloud N2D (70 cells: 5 engines x 14 specs)
g100_agg = df_g100.groupby(["engine", "spec"], as_index=False).agg(t_cld=("elapsed_s", "median"))
g100_agg["rows"] = 100_000_000
loc100 = loc_agg[loc_agg["rows"] == 100_000_000][["rows", "engine", "spec", "t_loc_cold"]].rename(columns={"t_loc_cold": "t_loc"})
loc100["disk_loc"] = loc_agg[loc_agg["rows"] == 100_000_000]["d_mib"].values

warm_pairs = pd.merge(wl_w, wc_w, on=["rows", "engine", "spec"], how="inner")
p100_pairs = pd.merge(loc100, g100_agg, on=["rows", "engine", "spec"], how="inner")
all_pairs = pd.concat([warm_pairs, p100_pairs], ignore_index=True)
dataset = pd.merge(all_pairs, loc_agg[["rows", "engine", "spec", "cpu_s", "r_mib", "w_mib", "d_mib", "t_loc_cold"]], on=["rows", "engine", "spec"], how="inner")

# Edge-case guards
assert (dataset["t_cld"] > 0).all() and (dataset["t_loc"] > 0).all(), "Non-positive latency detected!"
print(f"  Matched telemetry-feature dataset: {len(dataset)} (scale, engine, spec) cells across tiers {sorted(dataset['rows'].unique().tolist())}")

# Construct physics-grounded features (STRICTLY from local measurements + public GCE pd-ssd GiB bandwidth spec):
# GCE pd-ssd provisioned write/read BW ceiling: 0.48 MB/s per GiB (120 GiB @ <=50M -> 57.6 MB/s write, 500 GiB @ 100M -> 240 MB/s)
P_gib = np.where(dataset["rows"] >= 100_000_000, 500.0, 120.0)
bw_pd_w = np.minimum(1200.0, 0.48 * P_gib)   # GCE pd-ssd sustained write throughput cap (MiB/s)
bw_pd_r = np.minimum(1200.0, 0.48 * P_gib)   # GCE pd-ssd sustained read throughput cap (MiB/s)

# Scale local warm CPU time using measured cgroup_cpu_s / t_loc_cold concurrency Utilization factor
cpu_util = np.clip(dataset["cpu_s"] / np.maximum(dataset["t_loc_cold"], 1e-4), 0.05, 8.0)
dataset["x_0"]     = 1.0
dataset["x_tloc"]  = dataset["t_loc"]
dataset["x_cpu"]   = dataset["t_loc"] * cpu_util
dataset["x_io_r"]  = dataset["r_mib"] / bw_pd_r
dataset["x_io_w"]  = dataset["w_mib"] / bw_pd_w
dataset["x_spill"] = np.maximum(0.0, np.maximum(dataset["disk_loc"], dataset["d_mib"]) - 10649.0) / bw_pd_w
dataset["is_write_mod"] = dataset["spec"].str.startswith(("M1", "M4", "M7")).astype(float)
dataset["x_sync"]  = dataset["is_write_mod"] * (dataset["rows"] / 1e6) * (dataset["w_mib"] + 1.0) ** 0.5 / P_gib

FEAT_COLS = ["x_0", "x_tloc", "x_cpu", "x_io_r", "x_io_w", "x_spill", "x_sync"]

def fit_nonneg_log_huber(X_tr, y_tr):
    # Bounds: beta >= 0 so predictions are guaranteed strictly > 0 for every valid input (Edge Case #1)
    assert X_tr.shape[0] > X_tr.shape[1], "Underdetermined training matrix"
    assert not np.isnan(X_tr).any() and not np.isnan(y_tr).any(), "NaN in training features"
    x0 = np.array([0.005, 0.8, 0.1, 0.2, 0.5, 0.5, 0.05])
    def resid(beta):
        pred = np.maximum(X_tr @ beta, 1e-6)
        return np.log(pred) - np.log(y_tr)
    res = least_squares(resid, x0=x0, bounds=(0.0, np.inf), loss="huber", f_scale=0.25, max_nfev=4000)
    return res.x

def eval_preds(y_true, y_pred, y_naive):
    assert np.all(y_pred > 0), "Negative/zero prediction edge case violated!"
    ape_m = np.abs(y_pred - y_true) / y_true * 100.0
    ape_n = np.abs(y_naive - y_true) / y_true * 100.0
    return ape_n.mean(), np.median(ape_n), ape_m.mean(), np.median(ape_m)

print("\n  --- Out-of-Sample Evaluation 1: Leave-One-Engine-Out (LOEO, Zero Engine Leakage) ---")
loeo_preds = np.zeros(len(dataset))
for eng in sorted(dataset["engine"].unique()):
    tr_mask = (dataset["engine"] != eng).to_numpy()
    te_mask = ~tr_mask
    beta = fit_nonneg_log_huber(dataset.loc[tr_mask, FEAT_COLS].to_numpy(), dataset.loc[tr_mask, "t_cld"].to_numpy())
    p_te = np.maximum(dataset.loc[te_mask, FEAT_COLS].to_numpy() @ beta, 1e-5)
    loeo_preds[te_mask] = p_te
    nm, nmd, mm, mmd = eval_preds(dataset.loc[te_mask, "t_cld"].to_numpy(), p_te, dataset.loc[te_mask, "t_loc"].to_numpy())
    print(f"    Held-out Engine={eng:<10} (n={te_mask.sum():2d}) | Naive MAPE={nm:6.1f}% (Md={nmd:5.1f}%) -> Model OOS MAPE={mm:5.1f}% (Md={mmd:4.1f}%)")

nm_all, nmd_all, mm_all, mmd_all = eval_preds(dataset["t_cld"].to_numpy(), loeo_preds, dataset["t_loc"].to_numpy())
print(f"    >>> OVERALL LOEO ({len(dataset)} cells) | Naive MAPE={nm_all:6.1f}% (Md={nmd_all:5.1f}%) -> Model OOS MAPE={mm_all:5.1f}% (Md={mmd_all:4.1f}%)")

print("\n  --- Out-of-Sample Evaluation 2: Leave-One-Scale-Out & Forward Extrapolation (Train <=10M -> Predict 50M & 100M) ---")
for hold_sc in sorted(dataset["rows"].unique()):
    tr_m = (dataset["rows"] != hold_sc).to_numpy()
    te_m = ~tr_m
    beta = fit_nonneg_log_huber(dataset.loc[tr_m, FEAT_COLS].to_numpy(), dataset.loc[tr_m, "t_cld"].to_numpy())
    p_te = np.maximum(dataset.loc[te_m, FEAT_COLS].to_numpy() @ beta, 1e-5)
    nm, nmd, mm, mmd = eval_preds(dataset.loc[te_m, "t_cld"].to_numpy(), p_te, dataset.loc[te_m, "t_loc"].to_numpy())
    print(f"    LOSO Held-out Scale={int(hold_sc):11,d} (n={te_m.sum():2d}) | Naive MAPE={nm:6.1f}% (Md={nmd:5.1f}%) -> Model OOS MAPE={mm:5.1f}% (Md={mmd:4.1f}%)")

tr_le10 = (dataset["rows"] <= 10_000_000).to_numpy()
te_gt10 = (dataset["rows"] > 10_000_000).to_numpy()
beta_fwd = fit_nonneg_log_huber(dataset.loc[tr_le10, FEAT_COLS].to_numpy(), dataset.loc[tr_le10, "t_cld"].to_numpy())
p_fwd = np.maximum(dataset.loc[te_gt10, FEAT_COLS].to_numpy() @ beta_fwd, 1e-5)
nm_f, nmd_f, mm_f, mmd_f = eval_preds(dataset.loc[te_gt10, "t_cld"].to_numpy(), p_fwd, dataset.loc[te_gt10, "t_loc"].to_numpy())
print(f"    >>> FORWARD EXTRAPOLATION (Train <=10M -> Test 50M+100M, n={te_gt10.sum()}) | Naive MAPE={nm_f:6.1f}% (Md={nmd_f:5.1f}%) -> Model OOS MAPE={mm_f:5.1f}% (Md={mmd_f:4.1f}%)")
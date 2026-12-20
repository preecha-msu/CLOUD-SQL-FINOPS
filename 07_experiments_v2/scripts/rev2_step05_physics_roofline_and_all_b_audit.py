from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import spearmanr, kendalltau

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
EXP = V2 / "07_experiments_v2"
OUT_DIR = EXP / "processed_csv"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# ----------------------------------------------------------------------
# [1] Audit exact paths of all *rev2*.csv files (detect duplicate copies)
# ----------------------------------------------------------------------
print("=== [1/5] Exact Path & Duplicate Audit of All *rev2*.csv Files ===")
all_rev2 = sorted([p for p in EXP.rglob("*rev2*.csv") if not p.name.endswith(".sha256")])
for p in all_rev2:
    rel = p.relative_to(EXP)
    df_t = pd.read_csv(p)
    sc = Path(str(p) + ".sha256").exists()
    print(f"  {str(rel):<92} | rows={len(df_t):>4} | sha256={'YES' if sc else 'NO '}")

def pick_canonical(fname_substr: str) -> Path:
    cands = [p for p in all_rev2 if fname_substr in p.name]
    # Prefer sidecar=YES, then max rows, then latest mtime
    cands.sort(key=lambda p: (Path(str(p)+".sha256").exists(), len(pd.read_csv(p)), p.stat().st_mtime), reverse=True)
    return cands[0] if cands else None

# ----------------------------------------------------------------------
# [2] Complete Summary of B5.a (DuckDB 3-Mode) & B5.b (E2 5-Spawn CPU)
# ----------------------------------------------------------------------
print("\n=== [2/5] B5.a DuckDB 3-Mode Harness Ablation & B5.b E2 5-Spawn Heterogeneity ===")
p_3m = pick_canonical("duckdb_3mode_harness_ablation")
if p_3m:
    d3 = pd.read_csv(p_3m)
    piv_wall = d3.pivot_table(index=["tier_rows", "query_spec"], columns="harness_mode", values="wall_elapsed_s", aggfunc="median")
    piv_inner = d3.pivot_table(index=["tier_rows", "query_spec"], columns="harness_mode", values="daemon_inner_s", aggfunc="median")
    piv_rpc = d3.pivot_table(index=["tier_rows", "query_spec"], columns="harness_mode", values="rpc_overhead_ms", aggfunc="median")
    out3 = pd.DataFrame({
        "Native_InProc_s": piv_wall.get("NATIVE_INPROC_PYTHON"),
        "Daemon_Inner_s": piv_inner.get("PERSISTENT_DAEMON_RPC"),
        "Daemon_Wall_s": piv_wall.get("PERSISTENT_DAEMON_RPC"),
        "RPC_Overhead_ms": piv_rpc.get("PERSISTENT_DAEMON_RPC"),
        "Cold_CLI_s": piv_wall.get("COLD_CONTAINER_CLI"),
    })
    out3["Cold_vs_Native_x"] = out3["Cold_CLI_s"] / out3["Native_InProc_s"]
    print(out3.round(5).to_string())

p_e2 = pick_canonical("e2_5spawn_cpu_heterogeneity")
if p_e2:
    de2 = pd.read_csv(p_e2)
    print("\n  [B5.b E2 5-Spawn CPU & Provisioning Overhead]:")
    print(de2.to_string(index=False))

# ----------------------------------------------------------------------
# [3] Complete Summary of B2 & B3 (3-RDBMS Full-DDL Fixed-Chunk & DDL Threads)
# ----------------------------------------------------------------------
print("\n=== [3/5] B2 & B3 Cloud 3-RDBMS Full-DDL Fixed-Chunk & InnoDB DDL-Thread Control ===")
p_m4 = pick_canonical("3rdbms_fullddl_fixedchunk")
if p_m4:
    dm4 = pd.read_csv(p_m4)
    print("  Columns:", list(dm4.columns), "| Canonical path:", p_m4.relative_to(EXP))
    grp_cols = [c for c in ("tier_rows", "scale_rows", "engine", "strategy", "spec", "mode", "chunk_rows", "ddl_threads") if c in dm4.columns]
    val_cols = [c for c in ("elapsed_s", "wall_s", "total_s", "cpu_total_s", "cpu_s", "eff_w_mib", "wal_mib", "redo_mib", "peak_threads", "temp_spill_mib") if c in dm4.columns]
    if grp_cols and val_cols:
        print(dm4.groupby(grp_cols, dropna=False)[val_cols].agg(["count", "median"]).round(3).to_string())
    else:
        print(dm4.head(20).to_string())

# ----------------------------------------------------------------------
# [4] Complete Summary of B4 (Cloud TPC-H SF=10 6-Config incl. Tuned ClickHouse)
# ----------------------------------------------------------------------
print("\n=== [4/5] B4 Cloud TPC-H SF=10 (60M lineitem) 6-Config incl. Fairly Tuned ClickHouse ===")
p_tpch = pick_canonical("tpch_sf10_6configs")
if p_tpch:
    dt = pd.read_csv(p_tpch)
    print("  Columns:", list(dt.columns), "| Rows:", len(dt))
    q_c = next((c for c in ("query_id", "spec", "query") if c in dt.columns), None)
    e_c = next((c for c in ("engine_config", "config", "engine") if c in dt.columns), None)
    m_c = next((c for c in ("cache_mode", "mode") if c in dt.columns), None)
    w_c = next((c for c in ("elapsed_s", "wall_s") if c in dt.columns), None)
    idx_c = [c for c in ([m_c, q_c] if m_c else [q_c]) if c]
    if idx_c and e_c and w_c:
        piv_t = dt.pivot_table(index=idx_c, columns=e_c, values=w_c, aggfunc="median")
        print(piv_t.round(4).to_string())
    else:
        print(dt.head(20).to_string())

# ----------------------------------------------------------------------
# [5] Physics-Guided Roofline Resource-Vector Predictor (LOEO & LOSO + Regret)
# ----------------------------------------------------------------------
print("\n=== [5/5] Physics-Guided Roofline Resource-Vector Calibration (LOEO & LOSO) ===")
p_rv = pick_canonical("local_warm_resource_vectors")
p_pr_loc = pick_canonical("hw_microprobe_local")
p_pr_cld = pick_canonical("cloud_hw_microprobe_N2D_ZB")

pr_loc = pd.read_csv(p_pr_loc).median(numeric_only=True)
pr_cld = pd.read_csv(p_pr_cld).median(numeric_only=True)

alpha_cpu_probe = float(pr_loc["cpu1_sha256_kops_s"] / pr_cld["cpu1_sha256_kops_s"])
bw_w_loc = float(pr_loc["seq_write_mib_s"])
bw_r_loc = float(pr_loc["seq_read_mib_s"])
bw_w_cld_probe = float(pr_cld["seq_write_mib_s"])  # 240 GiB PD-SSD (~0.48 MB/s/GiB -> ~115-300 MiB/s burst/sustained)
bw_r_cld_probe = float(pr_cld["seq_read_mib_s"])
lat_sync_delta_s = max(0.0, float(pr_cld["sync_16k_lat_ms"] - pr_loc["sync_16k_lat_ms"])) / 1000.0

print(f"  Micro-Probe Ratios: alpha_cpu={alpha_cpu_probe:.3f} | Loc(R/W)={bw_r_loc:.0f}/{bw_w_loc:.0f} MiB/s | CldProbe(R/W)={bw_r_cld_probe:.0f}/{bw_w_cld_probe:.0f} MiB/s")

drv = pd.read_csv(p_rv)
med_rv = drv.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(
    loc_warm_s=("elapsed_s", "median"),
    cpu_total_s=("cpu_total_s", "median"),
    eff_r_mib=("eff_r_mib", "median"),
    eff_w_mib=("eff_w_mib", "median"),
    cg_rios=("cg_rios", "median"),
    cg_wios=("cg_wios", "median"),
    mem_mib=("mem_mib", "max"),
)

# GCE pd-ssd provisioned GiB per tier in warm daemon campaign (150 GiB for <=50M; sustained pd-ssd cap = 0.48 MiB/s per GiB)
def build_physics_features(df_in: pd.DataFrame, pd_gib: float = 150.0) -> np.ndarray:
    # Effective local IO time already embedded in loc_warm_s
    t_io_loc = df_in["eff_w_mib"].values / bw_w_loc + df_in["eff_r_mib"].values / bw_r_loc
    t_cpu_wall_est = np.maximum(df_in["loc_warm_s"].values - t_io_loc, 1e-4)

    # Sustained GCE pd-ssd write/read ceilings scale with provisioned disk size (0.48 MiB/s/GiB write, min with probe)
    bw_w_sust = min(bw_w_cld_probe, 0.48 * pd_gib)
    bw_r_sust = min(bw_r_cld_probe, 1.20 * pd_gib)

    # Excess storage serialization time on cloud pd-ssd beyond local NVMe
    dt_seq_w = np.maximum(0.0, df_in["eff_w_mib"].values / bw_w_sust - df_in["eff_w_mib"].values / bw_w_loc)
    dt_seq_r = np.maximum(0.0, df_in["eff_r_mib"].values / bw_r_sust - df_in["eff_r_mib"].values / bw_r_loc)
    # Spill/cgroups saturation interaction when RSS approaches 10.6-16 GiB buffer/cgroup boundary & heavy writes occur
    mem_pressure = np.clip(df_in["mem_mib"].values / 16384.0, 0.0, 1.0) * dt_seq_w
    io_ops_k = (df_in["cg_wios"].values + df_in["cg_rios"].values) / 1000.0

    # X columns: [1(intercept_ms), alpha_cpu * t_cpu_wall_est, dt_seq_w, dt_seq_r, mem_pressure, io_ops_k]
    return np.column_stack([
        np.ones(len(df_in)) * 0.001,
        alpha_cpu_probe * t_cpu_wall_est,
        dt_seq_w,
        dt_seq_r,
        mem_pressure,
        io_ops_k,
    ])

def fit_rel_l1(X_tr: np.ndarray, y_tr: np.ndarray) -> np.ndarray:
    # Minimize Mean/Median Relative Absolute Error |X*b - y| / y with b >= 0, anchored around physical prior [0, 1, 1, 1, 0, 0]
    b0 = np.array([0.0, 1.0, 0.5, 0.5, 0.5, 0.001])
    prior = np.array([0.0, 1.0, 0.5, 0.5, 0.0, 0.0])
    def loss(b):
        pred = np.maximum(X_tr @ b, 1e-4)
        rel_err = np.abs(pred - y_tr) / y_tr
        # Huberized relative L1 + mild L2 shrinkage toward physical prior
        reg = 0.02 * np.sum((b - prior) ** 2)
        return float(np.mean(rel_err) + reg)
    bounds = [(0.0, 5.0), (0.5, 2.5), (0.0, 5.0), (0.0, 5.0), (0.0, 10.0), (0.0, 1.0)]
    res = minimize(loss, b0, method="L-BFGS-B", bounds=bounds)
    return res.x

cloud_warm_files = sorted(EXP.rglob("telemetry_rev_cloud_warm_daemon_*.csv"))
summary_cal_rows = []

for cf in cloud_warm_files:
    dc = pd.read_csv(cf)
    if "profile" in dc.columns:
        dc = dc[dc["profile"] == "UNIFORM_65PCT"]
    if "cache_mode" in dc.columns:
        dc = dc[dc["cache_mode"] == "WARM_INPROC"]
    mc = dc.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(cld_warm_s=("elapsed_s", "median"))
    m = pd.merge(med_rv, mc, on=["tier_rows", "engine", "spec"], how="inner").reset_index(drop=True)
    if len(m) < 20:
        continue

    X_all = build_physics_features(m, pd_gib=150.0)
    y_all = m["cld_warm_s"].values

    # Zero-shot physical probe transfer (no SQL fitting: b = [0, 1.0, 1.0, 1.0, 0, 0])
    m["pred_raw"] = m["loc_warm_s"].values
    m["pred_probe_0shot"] = np.maximum(X_all @ np.array([0.0, 1.0, 0.8, 0.8, 0.0, 0.0]), 1e-4)

    # LOSO (Leave-One-Scale-Out)
    pred_scalar_loso = np.zeros(len(m))
    pred_phys_loso = np.zeros(len(m))
    for tr in sorted(m["tier_rows"].unique()):
        te = (m["tier_rows"] == tr).values
        tr_idx = ~te
        alpha_s = np.median(y_all[tr_idx] / np.maximum(m.loc[tr_idx, "loc_warm_s"].values, 1e-4))
        pred_scalar_loso[te] = alpha_s * m.loc[te, "loc_warm_s"].values
        b_fit = fit_rel_l1(X_all[tr_idx], y_all[tr_idx])
        pred_phys_loso[te] = np.maximum(X_all[te] @ b_fit, 1e-4)
    m["pred_scalar_loso"] = pred_scalar_loso
    m["pred_phys_loso"] = pred_phys_loso

    # Strict Upward Extrapolation: Train ONLY on <= 10M, Predict 50M!
    tr_le10 = (m["tier_rows"] <= 10_000_000).values
    b_up = fit_rel_l1(X_all[tr_le10], y_all[tr_le10])
    m["pred_phys_up50m"] = np.maximum(X_all @ b_up, 1e-4)

    # LOEO (Leave-One-Engine-Out)
    pred_phys_loeo = np.zeros(len(m))
    for eng in sorted(m["engine"].unique()):
        te = (m["engine"] == eng).values
        b_fit = fit_rel_l1(X_all[~te], y_all[~te])
        pred_phys_loeo[te] = np.maximum(X_all[te] @ b_fit, 1e-4)
    m["pred_phys_loeo"] = pred_phys_loeo

    vm_tag = cf.stem.replace("telemetry_rev_cloud_warm_daemon_", "")
    print(f"\n  >>> Target Cloud VM: {vm_tag} (Matched Warm Cells n={len(m)}) | Upward-Fit Coefs (<=10M): {np.round(b_up, 3)} <<<")
    for tr, g in m.groupby("tier_rows"):
        def metrics(col):
            ape = np.abs(g[col] - g["cld_warm_s"]) / g["cld_warm_s"] * 100.0
            rho, _ = spearmanr(g[col], g["cld_warm_s"])
            regs, top1 = [], []
            for sp, gs in g.groupby("spec"):
                if len(gs) >= 2:
                    best_t = gs["cld_warm_s"].min()
                    pick_t = gs.loc[gs[col].idxmin(), "cld_warm_s"]
                    regs.append((pick_t - best_t) / best_t * 100.0)
                    top1.append(int(pick_t == best_t))
            return np.mean(ape), np.median(ape), rho, np.mean(regs), f"{sum(top1)}/{len(top1)}"

        r_mape, r_md, r_rho, r_reg, r_t1 = metrics("pred_raw")
        s_mape, s_md, s_rho, s_reg, s_t1 = metrics("pred_scalar_loso")
        p_mape, p_md, p_rho, p_reg, p_t1 = metrics("pred_phys_loso")
        e_mape, e_md, e_rho, e_reg, e_t1 = metrics("pred_phys_loeo")
        z_mape, z_md, z_rho, z_reg, z_t1 = metrics("pred_probe_0shot")

        print(
            f"  Tier {tr:>10,} (n={len(g):>2}) | "
            f"MAPE: Raw={r_mape:5.1f}% Scalar={s_mape:5.1f}% 0Shot={z_mape:5.1f}% PhysLOSO={p_mape:5.1f}% PhysLOEO={e_mape:5.1f}% | "
            f"MdAPE: Raw={r_md:4.1f}%->PhysLOSO={p_md:4.1f}% (LOEO={e_md:4.1f}%) | "
            f"rho: {r_rho:.3f}->{p_rho:.3f} | Top1: {r_t1}->{p_t1} | Regret: {r_reg:5.1f}%->{p_reg:5.1f}%"
        )
        summary_cal_rows.append({
            "vm": vm_tag, "tier_rows": tr, "n_cells": len(g),
            "raw_mape": r_mape, "raw_mdape": r_md, "scalar_loso_mape": s_mape, "scalar_loso_mdape": s_md,
            "probe_0shot_mape": z_mape, "probe_0shot_mdape": z_md,
            "phys_loso_mape": p_mape, "phys_loso_mdape": p_md,
            "phys_loeo_mape": e_mape, "phys_loeo_mdape": e_md,
            "raw_rho": r_rho, "phys_loso_rho": p_rho,
            "raw_top1": r_t1, "phys_loso_top1": p_t1,
            "raw_regret_pct": r_reg, "phys_loso_regret_pct": p_reg,
        })

if summary_cal_rows:
    out_cal = OUT_DIR / "summary_rev2_physics_roofline_loeo_loso.csv"
    pd.DataFrame(summary_cal_rows).to_csv(out_cal, index=False)
    print(f"\n  [SAVED] {out_cal.relative_to(V2)}")
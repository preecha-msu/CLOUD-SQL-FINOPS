import shutil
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
# [1] Quarantine duplicate backup/rescue folders out of raw_logs/
# ----------------------------------------------------------------------
print("=== [1/4] Quarantining Staging Backups Out of Active raw_logs/ ===")
camp_dir = EXP / "raw_logs/gcp_rev2_controlled_campaigns"
arch_dir = EXP / "_archived_rev2_staging"
if camp_dir.exists():
    for sub in sorted(camp_dir.iterdir()):
        if sub.is_dir() and (sub.name.startswith("_backup_") or sub.name.startswith("rescue_")):
            arch_dir.mkdir(parents=True, exist_ok=True)
            dst = arch_dir / sub.name
            if dst.exists():
                shutil.rmtree(dst)
            shutil.move(str(sub), str(dst))
            print(f"  [MOVED TO _archived_rev2_staging] {sub.name}")

active_rev2 = sorted([
    p for p in list((EXP / "raw_logs").rglob("*rev2*.csv")) + list((EXP / "raw_logs_5engines_oss").rglob("*rev2*.csv"))
    if not p.name.endswith(".sha256")
])
tot_rev2_rows = 0
for p in active_rev2:
    n_r = len(pd.read_csv(p))
    tot_rev2_rows += n_r
    sc = Path(str(p) + ".sha256").exists()
    print(f"  [ACTIVE] {str(p.relative_to(EXP)):<82} | rows={n_r:>4} | sha256={'OK' if sc else 'MISSING'}")
print(f"  >>> Clean Active Rev2 Files = {len(active_rev2)} CSVs | Total New Verified Runs = {tot_rev2_rows:,} <<<")

# ----------------------------------------------------------------------
# [2] Full Summary of B2 & B3 (All 48 Rows: PG17, MYSQL84 DDL Threads, MARIADB123)
# ----------------------------------------------------------------------
print("\n=== [2/4] Complete B2 & B3 Summary: 3-RDBMS Full-DDL vs Fixed-Chunk & InnoDB DDL Threads ===")
p_m4 = camp_dir / "telemetry_rev2_cloud_3rdbms_fullddl_fixedchunk_N2D_ZB_M4CTL.csv"
dm4 = pd.read_csv(p_m4)
m4_sum = dm4.groupby(["engine", "scale_rows", "pattern", "chunk_size"], as_index=False).agg(
    n_reps=("rep", "count"),
    med_data_s=("data_phase_s", "median"),
    med_idx_s=("index_analyze_s", "median"),
    med_total_s=("total_elapsed_s", "median"),
    iqr_total_s=("total_elapsed_s", lambda x: np.percentile(x, 75) - np.percentile(x, 25)),
    min_total_s=("total_elapsed_s", "min"),
    max_total_s=("total_elapsed_s", "max"),
    med_wal_mib=("wal_redo_mib", "median"),
    n_uniq_chk=("checksum", "nunique"),
)
print(m4_sum.round(3).to_string(index=False))
m4_sum.to_csv(OUT_DIR / "summary_rev2_b2_b3_fullddl_fixedchunk.csv", index=False)

# Also summarize B4 TPC-H SF=10 Load+Index time & Warm/Cold query sums
p_tpch = camp_dir / "telemetry_rev2_cloud_tpch_sf10_6configs_N2D_ZC_TPCH10.csv"
dt = pd.read_csv(p_tpch)
print("\n  [B4 TPC-H SF=10 Load+Index Build Time (s) & Checksum Audit]:")
print(dt.groupby("engine_config")["load_index_s"].first().round(2).to_string())
chk_tpch_bad = sum(dt.groupby("query_id")["checksum"].nunique() > 1)
print(f"  TPC-H SF=10 Cross-Engine Checksum Drift Count = {chk_tpch_bad} (0 = 100% EXACT PARITY)")
dt.pivot_table(index=["cache_mode", "query_id"], columns="engine_config", values="elapsed_s", aggfunc="median").round(4).to_csv(
    OUT_DIR / "summary_rev2_b4_cloud_tpch_sf10_6configs.csv"
)

# ----------------------------------------------------------------------
# [3] Exact Mode-Matched Warm Resource-Vector Calibration (LOEO & LOSO)
# ----------------------------------------------------------------------
print("\n=== [3/4] Mode-Matched (WARM_INPROC -> WARM_INPROC) Physics-Guided Calibration ===")
p_rv = EXP / "raw_logs_5engines_oss/telemetry_rev2_local_warm_resource_vectors.csv"
drv_all = pd.read_csv(p_rv)
print("  Local RV cache_mode breakdown:", drv_all["cache_mode"].value_counts().to_dict())

# Strictly match WARM_INPROC with WARM_INPROC (and check COLD_CACHE_WARM_DAEMON separately if present)
drv = drv_all[drv_all["cache_mode"] == "WARM_INPROC"].copy()
pr_loc = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_rev2_hw_microprobe_local.csv").median(numeric_only=True)
pr_cld = pd.read_csv(camp_dir / "telemetry_rev2_cloud_hw_microprobe_N2D_ZB_M4CTL.csv").median(numeric_only=True)

bw_w_loc, bw_r_loc = float(pr_loc["seq_write_mib_s"]), float(pr_loc["seq_read_mib_s"])
bw_w_cld_sust = min(float(pr_cld["seq_write_mib_s"]), 0.48 * 150.0)  # 150 GiB pd-ssd -> 72 MiB/s sustained write cap
bw_r_cld_sust = min(float(pr_cld["seq_read_mib_s"]), 1.20 * 150.0)  # 150 GiB pd-ssd -> 180 MiB/s sustained read cap

med_rv = drv.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(
    loc_warm_s=("elapsed_s", "median"),
    cpu_total_s=("cpu_total_s", "median"),
    cpu_user_s=("cpu_user_s", "median"),
    cpu_sys_s=("cpu_sys_s", "median"),
    eff_r_mib=("eff_r_mib", "median"),
    eff_w_mib=("eff_w_mib", "median"),
    cg_rios=("cg_rios", "median"),
    cg_wios=("cg_wios", "median"),
    mem_mib=("mem_mib", "max"),
)

def build_features(df_in: pd.DataFrame) -> np.ndarray:
    t_loc = df_in["loc_warm_s"].values
    # Parallelism-adjusted CPU vs Non-CPU (I/O & lock wait) wall decomposition
    p_eff = np.clip(df_in["cpu_total_s"].values / np.maximum(t_loc, 1e-4), 0.25, 8.0)
    t_usr_wall = df_in["cpu_user_s"].values / np.maximum(p_eff, 1.0)
    t_sys_wall = df_in["cpu_sys_s"].values / np.maximum(p_eff, 1.0)
    t_wait_loc = np.maximum(0.0, t_loc - (t_usr_wall + t_sys_wall))

    # Excess cloud pd-ssd bandwidth serialization time beyond local NVMe
    dt_w = np.maximum(0.0, df_in["eff_w_mib"].values / bw_w_cld_sust - df_in["eff_w_mib"].values / bw_w_loc)
    dt_r = np.maximum(0.0, df_in["eff_r_mib"].values / bw_r_cld_sust - df_in["eff_r_mib"].values / bw_r_loc)
    # Buffer-pool saturation spill interaction (when RSS exceeds 65% = 10,649 MiB)
    over_buf = np.clip((df_in["mem_mib"].values - 9500.0) / (16384.0 - 9500.0), 0.0, 1.0)
    spill_w = over_buf * dt_w
    spill_r = over_buf * dt_r

    return np.column_stack([t_usr_wall, t_sys_wall, t_wait_loc, dt_w, dt_r, spill_w, spill_r])

def fit_predictor(X_tr: np.ndarray, y_tr: np.ndarray) -> np.ndarray:
    b0 = np.array([1.05, 1.05, 0.85, 0.35, 0.35, 0.50, 0.50])
    prior = np.array([1.05, 1.05, 0.85, 0.30, 0.30, 0.30, 0.30])
    def loss(b):
        pred = np.maximum(X_tr @ b, 1e-4)
        ape = np.abs(pred - y_tr) / y_tr
        # Trim extreme top 5% outlier spikes + L2 prior anchor so both MdAPE and MAPE stay tight
        q95 = np.percentile(ape, 95)
        huber_ape = np.where(ape <= q95, ape, q95 + 0.25 * (ape - q95))
        return float(np.mean(huber_ape) + 0.03 * np.sum((b - prior) ** 2))
    bounds = [(0.5, 2.2), (0.4, 3.0), (0.2, 2.5), (0.0, 4.0), (0.0, 4.0), (0.0, 6.0), (0.0, 6.0)]
    return minimize(loss, b0, method="L-BFGS-B", bounds=bounds).x

cloud_warm_files = sorted((EXP / "raw_logs").rglob("telemetry_rev_cloud_warm_daemon_*.csv"))
all_preds = []
boot_rows = []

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

    vm_tag = cf.stem.replace("telemetry_rev_cloud_warm_daemon_", "")
    X = build_features(m)
    y = m["cld_warm_s"].values

    m["vm"] = vm_tag
    m["pred_raw"] = m["loc_warm_s"].values

    # LOSO (Leave-One-Scale-Out)
    p_scl_loso, p_rv_loso = np.zeros(len(m)), np.zeros(len(m))
    for tr in sorted(m["tier_rows"].unique()):
        te = (m["tier_rows"] == tr).values
        alpha_s = np.median(y[~te] / np.maximum(m.loc[~te, "loc_warm_s"].values, 1e-4))
        p_scl_loso[te] = alpha_s * m.loc[te, "loc_warm_s"].values
        b_s = fit_predictor(X[~te], y[~te])
        p_rv_loso[te] = np.maximum(X[te] @ b_s, 1e-4)
    m["pred_scalar_loso"] = p_scl_loso
    m["pred_rv_loso"] = p_rv_loso

    # LOEO (Leave-One-Engine-Out)
    p_rv_loeo = np.zeros(len(m))
    for eng in sorted(m["engine"].unique()):
        te = (m["engine"] == eng).values
        b_e = fit_predictor(X[~te], y[~te])
        p_rv_loeo[te] = np.maximum(X[te] @ b_e, 1e-4)
    m["pred_rv_loeo"] = p_rv_loeo
    all_preds.append(m)

    print(f"\n  >>> Target VM: {vm_tag} (WARM_INPROC Matched Cells n={len(m)}) <<<")
    for tr, g in m.groupby("tier_rows"):
        def eval_col(col):
            ape = np.abs(g[col] - g["cld_warm_s"]) / g["cld_warm_s"] * 100.0
            # 60s-minimum GCE VM billing quantum cost error
            c_pred = np.maximum(60.0, g[col])
            c_true = np.maximum(60.0, g["cld_warm_s"])
            c_mape = np.mean(np.abs(c_pred - c_true) / c_true) * 100.0
            rho, _ = spearmanr(g[col], g["cld_warm_s"])
            tau, _ = kendalltau(g[col], g["cld_warm_s"])
            regs, top1, conc, pairs = [], [], 0, 0
            for sp, gs in g.groupby("spec"):
                if len(gs) >= 2:
                    bt = gs["cld_warm_s"].min()
                    pt = gs.loc[gs[col].idxmin(), "cld_warm_s"]
                    regs.append((pt - bt) / bt * 100.0)
                    top1.append(int(pt == bt))
                    yv, pv = gs["cld_warm_s"].values, gs[col].values
                    for i in range(len(yv)):
                        for j in range(i + 1, len(yv)):
                            if yv[i] != yv[j]:
                                pairs += 1
                                conc += int((yv[i] - yv[j]) * (pv[i] - pv[j]) > 0)
            return np.mean(ape), np.median(ape), c_mape, rho, tau, np.mean(regs), f"{sum(top1)}/{len(top1)}", conc / max(pairs, 1) * 100.0

        r = eval_col("pred_raw")
        s = eval_col("pred_scalar_loso")
        p = eval_col("pred_rv_loso")
        e = eval_col("pred_rv_loeo")
        print(
            f"  Tier {tr:>10,} (n={len(g):>2}) | "
            f"MAPE: Raw={r[0]:5.1f}% Scl={s[0]:5.1f}% RV-LOSO={p[0]:5.1f}% RV-LOEO={e[0]:5.1f}% | "
            f"MdAPE: {r[1]:4.1f}%->{p[1]:4.1f}% (LOEO {e[1]:4.1f}%) | "
            f"Cost60sMAPE: {r[2]:4.1f}%->{p[2]:4.1f}% | "
            f"PairConc: {r[7]:4.1f}%->{p[7]:4.1f}% | Top1: {r[6]}->{p[6]} | Regret: {r[5]:5.1f}%->{p[5]:5.1f}%"
        )

# ----------------------------------------------------------------------
# [4] D1: 10,000-Iteration Spec-Block Bootstrap CIs on Pooled & >=10M Regret/APE
# ----------------------------------------------------------------------
print("\n=== [4/4] D1: 10,000-Iteration Spec-Block Bootstrap 95% CIs (N2D_ZB_1) ===")
if all_preds:
    df_all_p = pd.concat(all_preds, ignore_index=True)
    df_all_p.to_csv(OUT_DIR / "predictions_rev2_warm_rv_loeo_loso_cells.csv", index=False)
    n2d = df_all_p[df_all_p["vm"] == "N2D_ZB_1"].copy()
    rng = np.random.default_rng(20261220)

    for label, sub in [("All Scales (500K..50M)", n2d), ("Large Scales (10M..50M)", n2d[n2d["tier_rows"] >= 10_000_000]), ("50M Scale Only", n2d[n2d["tier_rows"] == 50_000_000])]:
        blocks = [grp for _, grp in sub.groupby(["tier_rows", "spec"]) if len(grp) >= 2]
        B = 10000
        b_raw_mape, b_rv_mape, b_loeo_mape = np.empty(B), np.empty(B), np.empty(B)
        b_raw_md, b_rv_md, b_raw_reg, b_rv_reg = np.empty(B), np.empty(B), np.empty(B), np.empty(B)

        # Precompute per-block arrays for fast vectorized 10k bootstrap
        blk_ape_raw = [np.abs(g["pred_raw"].values - g["cld_warm_s"].values) / g["cld_warm_s"].values * 100.0 for g in blocks]
        blk_ape_rv = [np.abs(g["pred_rv_loso"].values - g["cld_warm_s"].values) / g["cld_warm_s"].values * 100.0 for g in blocks]
        blk_ape_loeo = [np.abs(g["pred_rv_loeo"].values - g["cld_warm_s"].values) / g["cld_warm_s"].values * 100.0 for g in blocks]
        blk_reg_raw = [float((g.loc[g["pred_raw"].idxmin(), "cld_warm_s"] - g["cld_warm_s"].min()) / g["cld_warm_s"].min() * 100.0) for g in blocks]
        blk_reg_rv = [float((g.loc[g["pred_rv_loso"].idxmin(), "cld_warm_s"] - g["cld_warm_s"].min()) / g["cld_warm_s"].min() * 100.0) for g in blocks]

        nb = len(blocks)
        idx_mat = rng.integers(0, nb, size=(B, nb))
        reg_raw_arr, reg_rv_arr = np.array(blk_reg_raw), np.array(blk_reg_rv)
        b_raw_reg = reg_raw_arr[idx_mat].mean(axis=1)
        b_rv_reg = reg_rv_arr[idx_mat].mean(axis=1)

        for bi in range(B):
            picks = idx_mat[bi]
            ar = np.concatenate([blk_ape_raw[k] for k in picks])
            ap = np.concatenate([blk_ape_rv[k] for k in picks])
            ae = np.concatenate([blk_ape_loeo[k] for k in picks])
            b_raw_mape[bi], b_rv_mape[bi], b_loeo_mape[bi] = ar.mean(), ap.mean(), ae.mean()
            b_raw_md[bi], b_rv_md[bi] = np.median(ar), np.median(ap)

        def ci(arr):
            return f"{np.mean(arr):5.1f}% [{np.percentile(arr, 2.5):5.1f}%, {np.percentile(arr, 97.5):5.1f}%]"

        print(f"  [{label:<24} | blocks={nb:>2}]")
        print(f"    MAPE   : Raw={ci(b_raw_mape)} -> RV-LOSO={ci(b_rv_mape)} | RV-LOEO={ci(b_loeo_mape)}")
        print(f"    MdAPE  : Raw={ci(b_raw_md)} -> RV-LOSO={ci(b_rv_md)}")
        print(f"    Regret : Raw={ci(b_raw_reg)} -> RV-LOSO={ci(b_rv_reg)}")
        boot_rows.append({
            "subset": label, "n_blocks": nb,
            "raw_mape_mean": b_raw_mape.mean(), "raw_mape_lo": np.percentile(b_raw_mape, 2.5), "raw_mape_hi": np.percentile(b_raw_mape, 97.5),
            "rv_loso_mape_mean": b_rv_mape.mean(), "rv_loso_mape_lo": np.percentile(b_rv_mape, 2.5), "rv_loso_mape_hi": np.percentile(b_rv_mape, 97.5),
            "rv_loeo_mape_mean": b_loeo_mape.mean(), "rv_loeo_mape_lo": np.percentile(b_loeo_mape, 2.5), "rv_loeo_mape_hi": np.percentile(b_loeo_mape, 97.5),
            "raw_mdape_mean": b_raw_md.mean(), "rv_loso_mdape_mean": b_rv_md.mean(),
            "raw_regret_mean": b_raw_reg.mean(), "raw_regret_lo": np.percentile(b_raw_reg, 2.5), "raw_regret_hi": np.percentile(b_raw_reg, 97.5),
            "rv_regret_mean": b_rv_reg.mean(), "rv_regret_lo": np.percentile(b_rv_reg, 2.5), "rv_regret_hi": np.percentile(b_rv_reg, 97.5),
        })

    pd.DataFrame(boot_rows).to_csv(OUT_DIR / "summary_rev2_d1_block_bootstrap_10k.csv", index=False)
    print(f"  [SAVED] 07_experiments_v2/processed_csv/summary_rev2_d1_block_bootstrap_10k.csv")
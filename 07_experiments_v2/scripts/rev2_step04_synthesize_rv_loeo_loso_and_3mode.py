from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import spearmanr, kendalltau

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_OSS = V2 / "07_experiments_v2/raw_logs_5engines_oss"
RAW_MAIN = V2 / "07_experiments_v2/raw_logs"

def find_one(pattern: str) -> Path:
    hits = []
    for d in (RAW_OSS, RAW_MAIN, V2 / "07_experiments_v2"):
        if d.exists():
            hits.extend([p for p in d.rglob(pattern) if p.is_file() and not p.name.endswith(".sha256")])
    if not hits:
        return None
    return sorted(hits, key=lambda p: p.stat().st_mtime, reverse=True)[0]

# ----------------------------------------------------------------------
# [1] Inventory of ALL telemetry_rev2_* files (Local + Cloud)
# ----------------------------------------------------------------------
print("=== [1/4] Complete Inventory of All Rev2 Telemetry CSVs (Local & Cloud) ===")
rev2_files = sorted(
    {p.resolve() for p in (V2 / "07_experiments_v2").rglob("*rev2*.csv") if not p.name.endswith(".sha256")},
    key=lambda x: x.name
)
for fp in rev2_files:
    df_tmp = pd.read_csv(fp)
    sc = Path(str(fp) + ".sha256")
    print(f"  {fp.name:<62} | rows={len(df_tmp):>4} | sidecar={'YES' if sc.exists() else 'NO '}")

# ----------------------------------------------------------------------
# [2] B5.a DuckDB 3-Mode Harness Ablation Summary
# ----------------------------------------------------------------------
f_3m = find_one("telemetry_rev2_local_duckdb_3mode_harness_ablation.csv")
print("\n=== [2/4] B5.a DuckDB 3-Mode Harness Ablation (Medians & Overhead Ratios) ===")
if f_3m:
    d3 = pd.read_csv(f_3m)
    print("  Columns:", list(d3.columns))
    t_c = next((c for c in ("tier_rows", "scale_rows", "tier") if c in d3.columns), d3.columns[0])
    m_c = next((c for c in ("harness_mode", "mode", "exec_mode") if c in d3.columns), None)
    s_c = next((c for c in ("spec", "query_id", "module") if c in d3.columns), None)
    e_c = next((c for c in ("elapsed_s", "wall_s", "total_s") if c in d3.columns), None)
    if m_c and s_c and e_c:
        piv3 = d3.pivot_table(index=[t_c, s_c], columns=m_c, values=e_c, aggfunc="median")
        print(piv3.round(5).to_string())
    else:
        print(d3.head(15).to_string())

# ----------------------------------------------------------------------
# [3] Hardware Micro-Probe Summary (Local vs Cloud VMs)
# ----------------------------------------------------------------------
print("\n=== [3/4] Hardware Micro-Probe Bandwidth/IOPS Coefficients (Local vs Cloud) ===")
probe_files = [p for p in rev2_files if "microprobe" in p.name.lower()]
if probe_files:
    dp = pd.concat([pd.read_csv(p).assign(_file=p.name) for p in probe_files], ignore_index=True)
    num_cols = [c for c in dp.select_dtypes(include=[np.number]).columns if c not in ("rep", "rep_no")]
    grp_col = "env" if "env" in dp.columns else "_file"
    print(dp.groupby(grp_col)[num_cols].median().round(3).to_string())

# ----------------------------------------------------------------------
# [4] B1-RV Resource-Vector Mechanistic Decomposition & Cloud Matching
# ----------------------------------------------------------------------
f_rv = find_one("telemetry_rev2_local_warm_resource_vectors.csv")
print("\n=== [4/4] B1-RV Resource-Vector Mechanistic Profile & LOEO/LOSO Cloud Calibration ===")
if f_rv:
    drv = pd.read_csv(f_rv)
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
    print("  50M-Row Resource-Vector Breakdown (Median per Engine across 9 Shared Specs):")
    shared_50m = med_rv[(med_rv["tier_rows"] == 50_000_000) & (med_rv["spec"] != "M3_PARQUET")]
    eng_50m = shared_50m.groupby("engine").agg(
        sum_warm_s=("loc_warm_s", "sum"),
        sum_cpu_s=("cpu_total_s", "sum"),
        cpu_to_wall=("cpu_total_s", lambda x: x.sum() / shared_50m.loc[x.index, "loc_warm_s"].sum()),
        sum_eff_r_gib=("eff_r_mib", lambda x: x.sum() / 1024.0),
        sum_eff_w_gib=("eff_w_mib", lambda x: x.sum() / 1024.0),
        peak_mem_mib=("mem_mib", "max"),
    ).sort_values("sum_warm_s")
    print(eng_50m.round(3).to_string())

    # Match against Cloud Warm Daemon (N2_ZB_1 and N2D_ZB_1) for Naive Scalar vs Resource-Vector LOEO/LOSO
    cloud_warm_files = sorted((V2 / "07_experiments_v2").rglob("telemetry_rev_cloud_warm_daemon_*.csv"))
    for cf in cloud_warm_files:
        dc = pd.read_csv(cf)
        if "profile" in dc.columns:
            dc = dc[dc["profile"] == "UNIFORM_65PCT"]
        if "cache_mode" in dc.columns:
            dc = dc[dc["cache_mode"] == "WARM_INPROC"]
        mc = dc.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(cld_warm_s=("elapsed_s", "median"))
        m = pd.merge(med_rv, mc, on=["tier_rows", "engine", "spec"], how="inner")
        if len(m) < 20:
            continue

        # Features for non-negative mechanistic linear model: T_cloud ~ b1*cpu_user_s + b2*cpu_sys_s + b3*eff_r_mib + b4*eff_w_mib + b5*loc_warm_s
        from scipy.optimize import nnls
        feat_cols = ["cpu_user_s", "cpu_sys_s", "eff_r_mib", "eff_w_mib", "cg_wios"]

        # 1) Uncalibrated Local time: pred = loc_warm_s
        m["pred_raw"] = m["loc_warm_s"]

        # 2) LOSO (Leave-One-Scale-Out): fit on all other scales, predict held-out scale
        pred_scalar_loso = np.zeros(len(m))
        pred_rv_loso = np.zeros(len(m))
        for tr in m["tier_rows"].unique():
            idx_te = (m["tier_rows"] == tr).values
            idx_tr = ~idx_te
            # Log-weighted / relative-error NNLS so sub-second and 500s queries get balanced weight
            w_tr = 1.0 / np.maximum(m.loc[idx_tr, "cld_warm_s"].values, 0.01)
            # Scalar factor
            alpha = np.median(m.loc[idx_tr, "cld_warm_s"].values / np.maximum(m.loc[idx_tr, "loc_warm_s"].values, 1e-4))
            pred_scalar_loso[idx_te] = alpha * m.loc[idx_te, "loc_warm_s"].values
            # RV NNLS
            X_tr = m.loc[idx_tr, feat_cols].values * w_tr[:, None]
            y_tr = m.loc[idx_tr, "cld_warm_s"].values * w_tr
            coef, _ = nnls(X_tr, y_tr)
            pred_rv_loso[idx_te] = np.maximum(m.loc[idx_te, feat_cols].values @ coef, 1e-4)

        m["pred_scalar_loso"] = pred_scalar_loso
        m["pred_rv_loso"] = pred_rv_loso

        # 3) LOEO (Leave-One-Engine-Out): fit on 4 engines, predict held-out 5th engine
        pred_rv_loeo = np.zeros(len(m))
        for eng in m["engine"].unique():
            idx_te = (m["engine"] == eng).values
            idx_tr = ~idx_te
            w_tr = 1.0 / np.maximum(m.loc[idx_tr, "cld_warm_s"].values, 0.01)
            X_tr = m.loc[idx_tr, feat_cols].values * w_tr[:, None]
            y_tr = m.loc[idx_tr, "cld_warm_s"].values * w_tr
            coef, _ = nnls(X_tr, y_tr)
            pred_rv_loeo[idx_te] = np.maximum(m.loc[idx_te, feat_cols].values @ coef, 1e-4)
        m["pred_rv_loeo"] = pred_rv_loeo

        print(f"\n  --- Calibration Against {cf.name} (Matched Warm Cells n={len(m)}) ---")
        for tr, g in m.groupby("tier_rows"):
            ape_raw = np.abs(g["pred_raw"] - g["cld_warm_s"]) / g["cld_warm_s"] * 100.0
            ape_scl = np.abs(g["pred_scalar_loso"] - g["cld_warm_s"]) / g["cld_warm_s"] * 100.0
            ape_rv_s = np.abs(g["pred_rv_loso"] - g["cld_warm_s"]) / g["cld_warm_s"] * 100.0
            ape_rv_e = np.abs(g["pred_rv_loeo"] - g["cld_warm_s"]) / g["cld_warm_s"] * 100.0
            rho_raw, _ = spearmanr(g["pred_raw"], g["cld_warm_s"])
            rho_rv, _ = spearmanr(g["pred_rv_loso"], g["cld_warm_s"])
            # Top-1 engine selection regret per spec (seconds & relative %)
            reg_raw, reg_rv = [], []
            for sp, gs in g.groupby("spec"):
                if len(gs) >= 2:
                    best_true = gs["cld_warm_s"].min()
                    pick_raw = gs.loc[gs["pred_raw"].idxmin(), "cld_warm_s"]
                    pick_rv = gs.loc[gs["pred_rv_loso"].idxmin(), "cld_warm_s"]
                    reg_raw.append((pick_raw - best_true) / best_true * 100.0)
                    reg_rv.append((pick_rv - best_true) / best_true * 100.0)
            print(
                f"  Tier {tr:>10,} (n={len(g):>2}): "
                f"MedAPE Raw={np.median(ape_raw):5.1f}% | Scalar-LOSO={np.median(ape_scl):5.1f}% | "
                f"RV-LOSO={np.median(ape_rv_s):5.1f}% | RV-LOEO={np.median(ape_rv_e):5.1f}% | "
                f"rho(Raw->RV)={rho_raw:.3f}->{rho_rv:.3f} | MeanRegret(Raw/RV)={np.mean(reg_raw):.1f}%/{np.mean(reg_rv):.1f}%"
            )
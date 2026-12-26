import hashlib, warnings
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.model_selection import GroupKFold

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "07_experiments_v2"
SYN7 = EXP / "synthesis_rev7_v21"
OUT8 = EXP / "synthesis_rev8_v22"
OUT8.mkdir(parents=True, exist_ok=True)

def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

def save_verified_csv(df: pd.DataFrame, name: str) -> Path:
    p = OUT8 / name
    df.to_csv(p, index=False, lineterminator="\n")
    Path(str(p) + ".sha256").write_text(f"{sha256_file(p)}  {p.name}\n", encoding="utf-8")
    return p

pr_loc = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_rev2_hw_microprobe_local.csv").median(numeric_only=True)
pr_cld150 = pd.read_csv(EXP / "raw_logs/gcp_rev2_controlled_campaigns/telemetry_rev2_cloud_hw_microprobe_N2D_ZB_M4CTL.csv").median(numeric_only=True)
bw_w_loc, bw_r_loc = float(pr_loc["seq_write_mib_s"]), float(pr_loc["seq_read_mib_s"])
bw_w_cld150, bw_r_cld150 = min(float(pr_cld150["seq_write_mib_s"]), 0.48 * 150.0), min(float(pr_cld150["seq_read_mib_s"]), 1.20 * 150.0)
RATE_N2D_150 = 0.38536 + 150.0 * (0.187 / 730.0) + 50.0 * (0.044 / 730.0)

drv = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_rev2_local_warm_resource_vectors.csv")
med_rv = drv[drv["cache_mode"] == "WARM_INPROC"].groupby(["tier_rows", "engine", "spec"], as_index=False).agg(
    loc_warm_s=("elapsed_s", "median"), cpu_total_s=("cpu_total_s", "median"),
    cpu_user_s=("cpu_user_s", "median"), cpu_sys_s=("cpu_sys_s", "median"),
    eff_r_mib=("eff_r_mib", "median"), eff_w_mib=("eff_w_mib", "median"), mem_mib=("mem_mib", "max")
)
dc_n2d = pd.read_csv(EXP / "raw_logs/gcp_rev_phase4_multivm_warm/telemetry_rev_cloud_warm_daemon_N2D_ZB_1.csv")
mc_n2d = dc_n2d[(dc_n2d["profile"] == "UNIFORM_65PCT") & (dc_n2d["cache_mode"] == "WARM_INPROC")].groupby(
    ["tier_rows", "engine", "spec"], as_index=False
).agg(cld_warm_s=("elapsed_s", "median"))
n2d = pd.merge(med_rv, mc_n2d, on=["tier_rows", "engine", "spec"], how="inner").reset_index(drop=True)

def build_raw_X(df_in):
    return np.column_stack([df_in["loc_warm_s"], df_in["cpu_user_s"], df_in["cpu_sys_s"],
                            df_in["eff_r_mib"], df_in["eff_w_mib"], df_in["mem_mib"]])

def build_physics_X(df_in):
    t_loc = np.maximum(df_in["loc_warm_s"].values, 1e-4)
    p_eff = np.clip(df_in["cpu_total_s"].values / t_loc, 1.0, 8.0)
    tu, ts = df_in["cpu_user_s"].values / p_eff, df_in["cpu_sys_s"].values / p_eff
    tw = np.maximum(0.0, df_in["loc_warm_s"].values - (tu + ts))
    dtw = np.maximum(0.0, df_in["eff_w_mib"].values / bw_w_cld150 - df_in["eff_w_mib"].values / bw_w_loc)
    dtr = np.maximum(0.0, df_in["eff_r_mib"].values / bw_r_cld150 - df_in["eff_r_mib"].values / bw_r_loc)
    ob = np.clip((df_in["mem_mib"].values - 9500.0) / 6884.0, 0.0, 1.0)
    return np.column_stack([tu, ts, tw, dtw, dtr, ob * dtw, ob * dtr])

def fit_physics_huber(X_tr, y_tr, lam: float = 0.03):
    b0 = np.array([1.05, 1.05, 0.85, 0.35, 0.35, 0.50, 0.50])
    pr = np.array([1.05, 1.05, 0.85, 0.30, 0.30, 0.30, 0.30])
    bn = [(0.5, 2.2), (0.4, 3.0), (0.2, 2.5), (0.0, 4.0), (0.0, 4.0), (0.0, 6.0), (0.0, 6.0)]
    def loss(b):
        pred = np.maximum(X_tr @ b, 1e-4)
        ape = np.abs(pred - y_tr) / y_tr
        q95 = np.percentile(ape, 95)
        return float(np.mean(np.where(ape <= q95, ape, q95 + 0.25 * (ape - q95))) + lam * np.sum((b - pr) ** 2))
    return minimize(loss, b0, method="L-BFGS-B", bounds=bn).x

print("==============================================================================")
print(" [TASK 2.3] GBR 245.9% DIAGNOSTIC (RAW-TARGET vs LOG-TARGET) & BASELINE SPECS")
print("==============================================================================")
gbr_rows = []
for gmode in ["Raw_Target_Huber_GBR", "Log_Target_Huber_GBR"]:
    preds_g = np.zeros(len(n2d))
    for sc_val in sorted(n2d["tier_rows"].unique()):
        te_m = (n2d["tier_rows"] == sc_val).values
        tr_df, te_df = n2d[~te_m].reset_index(drop=True), n2d[te_m].reset_index(drop=True)
        Xtr, Xte, ytr = build_raw_X(tr_df), build_raw_X(te_df), tr_df["cld_warm_s"].values
        splits = list(GroupKFold(n_splits=3).split(Xtr, ytr, tr_df["tier_rows"].values))
        best_hp, best_s = None, float("inf")
        for lr, md, msl in [(0.03, 2, 3), (0.05, 3, 2), (0.08, 2, 2), (0.05, 4, 3)]:
            oof = np.zeros(len(tr_df))
            for itr, ival in splits:
                m = GradientBoostingRegressor(loss="huber", n_estimators=250, learning_rate=lr, max_depth=md, min_samples_leaf=msl, random_state=42)
                if gmode == "Raw_Target_Huber_GBR":
                    oof[ival] = np.maximum(1e-4, m.fit(Xtr[itr], ytr[itr]).predict(Xtr[ival]))
                else:
                    oof[ival] = np.exp(np.clip(m.fit(Xtr[itr], np.log(np.maximum(ytr[itr], 1e-4))).predict(Xtr[ival]), -15, 15))
            s_cur = float(np.mean(np.abs(oof - ytr) / ytr))
            if s_cur < best_s:
                best_s, best_hp = s_cur, (lr, md, msl)
        lr, md, msl = best_hp
        mf = GradientBoostingRegressor(loss="huber", n_estimators=250, learning_rate=lr, max_depth=md, min_samples_leaf=msl, random_state=42)
        p_fold = np.maximum(1e-4, mf.fit(Xtr, ytr).predict(Xte)) if gmode == "Raw_Target_Huber_GBR" else np.exp(np.clip(mf.fit(Xtr, np.log(np.maximum(ytr, 1e-4))).predict(Xte), -15, 15))
        preds_g[te_m] = p_fold
        yt_f = te_df["cld_warm_s"].values
        gbr_rows.append({
            "GBR_Variant": gmode, "HeldOut_Scale": int(sc_val), "Selected_HP": str(best_hp),
            "Fold_MAPE%": round(float(np.mean(100.0 * np.abs(p_fold - yt_f) / yt_f)), 1),
            "Fold_MdAPE%": round(float(np.median(100.0 * np.abs(p_fold - yt_f) / yt_f)), 1),
            "Min_True_s": round(float(yt_f.min()), 4), "Min_Pred_s": round(float(p_fold.min()), 4),
            "Max_True_s": round(float(yt_f.max()), 1), "Max_Pred_s": round(float(p_fold.max()), 1),
        })
    yt_all = n2d["cld_warm_s"].values
    r2_g = 1.0 - np.sum((yt_all - preds_g) ** 2) / np.sum((yt_all - np.mean(yt_all)) ** 2)
    print(f"  {gmode:<22} -> Overall LOSO MAPE={np.mean(100*np.abs(preds_g - yt_all)/yt_all):.1f}%, MdAPE={np.median(100*np.abs(preds_g - yt_all)/yt_all):.1f}%, RMSE={np.sqrt(np.mean((preds_g - yt_all)**2)):.1f}s, R2={r2_g:.3f}")

df_gbr_diag = pd.DataFrame(gbr_rows)
save_verified_csv(df_gbr_diag, "v22_gbr_245pct_fold_diagnostic.csv")
print(df_gbr_diag.to_string(index=False))

df_sb7 = pd.read_csv(SYN7 / "v21_strong_baselines_nested_cv_pre_post_calibration.csv")
save_verified_csv(df_sb7, "v22_complete_baseline_specs_and_results.csv")

print("\n==============================================================================")
print(" [TASK 2.4] EQ. (7) COEFFICIENT FOLD-STABILITY (LOSO & LOEO) & LAMBDA SWEEP")
print("==============================================================================")
term_names = [
    ("beta_u (User CPU / P_eff)",         1.05, "Per-vCPU user compute scaling"),
    ("beta_s (Kernel Sys CPU / P_eff)",   1.05, "Per-vCPU kernel/syscall scaling"),
    ("beta_0 (Local Non-CPU Wait)",       0.85, "Residual sync & hypervisor wait dampening"),
    ("beta_w (Excess Cloud Write I/O)",   0.30, "Steady-state cloud pd-ssd write serialization"),
    ("beta_r (Excess Cloud Read I/O)",    0.30, "Steady-state cloud pd-ssd read serialization"),
    ("beta_w,sp (Spill-Gated Write I/O)", 0.30, "Buffer-exhaustion write amplification"),
    ("beta_r,sp (Spill-Gated Read I/O)",  0.30, "Buffer-exhaustion read thrashing"),
]
Xp_all, yp_all = build_physics_X(n2d), n2d["cld_warm_s"].values
loso_b = np.vstack([fit_physics_huber(Xp_all[(n2d["tier_rows"] != s).values], yp_all[(n2d["tier_rows"] != s).values]) for s in sorted(n2d["tier_rows"].unique())])
loeo_b = np.vstack([fit_physics_huber(Xp_all[(n2d["engine"] != e).values], yp_all[(n2d["engine"] != e).values]) for e in sorted(n2d["engine"].unique())])

coef_rows = []
for j, (tname, uprior, meaning) in enumerate(term_names):
    preds_drop = np.zeros(len(n2d))
    for s in sorted(n2d["tier_rows"].unique()):
        te_m = (n2d["tier_rows"] == s).values
        X_sub = Xp_all.copy(); X_sub[:, j] = 0.0
        bf = fit_physics_huber(X_sub[~te_m], yp_all[~te_m]); bf[j] = 0.0
        preds_drop[te_m] = np.maximum(X_sub[te_m] @ bf, 1e-4)
    mdrop = round(float(np.mean(100.0 * np.abs(preds_drop - yp_all) / yp_all)), 1)
    coef_rows.append({
        "Coefficient": tname, "Unit_Prior": uprior,
        "LOSO_Mean_SD": f"{loso_b[:,j].mean():.3f} +/- {loso_b[:,j].std(ddof=1):.3f}",
        "LOSO_Min_Max": f"[{loso_b[:,j].min():.3f}, {loso_b[:,j].max():.3f}]",
        "LOEO_Mean_SD": f"{loeo_b[:,j].mean():.3f} +/- {loeo_b[:,j].std(ddof=1):.3f}",
        "Drop_Term_LOSO_MAPE%": mdrop, "Delta_MAPE_pp": round(mdrop - 45.5, 1),
        "Physical_Meaning": meaning,
    })
df_coef = pd.DataFrame(coef_rows)
save_verified_csv(df_coef, "v22_physics_rv_beta_stability.csv")
print(df_coef[["Coefficient", "Unit_Prior", "LOSO_Mean_SD", "LOSO_Min_Max", "LOEO_Mean_SD", "Drop_Term_LOSO_MAPE%", "Delta_MAPE_pp"]].to_string(index=False))

lam_rows = []
for lv in [0.0, 0.005, 0.01, 0.03, 0.10, 0.25]:
    pr_l = np.zeros(len(n2d))
    for s in sorted(n2d["tier_rows"].unique()):
        te_m = (n2d["tier_rows"] == s).values
        pr_l[te_m] = np.maximum(Xp_all[te_m] @ fit_physics_huber(Xp_all[~te_m], yp_all[~te_m], lam=lv), 1e-4)
    ape_l = 100.0 * np.abs(pr_l - yp_all) / yp_all
    m50 = (n2d["tier_rows"] == 50_000_000).values
    ct50 = (RATE_N2D_150 / 3600.0) * np.maximum(60.0, yp_all[m50])
    ch50 = (RATE_N2D_150 / 3600.0) * np.maximum(60.0, pr_l[m50])
    lam_rows.append({
        "Prior_Weight_lambda": lv,
        "LOSO_MAPE%": round(float(np.mean(ape_l)), 2),
        "LOSO_MdAPE%": round(float(np.median(ape_l)), 2),
        "50M_Cost60s_MAPE%": round(float(np.mean(100.0 * np.abs(ch50 - ct50) / ct50)), 2),
    })
df_lam = pd.DataFrame(lam_rows)
save_verified_csv(df_lam, "v22_physics_rv_lambda_sensitivity.csv")
print("\n--- Prior Regularization Weight lambda Sensitivity ---")
print(df_lam.to_string(index=False))

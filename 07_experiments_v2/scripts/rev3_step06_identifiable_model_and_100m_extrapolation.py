from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import spearmanr

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
OUT = EXP / "processed_csv"
OUT.mkdir(parents=True, exist_ok=True)

pr_loc = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_rev2_hw_microprobe_local.csv").median(numeric_only=True)
pr_n2d = pd.read_csv(EXP / "raw_logs/gcp_rev2_controlled_campaigns/telemetry_rev2_cloud_hw_microprobe_N2D_ZB_M4CTL.csv").median(numeric_only=True)
df_e2p = pd.read_csv(EXP / "raw_logs/gcp_rev2_controlled_campaigns/telemetry_rev2_cloud_e2_5spawn_cpu_heterogeneity.csv")

bw_w_loc, bw_r_loc = float(pr_loc["seq_write_mib_s"]), float(pr_loc["seq_read_mib_s"])
cpu_loc = float(pr_loc["cpu1_sha256_kops_s"])
cpu_n2d = float(pr_n2d["cpu1_sha256_kops_s"])
cpu_e2_med = float(df_e2p["cpu1_sha256_kops_s"].median())

alpha_n2d = cpu_loc / cpu_n2d
alpha_e2  = cpu_loc / cpu_e2_med
alpha_n2  = 1.320

print("=== [C1] PHYSICAL MICRO-PROBE CONSTANTS ===")
print(f"  Local R/W BW = {bw_r_loc:.1f} / {bw_w_loc:.1f} MiB/s | alpha_cpu: N2D={alpha_n2d:.3f}, N2={alpha_n2:.3f}, E2={alpha_e2:.3f}")

def pd_ssd_bw(disk_gib: float):
    bw_w = min(400.0, max(48.0, 0.48 * disk_gib))
    bw_r = min(800.0, max(120.0, 1.20 * disk_gib))
    return bw_w, bw_r

def build_identifiable_X(t_loc, c_tot, w_mib, r_mib, disk_gib: float, alpha_vm: float) -> np.ndarray:
    t_loc = np.maximum(np.asarray(t_loc, dtype=float), 1e-4)
    c_tot = np.maximum(np.asarray(c_tot, dtype=float), 0.0)
    w_mib = np.maximum(np.asarray(w_mib, dtype=float), 0.0)
    r_mib = np.maximum(np.asarray(r_mib, dtype=float), 0.0)
    p_eff = np.clip(c_tot / t_loc, 1.0, 8.0)
    t_cpu_wall = c_tot / p_eff
    t_wait_loc = np.maximum(0.0, t_loc - t_cpu_wall)
    bw_w_cld, bw_r_cld = pd_ssd_bw(disk_gib)
    dt_w = np.maximum(0.0, w_mib / bw_w_cld - w_mib / bw_w_loc)
    dt_r = np.maximum(0.0, r_mib / bw_r_cld - r_mib / bw_r_loc)
    return np.column_stack([alpha_vm * t_cpu_wall, alpha_vm * t_wait_loc, dt_w, dt_r])

def fit_symmetric_log_l1(X_tr: np.ndarray, y_tr: np.ndarray) -> np.ndarray:
    b0 = np.array([0.95, 0.90, 0.80, 0.80])
    prior = np.array([1.00, 0.90, 0.80, 0.80])
    def obj(b):
        pred = np.maximum(X_tr @ b, 1e-4)
        log_err = np.abs(np.log(pred / np.maximum(y_tr, 1e-4)))
        return float(np.mean(log_err) + 0.015 * np.sum((b - prior) ** 2))
    bounds = [(0.3, 2.5), (0.1, 2.5), (0.05, 4.0), (0.05, 4.0)]
    return minimize(obj, b0, method="L-BFGS-B", bounds=bounds).x

def fold_and_ape_stats(y_true, y_pred):
    yt = np.maximum(np.asarray(y_true, dtype=float), 1e-4)
    yp = np.maximum(np.asarray(y_pred, dtype=float), 1e-4)
    abs_log = np.abs(np.log(yp / yt))
    gmfe = float(np.exp(np.mean(abs_log)))
    mdfe = float(np.exp(np.median(abs_log)))
    ape = np.abs(yp - yt) / yt * 100.0
    return gmfe, mdfe, float(np.median(ape)), float(np.mean(ape))

drv = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_rev2_local_warm_resource_vectors.csv")
drv_w = drv[drv["cache_mode"] == "WARM_INPROC"].copy()
med_rv = drv_w.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(
    t_loc=("elapsed_s", "median"), c_tot=("cpu_total_s", "median"),
    r_mib=("eff_r_mib", "median"), w_mib=("eff_w_mib", "median"), mem_mib=("mem_mib", "max"),
)

dc_n2d = pd.read_csv(EXP / "raw_logs/gcp_rev_phase4_multivm_warm/telemetry_rev_cloud_warm_daemon_N2D_ZB_1.csv")
dc_n2d = dc_n2d[(dc_n2d["profile"] == "UNIFORM_65PCT") & (dc_n2d["cache_mode"] == "WARM_INPROC")]
mc_n2d = dc_n2d.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(y_cld=("elapsed_s", "median"))
m223 = pd.merge(med_rv, mc_n2d, on=["tier_rows", "engine", "spec"], how="inner").reset_index(drop=True)

X_223 = build_identifiable_X(m223["t_loc"], m223["c_tot"], m223["w_mib"], m223["r_mib"], disk_gib=150.0, alpha_vm=alpha_n2d)
y_223 = m223["y_cld"].values

print("\n=== [1/4] DESIGN MATRIX FULL-RANK IDENTIFIABILITY AUDIT (SVD ON <=10M TRAIN SET) ===")
idx_le10 = (m223["tier_rows"] <= 10_000_000).values
X_le10_norm = X_223[idx_le10] / np.maximum(np.linalg.norm(X_223[idx_le10], axis=0), 1e-12)
svals = np.linalg.svd(X_le10_norm, compute_uv=False)
nonzero_cols = (X_223[idx_le10] > 0).sum(axis=0)
print(f"  <=10M Train Rows = {idx_le10.sum()} | Non-zero support [cpu, wait, dtw, dtr] = {nonzero_cols.tolist()}")
print(f"  Normalized Singular Values = {np.round(svals, 4).tolist()} | Rank = {np.linalg.matrix_rank(X_le10_norm)}/4 | Cond = {svals[0]/svals[-1]:.2f}")

m223["pred_raw"] = m223["t_loc"].values
p_scl, p_loso, p_loeo = np.zeros(len(m223)), np.zeros(len(m223)), np.zeros(len(m223))
for tr in sorted(m223["tier_rows"].unique()):
    te = (m223["tier_rows"] == tr).values
    alpha_s = float(np.exp(np.median(np.log(y_223[~te] / np.maximum(m223.loc[~te, "t_loc"].values, 1e-4)))))
    p_scl[te] = alpha_s * m223.loc[te, "t_loc"].values
    b_tr = fit_symmetric_log_l1(X_223[~te], y_223[~te])
    p_loso[te] = np.maximum(X_223[te] @ b_tr, 1e-4)
    print(f"  [LOSO Coefs holding out {tr:>10,}] theta = {np.round(b_tr, 3).tolist()}")

for eng in sorted(m223["engine"].unique()):
    te = (m223["engine"] == eng).values
    b_e = fit_symmetric_log_l1(X_223[~te], y_223[~te])
    p_loeo[te] = np.maximum(X_223[te] @ b_e, 1e-4)

m223["pred_scalar"], m223["pred_loso"], m223["pred_loeo"] = p_scl, p_loso, p_loeo

rng = np.random.default_rng(20261220)
def block_boot_gmfe_ci(df_sub, pred_col, B=5000):
    blocks = [np.abs(np.log(np.maximum(g[pred_col].values, 1e-4) / np.maximum(g["y_cld"].values, 1e-4)))
              for _, g in df_sub.groupby(["tier_rows", "spec"])]
    nb = len(blocks)
    idx = rng.integers(0, nb, size=(B, nb))
    vals = np.array([np.exp(np.concatenate([blocks[k] for k in idx[b]]).mean()) for b in range(B)])
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))

print("\n  Per-Scale Symmetric Fold Error (GMFE / MdFE) & 95% Spec-Block Bootstrap CIs on N2D (n=223):")
tier_rows_out = []
for tr_lbl, sub in [(f"{tr:,}", m223[m223["tier_rows"] == tr]) for tr in sorted(m223["tier_rows"].unique())] + [("POOLED (500K..50M)", m223)]:
    g_raw, md_raw, mdape_raw, mape_raw = fold_and_ape_stats(sub["y_cld"], sub["pred_raw"])
    g_scl, md_scl, mdape_scl, mape_scl = fold_and_ape_stats(sub["y_cld"], sub["pred_scalar"])
    g_los, md_los, mdape_los, mape_los = fold_and_ape_stats(sub["y_cld"], sub["pred_loso"])
    g_loe, md_loe, mdape_loe, mape_loe = fold_and_ape_stats(sub["y_cld"], sub["pred_loeo"])
    lo_r, hi_r = block_boot_gmfe_ci(sub, "pred_raw")
    lo_l, hi_l = block_boot_gmfe_ci(sub, "pred_loso")
    lo_e, hi_e = block_boot_gmfe_ci(sub, "pred_loeo")
    print(
        f"  {tr_lbl:<18} (n={len(sub):>3}) | GMFE: Raw={g_raw:.2f}x [{lo_r:.2f},{hi_r:.2f}] | Scl={g_scl:.2f}x | "
        f"RV-LOSO={g_los:.2f}x [{lo_l:.2f},{hi_l:.2f}] (MdFE={md_los:.2f}x, MdAPE={mdape_los:4.1f}%, MAPE={mape_los:5.1f}%) | "
        f"RV-LOEO={g_loe:.2f}x [{lo_e:.2f},{hi_e:.2f}]"
    )
    tier_rows_out.append({
        "scale": tr_lbl, "n": len(sub),
        "raw_gmfe": g_raw, "raw_gmfe_lo": lo_r, "raw_gmfe_hi": hi_r, "raw_mdfe": md_raw, "raw_mdape": mdape_raw, "raw_mape": mape_raw,
        "scalar_gmfe": g_scl, "scalar_mdfe": md_scl, "scalar_mape": mape_scl,
        "loso_gmfe": g_los, "loso_gmfe_lo": lo_l, "loso_gmfe_hi": hi_l, "loso_mdfe": md_los, "loso_mdape": mdape_los, "loso_mape": mape_los,
        "loeo_gmfe": g_loe, "loeo_gmfe_lo": lo_e, "loeo_gmfe_hi": hi_e, "loeo_mdfe": md_loe, "loeo_mdape": mdape_loe, "loeo_mape": mape_loe,
    })
pd.DataFrame(tier_rows_out).to_csv(OUT / "summary_rev3_c1_identifiable_gmfe_ci.csv", index=False)

print("\n=== [2/4] STRICT SCALE & DISK EXTRAPOLATION: TRAIN <=10M (150G) -> PREDICT 100M CLOUD (500G) ===")
b_le10 = fit_symmetric_log_l1(X_223[idx_le10], y_223[idx_le10])
alpha_scl_le10 = float(np.exp(np.median(np.log(y_223[idx_le10] / np.maximum(m223.loc[idx_le10, "t_loc"].values, 1e-4)))))

loc_ms = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_onprem_multiscale_5engines.csv")
loc_100 = loc_ms[loc_ms["tier_rows"] == 100_000_000].groupby(["engine", "spec"], as_index=False).agg(
    t_loc=("elapsed_s", "median"), c_tot=("cgroup_cpu_s", "median"),
    r_mib=("blk_read_mb", "median"), w_mib=("blk_write_mb", "median"),
)
q_ma = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_onprem_quiesce_mariadb_100m_m2_5reps.csv")
if len(q_ma) > 0:
    loc_100.loc[(loc_100["engine"] == "MARIADB123") & (loc_100["spec"] == "M2_OPT"), "t_loc"] = float(q_ma["elapsed_s"].median())

cld_100 = pd.read_csv(EXP / "raw_logs/gcp_live_3tier_and_100m_5engines/telemetry_gce_100m_5engines_quiesced.csv")
cld_100_m = cld_100.groupby(["engine", "spec"], as_index=False).agg(y_cld=("elapsed_s", "median"))
m100 = pd.merge(loc_100, cld_100_m, on=["engine", "spec"], how="inner").reset_index(drop=True)
m100["tier_rows"] = 100_000_000

X_100_500g = build_identifiable_X(m100["t_loc"], m100["c_tot"], m100["w_mib"], m100["r_mib"], disk_gib=500.0, alpha_vm=alpha_n2d)
X_100_150g = build_identifiable_X(m100["t_loc"], m100["c_tot"], m100["w_mib"], m100["r_mib"], disk_gib=150.0, alpha_vm=alpha_n2d)
m100["pred_raw"] = m100["t_loc"].values
m100["pred_scalar_le10"] = alpha_scl_le10 * m100["t_loc"].values
m100["pred_rv_wrong150g"] = np.maximum(X_100_150g @ b_le10, 1e-4)
m100["pred_rv_le10_500g"] = np.maximum(X_100_500g @ b_le10, 1e-4)

for lbl, col in [
    ("Uncalibrated Local 100M", "pred_raw"),
    ("Scalar-Fit (<=10M) -> 100M", "pred_scalar_le10"),
    ("Physics RV (<=10M) w/ WRONG 150G disk", "pred_rv_wrong150g"),
    ("Physics RV (<=10M) w/ TRUE 500G disk", "pred_rv_le10_500g"),
]:
    gf, mf, mdp, mp = fold_and_ape_stats(m100["y_cld"], m100[col])
    lo, hi = block_boot_gmfe_ci(m100, col)
    rho, _ = spearmanr(m100[col], m100["y_cld"])
    print(f"  [100M n={len(m100)}] {lbl:<38}: GMFE={gf:.2f}x [{lo:.2f},{hi:.2f}] | MdFE={mf:.2f}x | MdAPE={mdp:5.1f}% | MAPE={mp:5.1f}% | rho={rho:.3f}")

opt_specs = ["M1_OPT", "M2_OPT", "M3_OPT", "M4_OPT", "M5_OPT", "M6_OPT", "M7_OPT"]
p_sum = m100[m100["spec"].isin(opt_specs)].groupby("engine", as_index=False).agg(
    true_100m_sum_s=("y_cld", "sum"), raw_loc_sum_s=("pred_raw", "sum"), pred_rv_le10_sum_s=("pred_rv_le10_500g", "sum"),
).sort_values("true_100m_sum_s")
p_sum["raw_fold"] = np.exp(np.abs(np.log(p_sum["raw_loc_sum_s"] / p_sum["true_100m_sum_s"])))
p_sum["rv_fold"] = np.exp(np.abs(np.log(p_sum["pred_rv_le10_sum_s"] / p_sum["true_100m_sum_s"])))
print("\n  100M 7-Module Pipeline Sum Extrapolation (Trained ONLY on <=10M rows!):")
print(p_sum.round(2).to_string(index=False))
p_sum.to_csv(OUT / "summary_rev3_c2_100m_pipeline_extrapolation.csv", index=False)

print("\n=== [3/4] LEAVE-ONE-VM-FAMILY-OUT (LOVMO: E2 vs N2 vs N2D) ===")
dc_n2 = pd.read_csv(EXP / "raw_logs/gcp_rev_phase4_multivm_warm/telemetry_rev_cloud_warm_daemon_N2_ZB_1.csv")
dc_n2 = dc_n2[(dc_n2["profile"] == "UNIFORM_65PCT") & (dc_n2["cache_mode"] == "WARM_INPROC")]
mc_n2 = dc_n2.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(y_cld=("elapsed_s", "median"))
m_n2 = pd.merge(med_rv, mc_n2, on=["tier_rows", "engine", "spec"], how="inner").reset_index(drop=True)
b_all_n2d = fit_symmetric_log_l1(X_223, y_223)
X_n2_120g = build_identifiable_X(m_n2["t_loc"], m_n2["c_tot"], m_n2["w_mib"], m_n2["r_mib"], disk_gib=120.0, alpha_vm=alpha_n2)
m_n2["pred_lovmo_from_n2d"] = np.maximum(X_n2_120g @ b_all_n2d, 1e-4)
gf_n2_raw, mf_n2_raw, mdp_n2_raw, mp_n2_raw = fold_and_ape_stats(m_n2["y_cld"], m_n2["t_loc"])
gf_n2_lov, mf_n2_lov, mdp_n2_lov, mp_n2_lov = fold_and_ape_stats(m_n2["y_cld"], m_n2["pred_lovmo_from_n2d"])
print(f"  [LOVMO Warm 500K..50M: Fit N2D(150G) -> Predict Intel N2(120G), n={len(m_n2)}] Raw GMFE={gf_n2_raw:.2f}x (MAPE={mp_n2_raw:.1f}%) -> LOVMO GMFE={gf_n2_lov:.2f}x (MdFE={mf_n2_lov:.2f}x, MdAPE={mdp_n2_lov:.1f}%, MAPE={mp_n2_lov:.1f}%)")

cb_files = sorted((EXP / "raw_logs/gcp_rev_phase4_multivm_warm").glob("telemetry_rev_cloud_clickbench10m_n10_*.csv"))
if cb_files:
    dcb = pd.concat([pd.read_csv(f) for f in cb_files], ignore_index=True)
    dcb["fam"] = dcb["vm_tag"].apply(lambda s: "N2D" if s.startswith("N2D") else ("N2" if s.startswith("N2") else "E2"))
    cb_q = dcb[dcb["query_id"] != "CB_LOAD_10M"].groupby(["fam", "engine", "query_id"], as_index=False)["elapsed_s"].median()
    piv_cb = cb_q.pivot_table(index=["engine", "query_id"], columns="fam", values="elapsed_s").dropna()
    pred_e2_probe = piv_cb["N2D"] * (alpha_e2 / alpha_n2d)
    gf_e2, mf_e2, mdp_e2, mp_e2 = fold_and_ape_stats(piv_cb["E2"].values, pred_e2_probe.values)
    vm_pick_acc = (((pred_e2_probe * 0.320804) < (piv_cb["N2D"] * 0.403744)) == ((piv_cb["E2"] * 0.320804) < (piv_cb["N2D"] * 0.403744))).mean() * 100.0
    print(f"  [LOVMO ClickBench-10M: N2D -> Dynamic E2 via Probe Ratio {alpha_e2/alpha_n2d:.3f}x, n={len(piv_cb)}] GMFE={gf_e2:.2f}x | MdAPE={mdp_e2:.1f}% | E2-vs-N2D Cost-Winner Acc={vm_pick_acc:.1f}%")

print("\n=== [4/4] NEAR-TIE (<2x & <3x) PAIRWISE CONCORDANCE & BASE-vs-OPT CROSSOVER ACCURACY ===")
for max_ratio in (2.0, 3.0, 1e9):
    conc_raw, conc_loso, n_pairs = 0, 0, 0
    for (_, _), gs in m223[m223["tier_rows"] >= 10_000_000].groupby(["tier_rows", "spec"]):
        yv, pr, pl = gs["y_cld"].values, gs["pred_raw"].values, gs["pred_loso"].values
        for i in range(len(yv)):
            for j in range(i + 1, len(yv)):
                ratio = max(yv[i], yv[j]) / max(min(yv[i], yv[j]), 1e-6)
                if 1.01 < ratio <= max_ratio:
                    n_pairs += 1
                    conc_raw += int((yv[i] - yv[j]) * (pr[i] - pr[j]) > 0)
                    conc_loso += int((yv[i] - yv[j]) * (pl[i] - pl[j]) > 0)
    lbl_r = f"Near-Tie <={max_ratio:.0f}x" if max_ratio < 100 else "All Pairs"
    print(f"  [10M..50M {lbl_r:<14} | pairs={n_pairs:>3}] Concordance: Raw={conc_raw/max(n_pairs,1)*100:5.1f}% -> RV-LOSO={conc_loso/max(n_pairs,1)*100:5.1f}%")

b_rows = m223[m223["spec"].str.endswith("_BASE")].assign(mod=lambda d: d["spec"].str.replace("_BASE", "", regex=False))
o_rows = m223[m223["spec"].str.endswith("_OPT")].assign(mod=lambda d: d["spec"].str.replace("_OPT", "", regex=False))
bo = pd.merge(b_rows, o_rows, on=["tier_rows", "engine", "mod"], suffixes=("_base", "_opt"))
true_win = bo["y_cld_opt"] < bo["y_cld_base"]
raw_win  = bo["pred_raw_opt"] < bo["pred_raw_base"]
loso_win = bo["pred_loso_opt"] < bo["pred_loso_base"]
reg_bo_raw = np.mean((np.where(raw_win, bo["y_cld_opt"], bo["y_cld_base"]) - np.minimum(bo["y_cld_opt"], bo["y_cld_base"])) / np.minimum(bo["y_cld_opt"], bo["y_cld_base"])) * 100.0
reg_bo_los = np.mean((np.where(loso_win, bo["y_cld_opt"], bo["y_cld_base"]) - np.minimum(bo["y_cld_opt"], bo["y_cld_base"])) / np.minimum(bo["y_cld_opt"], bo["y_cld_base"])) * 100.0
print(f"  [Within-Engine BASE-vs-OPT Pairs n={len(bo)}] Direction Acc: Raw={(true_win==raw_win).mean()*100:.1f}% -> RV-LOSO={(true_win==loso_win).mean()*100:.1f}% | Regret: Raw={reg_bo_raw:.2f}% -> RV-LOSO={reg_bo_los:.2f}%")
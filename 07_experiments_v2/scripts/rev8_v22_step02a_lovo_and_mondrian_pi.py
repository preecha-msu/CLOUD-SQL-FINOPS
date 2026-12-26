import hashlib, json, math, re, warnings
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import beta as beta_dist, spearmanr

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "07_experiments_v2"
OUT8 = EXP / "synthesis_rev8_v22"
OUT8.mkdir(parents=True, exist_ok=True)

def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

def save_verified_csv(df: pd.DataFrame, name: str) -> Path:
    p = OUT8 / name
    df.to_csv(p, index=False, lineterminator="\n")
    Path(str(p) + ".sha256").write_text(f"{sha256_file(p)}  {p.name}\n", encoding="utf-8")
    return p

def clopper_pearson_ci95(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    lo = 0.0 if k <= 0 else float(beta_dist.ppf(alpha / 2.0, k, n - k + 1))
    hi = 1.0 if k >= n else float(beta_dist.ppf(1.0 - alpha / 2.0, k + 1, n - k))
    return round(100.0 * lo, 1), round(100.0 * hi, 1)

print("==============================================================================")
print(" [TASK 2.1] CLOUD-SQL-FINOPS: LOVO/LOFO INDEPENDENCE & 105-BLOCK LMM AUDIT")
print("==============================================================================")
cb_dir = EXP / "raw_logs/gcp_rev_phase4_multivm_warm"
vm_tariffs = {
    "E2_ZB_1": ("100G pd-balanced", 0.3208), "E2_ZC_1": ("100G pd-balanced", 0.3208),
    "N2_ZB_1": ("120G pd-ssd", 0.4764),      "N2_ZC_1": ("120G pd-ssd", 0.4764),
    "N2D_ZB_1": ("150G pd-ssd", 0.4240),     "N2D_ZB_2": ("150G pd-ssd", 0.4240),
    "N2D_ZC_1": ("150G pd-ssd", 0.4240),
}
manifests = {}
for mf in sorted(cb_dir.glob("vm_hardware_manifest_*.json")):
    obj = json.loads(mf.read_text("utf-8", errors="replace"))
    vtag = obj["vm_tag"]
    mhz_m = re.search(r"CPU MHz:\s*([0-9.]+)", obj.get("lscpu", ""))
    manifests[vtag] = {
        "machine_type": obj["machine_type"],
        "zone": obj["zone"],
        "cpu_model": obj["cpu_model"],
        "cpu_mhz": float(mhz_m.group(1)) if mhz_m else np.nan,
    }

e2_spawn_df = pd.read_csv(EXP / "raw_logs/gcp_rev2_controlled_campaigns/telemetry_rev2_cloud_e2_5spawn_cpu_heterogeneity.csv")
n2d_pb = pd.read_csv(EXP / "raw_logs/gcp_rev2_controlled_campaigns/telemetry_rev2_cloud_hw_microprobe_N2D_ZB_M4CTL.csv")
n2d_pc = pd.read_csv(EXP / "raw_logs/gcp_rev2_controlled_campaigns/telemetry_rev2_cloud_hw_microprobe_N2D_ZC_TPCH10.csv")
sha_e2_med = float(e2_spawn_df["cpu1_sha256_kops_s"].median())
sha_n2d_med = float(pd.concat([n2d_pb, n2d_pc])["cpu1_sha256_kops_s"].median())
print(f"  Non-SQL SHA-256 microprobe medians: N2D={sha_n2d_med:.2f} kops/s, E2(5-spawn)={sha_e2_med:.2f} kops/s (ratio={sha_n2d_med/sha_e2_med:.4f})")

cb_frames = []
for cf in sorted(cb_dir.glob("telemetry_rev_cloud_clickbench10m_n10_*.csv")):
    vkey = cf.stem.replace("telemetry_rev_cloud_clickbench10m_n10_", "")
    d = pd.read_csv(cf)
    st_sku, rate_h = vm_tariffs[vkey]
    d["vm_id"] = vkey
    d["vm_family"] = vkey.split("_")[0]
    d["zone"] = manifests[vkey]["zone"]
    d["machine_type"] = manifests[vkey]["machine_type"]
    d["cpu_model"] = manifests[vkey]["cpu_model"]
    d["storage_sku"] = st_sku
    d["rate_usd_h"] = rate_h
    cb_frames.append(d)

df_cb_raw = pd.concat(cb_frames, ignore_index=True)
assert len(df_cb_raw) == 1050
cb_cells = df_cb_raw.groupby(
    ["vm_id", "vm_family", "zone", "machine_type", "cpu_model", "storage_sku", "rate_usd_h", "engine", "query_id"],
    as_index=False
).agg(med_s=("elapsed_s", "median"), load_med_s=("load_s", "median"), n_reps=("elapsed_s", "count"))
assert len(cb_cells) == 105

lovo_rows = []
for held_vm in sorted(cb_cells["vm_id"].unique()):
    tr = cb_cells[cb_cells["vm_id"] != held_vm].copy()
    te = cb_cells[cb_cells["vm_id"] == held_vm].copy()
    n2d_ref = tr[tr["vm_family"] == "N2D"].groupby(["engine", "query_id"])["med_s"].median().rename("n2d_ref")
    tj = tr.merge(n2d_ref, on=["engine", "query_id"], how="inner")
    fam_scale = (tj["med_s"] / np.maximum(tj["n2d_ref"], 1e-6)).groupby(tj["vm_family"]).median().to_dict()
    fam_scale["N2D"] = 1.00

    tr["norm_s"] = tr["med_s"] / tr["vm_family"].map(fam_scale)
    ref_map = tr.groupby(["engine", "query_id"])["norm_s"].median().to_dict()
    preds = np.array([ref_map[(r["engine"], r["query_id"])] * fam_scale[r["vm_family"]] for _, r in te.iterrows()])

    oof_scores = []
    for iv in sorted(tr["vm_id"].unique()):
        itr = tr[tr["vm_id"] != iv].copy()
        iva = tr[tr["vm_id"] == iv].copy()
        iref = itr[itr["vm_family"] == "N2D"].groupby(["engine", "query_id"])["med_s"].median().rename("nr")
        ij = itr.merge(iref, on=["engine", "query_id"], how="inner")
        isc = (ij["med_s"] / np.maximum(ij["nr"], 1e-6)).groupby(ij["vm_family"]).median().to_dict()
        isc["N2D"] = 1.0
        itr["ns"] = itr["med_s"] / itr["vm_family"].map(isc)
        irm = itr.groupby(["engine", "query_id"])["ns"].median().to_dict()
        for _, rv in iva.iterrows():
            ph = irm[(rv["engine"], rv["query_id"])] * isc.get(rv["vm_family"], 1.0)
            oof_scores.append(abs(math.log(max(float(rv["med_s"]), 1e-6) / max(ph, 1e-6))))
    n_oof = len(oof_scores)
    q90 = float(np.quantile(oof_scores, min(1.0, math.ceil((n_oof + 1) * 0.90) / n_oof)))
    lo90, hi90 = preds * np.exp(-q90), preds * np.exp(+q90)
    yt = te["med_s"].values
    k_cov = int(np.sum((yt >= lo90) & (yt <= hi90)))
    ci_lo, ci_hi = clopper_pearson_ci95(k_cov, len(te))
    ape = 100.0 * np.abs(preds - yt) / yt
    te["c_true"] = 1000.0 * (te["rate_usd_h"] / 3600.0) * yt
    te["c_pred"] = 1000.0 * (te["rate_usd_h"] / 3600.0) * preds
    regs = [100.0 * (gq.loc[gq["c_pred"].idxmin(), "c_true"] - gq["c_true"].min()) / gq["c_true"].min() for _, gq in te.groupby("query_id")]

    lovo_rows.append({
        "Transfer_Mode": "Mode1_ZeroShot_InFold_LOVO",
        "HeldOut_Unit": held_vm,
        "Machine_Type": te["machine_type"].iloc[0],
        "Zone": te["zone"].iloc[0],
        "CPU_Model": te["cpu_model"].iloc[0],
        "Train_Cells_Runs": f"{len(tr)} ({int(tr['n_reps'].sum())})",
        "Test_Cells_Runs": f"{len(te)} ({int(te['n_reps'].sum())})",
        "Scale_Factor_Source": f"In-fold non-target VMs ({fam_scale[te['vm_family'].iloc[0]]:.4f})",
        "MAPE%": round(float(np.mean(ape)), 2),
        "MdAPE%": round(float(np.median(ape)), 2),
        "Spearman_rho": round(float(spearmanr(yt, preds)[0]), 4),
        "Cost_Regret%": round(float(np.mean(regs)), 2),
        "PI90_k_of_n": f"{k_cov}/{len(te)}",
        "PI90_Cov%": round(100.0 * k_cov / len(te), 1),
        "PI90_ClopperPearson95%": f"[{ci_lo:.1f}%, {ci_hi:.1f}%]",
    })

for held_fam in ["E2", "N2", "N2D"]:
    tr = cb_cells[cb_cells["vm_family"] != held_fam].copy()
    te = cb_cells[cb_cells["vm_family"] == held_fam].copy()
    base_ref = tr.groupby(["engine", "query_id"])["med_s"].median().to_dict()
    base_load_ref = tr.groupby("engine")["load_med_s"].median()

    p_uncal = np.array([base_ref[(r["engine"], r["query_id"])] for _, r in te.iterrows()])
    ape_u = 100.0 * np.abs(p_uncal - te["med_s"].values) / te["med_s"].values
    te["c_true"] = 1000.0 * (te["rate_usd_h"] / 3600.0) * te["med_s"].values
    te["c_pu"] = 1000.0 * (te["rate_usd_h"] / 3600.0) * p_uncal
    reg_u = [100.0 * (gq.loc[gq["c_pu"].idxmin(), "c_true"] - gq["c_true"].min()) / gq["c_true"].min() for _, gq in te.groupby(["vm_id", "query_id"])]
    lovo_rows.append({
        "Transfer_Mode": "Mode2_ZeroShot_Uncalibrated_LOFO",
        "HeldOut_Unit": f"All {held_fam} VMs ({te['vm_id'].nunique()} VMs)",
        "Machine_Type": te["machine_type"].iloc[0],
        "Zone": "asia-southeast1-b & c",
        "CPU_Model": te["cpu_model"].iloc[0],
        "Train_Cells_Runs": f"{len(tr)} ({int(tr['n_reps'].sum())})",
        "Test_Cells_Runs": f"{len(te)} ({int(te['n_reps'].sum())})",
        "Scale_Factor_Source": "None (alpha=1.0, 0 target-family data)",
        "MAPE%": round(float(np.mean(ape_u)), 2),
        "MdAPE%": round(float(np.median(ape_u)), 2),
        "Spearman_rho": round(float(spearmanr(te["med_s"].values, p_uncal)[0]), 4),
        "Cost_Regret%": round(float(np.mean(reg_u)), 2),
        "PI90_k_of_n": "N/A", "PI90_Cov%": np.nan, "PI90_ClopperPearson95%": "N/A",
    })

    p_cal = []
    for _, r in te.iterrows():
        vm_sub = te[te["vm_id"] == r["vm_id"]].groupby("engine")["load_med_s"].median()
        alpha_ing = float(np.median(vm_sub / np.maximum(base_load_ref, 1e-4)))
        p_cal.append(base_ref[(r["engine"], r["query_id"])] * alpha_ing)
    p_cal = np.array(p_cal)
    ape_c = 100.0 * np.abs(p_cal - te["med_s"].values) / te["med_s"].values
    te["c_pc"] = 1000.0 * (te["rate_usd_h"] / 3600.0) * p_cal
    reg_c = [100.0 * (gq.loc[gq["c_pc"].idxmin(), "c_true"] - gq["c_true"].min()) / gq["c_true"].min() for _, gq in te.groupby(["vm_id", "query_id"])]
    lovo_rows.append({
        "Transfer_Mode": "Mode3_CalibrationAssisted_Ingest_LOFO",
        "HeldOut_Unit": f"All {held_fam} VMs ({te['vm_id'].nunique()} VMs)",
        "Machine_Type": te["machine_type"].iloc[0],
        "Zone": "asia-southeast1-b & c",
        "CPU_Model": te["cpu_model"].iloc[0],
        "Train_Cells_Runs": f"{len(tr)} ({int(tr['n_reps'].sum())})",
        "Test_Cells_Runs": f"{len(te)} ({int(te['n_reps'].sum())})",
        "Scale_Factor_Source": "1-table non-query bulk load_s anchor (Calibration-Assisted)",
        "MAPE%": round(float(np.mean(ape_c)), 2),
        "MdAPE%": round(float(np.median(ape_c)), 2),
        "Spearman_rho": round(float(spearmanr(te["med_s"].values, p_cal)[0]), 4),
        "Cost_Regret%": round(float(np.mean(reg_c)), 2),
        "PI90_k_of_n": "N/A", "PI90_Cov%": np.nan, "PI90_ClopperPearson95%": "N/A",
    })

df_lovo_v22 = pd.DataFrame(lovo_rows)
save_verified_csv(df_lovo_v22, "v22_lovo_independence_and_lofo_audit.csv")
print(df_lovo_v22[["Transfer_Mode", "HeldOut_Unit", "Train_Cells_Runs", "Test_Cells_Runs", "MAPE%", "MdAPE%", "Cost_Regret%", "PI90_k_of_n", "PI90_Cov%", "PI90_ClopperPearson95%"]].to_string(index=False))

print("\n==============================================================================")
print(" [TASK 2.2] REGIME-CONDITIONAL (MONDRIAN) vs GLOBAL OOF CONFORMAL 90% PIs")
print("==============================================================================")
pr_loc = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_rev2_hw_microprobe_local.csv").median(numeric_only=True)
pr_cld150 = pd.read_csv(EXP / "raw_logs/gcp_rev2_controlled_campaigns/telemetry_rev2_cloud_hw_microprobe_N2D_ZB_M4CTL.csv").median(numeric_only=True)
bw_w_loc, bw_r_loc = float(pr_loc["seq_write_mib_s"]), float(pr_loc["seq_read_mib_s"])
bw_w_cld150, bw_r_cld150 = min(float(pr_cld150["seq_write_mib_s"]), 0.48 * 150.0), min(float(pr_cld150["seq_read_mib_s"]), 1.20 * 150.0)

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

def classify_local_regime(row) -> str:
    t_loc = max(float(row["loc_warm_s"]), 1e-4)
    p_eff = min(8.0, max(1.0, float(row["cpu_total_s"]) / t_loc))
    cpu_util = min(1.0, (float(row["cpu_total_s"]) / p_eff) / t_loc)
    mem_m, io_w = float(row["mem_mib"]), float(row["eff_w_mib"])
    io_tot = float(row["eff_r_mib"]) + io_w
    if (mem_m >= 9500.0 and io_w >= 250.0) or io_w >= 1500.0:
        return "1. Spill-Heavy"
    if io_tot >= 300.0:
        return "2. I/O-Bound"
    if mem_m >= 4000.0:
        return "3. Memory-Bound"
    if cpu_util >= 0.75 and io_tot < 50.0:
        return "4. CPU-Bound"
    return "5. Mixed Workload"

n2d["Regime"] = n2d.apply(classify_local_regime, axis=1)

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

yh_phys = np.zeros(len(n2d))
lo_glob, hi_glob = np.zeros(len(n2d)), np.zeros(len(n2d))
lo_mond, hi_mond = np.zeros(len(n2d)), np.zeros(len(n2d))

for sc_val in sorted(n2d["tier_rows"].unique()):
    te_m = (n2d["tier_rows"] == sc_val).values
    tr_df, te_df = n2d[~te_m].reset_index(drop=True), n2d[te_m].reset_index(drop=True)
    X_tr, y_tr, X_te = build_physics_X(tr_df), tr_df["cld_warm_s"].values, build_physics_X(te_df)

    oof_p = np.zeros(len(tr_df))
    for in_sc in sorted(tr_df["tier_rows"].unique()):
        im = (tr_df["tier_rows"] == in_sc).values
        oof_p[im] = np.maximum(X_tr[im] @ fit_physics_huber(X_tr[~im], y_tr[~im]), 1e-4)

    oof_rat = y_tr / oof_p
    n_o = len(oof_rat)
    qg_lo = float(np.quantile(oof_rat, max(0.0, 0.05 * (n_o - 1) / n_o)))
    qg_hi = float(np.quantile(oof_rat, min(1.0, 1.0 - 0.05 * (n_o - 1) / n_o)))

    oof_log_s = np.abs(np.log(np.maximum(y_tr, 1e-4) / oof_p))
    q_glob_sym = float(np.quantile(oof_log_s, min(1.0, math.ceil((n_o + 1) * 0.90) / n_o)))
    mond_q = {}
    for rg in tr_df["Regime"].unique():
        s_g = oof_log_s[(tr_df["Regime"] == rg).values]
        ng = len(s_g)
        mond_q[rg] = max(float(np.quantile(s_g, min(1.0, math.ceil((ng + 1) * 0.90) / ng))), q_glob_sym)

    p_te = np.maximum(X_te @ fit_physics_huber(X_tr, y_tr), 1e-4)
    yh_phys[te_m] = p_te
    lo_glob[te_m], hi_glob[te_m] = p_te * qg_lo, p_te * qg_hi
    q_vec = np.array([mond_q.get(rg, q_glob_sym) for rg in te_df["Regime"]])
    lo_mond[te_m], hi_mond[te_m] = p_te * np.exp(-q_vec), p_te * np.exp(+q_vec)

pi_rows = []
for rg_lbl, g_idx in list(n2d.groupby("Regime").groups.items()) + [("ALL 223 CANONICAL CELLS", n2d.index)]:
    yt, yh = n2d.loc[g_idx, "cld_warm_s"].values, yh_phys[g_idx]
    kg = int(np.sum((yt >= lo_glob[g_idx]) & (yt <= hi_glob[g_idx])))
    km = int(np.sum((yt >= lo_mond[g_idx]) & (yt <= hi_mond[g_idx])))
    ng = len(yt)
    cpg_lo, cpg_hi = clopper_pearson_ci95(kg, ng)
    cpm_lo, cpm_hi = clopper_pearson_ci95(km, ng)
    ape = 100.0 * np.abs(yh - yt) / yt
    pi_rows.append({
        "Bottleneck_Regime": rg_lbl, "n_Cells": ng,
        "LOSO_MAPE%": round(float(np.mean(ape)), 1), "LOSO_MdAPE%": round(float(np.median(ape)), 1),
        "Global_OOF_k_n": f"{kg}/{ng}", "Global_OOF_Cov%": round(100.0 * kg / ng, 1),
        "Global_95CI": f"[{cpg_lo:.1f}%, {cpg_hi:.1f}%]",
        "Mondrian_OOF_k_n": f"{km}/{ng}", "Mondrian_OOF_Cov%": round(100.0 * km / ng, 1),
        "Mondrian_95CI": f"[{cpm_lo:.1f}%, {cpm_hi:.1f}%]",
        "Mondrian_MedHalfWidth%": round(float(np.median(0.5 * (hi_mond[g_idx] - lo_mond[g_idx]) / yh) * 100.0), 1),
    })

df_pi_v22 = pd.DataFrame(pi_rows)
save_verified_csv(df_pi_v22, "v22_regime_conditional_conformal_pi.csv")
print(df_pi_v22.to_string(index=False))

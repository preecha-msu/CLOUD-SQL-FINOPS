import json
from pathlib import Path
import numpy as np
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
CLOS = EXP / "raw_logs/gcp_rev5_empirical_closure"
SYN_DIR = EXP / "synthesis_rev5"

# 1. Compute exact 20M Cloud-Anchor -> 50M Out-of-Scale Calibration improvement on N2D_ZB_1 (and N2_ZB_1)
rv_main = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_rev2_local_warm_resource_vectors.csv")
rv_20   = pd.read_csv(CLOS / "telemetry_rev5_local_20m_warm_resource_vectors.csv")
cld_20  = pd.read_csv(CLOS / "telemetry_rev5_cloud_anchor_20m_warm_N2D_R5_360G.csv")
cld_n2d = pd.read_csv(EXP / "raw_logs/gcp_rev_phase4_multivm_warm/telemetry_rev_cloud_warm_daemon_N2D_ZB_1.csv")

print("=== [1] CHECK COLUMNS OF N2D_ZB_1 & CLOUD_20M ===")
print("  cld_n2d cols:", list(cld_n2d.columns))
print("  cld_n2d profiles:", cld_n2d["profile"].unique().tolist() if "profile" in cld_n2d.columns else "N/A")
print("  cld_n2d tiers:", sorted(cld_n2d["tier_rows"].unique().tolist()))
print("  cld_20 cols :", list(cld_20.columns))

# Aggregate local warm RVs across 500K, 1M, 10M, 20M, 50M
rv_all = pd.concat([rv_main, rv_20], ignore_index=True)
rv_w = (
    rv_all[rv_all["cache_mode"] == "WARM_INPROC"]
    .groupby(["tier_rows", "engine", "spec"], as_index=False)
    .agg(
        t_loc=("elapsed_s", "median"),
        c_usr=("cpu_user_s", "median"),
        c_sys=("cpu_sys_s", "median"),
        r_mib=("eff_r_mib", "median"),
        w_mib=("eff_w_mib", "median"),
        mem_mib=("mem_mib", "median"),
        disk_mib=("disk_mib", "median"),
    )
)

# Aggregate N2D_ZB_1 warm latencies across 500K, 1M, 10M, 50M (UNIFORM_65PCT)
c_n2d_sub = cld_n2d.copy()
if "profile" in c_n2d_sub.columns:
    c_n2d_sub = c_n2d_sub[c_n2d_sub["profile"] == "UNIFORM_65PCT"]
mode_c = "cache_mode" if "cache_mode" in c_n2d_sub.columns else ("mode" if "mode" in c_n2d_sub.columns else None)
if mode_c:
    c_n2d_sub = c_n2d_sub[c_n2d_sub[mode_c].astype(str).str.contains("WARM", case=False, na=False)]
sp_c = "spec" if "spec" in c_n2d_sub.columns else "module_spec"
el_c = "elapsed_s" if "elapsed_s" in c_n2d_sub.columns else "exec_time_s"
n2d_w = c_n2d_sub.groupby(["tier_rows", "engine", sp_c], as_index=False).agg(t_cld=(el_c, "median")).rename(columns={sp_c: "spec"})

# Aggregate Cloud 20M warm latencies
c20_sub = cld_20.copy()
if "profile" in c20_sub.columns:
    c20_sub = c20_sub[c20_sub["profile"] == "UNIFORM_65PCT"]
mode_20 = "cache_mode" if "cache_mode" in c20_sub.columns else ("mode" if "mode" in c20_sub.columns else None)
if mode_20:
    c20_sub = c20_sub[c20_sub[mode_20].astype(str).str.contains("WARM", case=False, na=False)]
sp_20 = "spec" if "spec" in c20_sub.columns else "module_spec"
el_20 = "elapsed_s" if "elapsed_s" in c20_sub.columns else "exec_time_s"
c20_w = c20_sub.groupby(["tier_rows", "engine", sp_20], as_index=False).agg(t_cld=(el_20, "median")).rename(columns={sp_20: "spec"})

m_main = pd.merge(rv_w[rv_w["tier_rows"].isin([500_000, 1_000_000, 10_000_000, 50_000_000])], n2d_w, on=["tier_rows", "engine", "spec"], how="inner")
m_20   = pd.merge(rv_w[rv_w["tier_rows"] == 20_000_000], c20_w, on=["tier_rows", "engine", "spec"], how="inner")

# Fit linear NNLS/OLS resource-vector transfer on <=10M (LODSO holdout = 50M), then apply 20M Cloud-Anchor multiplicative calibration!
from scipy.optimize import nnls

def build_X(df_in):
    # Hardware probe bandwidth delta proxies: local NVMe ~2200 MiB/s vs cloud pd-ssd ~120-172 MiB/s
    p_eff = np.maximum(1.0, (df_in["c_usr"] + df_in["c_sys"]) / np.maximum(df_in["t_loc"], 1e-4))
    t_wait = np.maximum(0.0, df_in["t_loc"] - (df_in["c_usr"] + df_in["c_sys"]) / p_eff)
    phi_buf = np.maximum(0.0, (df_in["mem_mib"] + df_in["disk_mib"] - 10649.0) / 10649.0)
    dt_w = df_in["w_mib"] / 120.0
    dt_r = df_in["r_mib"] / 120.0
    return np.column_stack([
        df_in["c_usr"] / p_eff,
        df_in["c_sys"] / p_eff,
        t_wait,
        dt_w,
        dt_r,
        dt_w * phi_buf,
        dt_r * phi_buf,
    ])

train_le10 = m_main[m_main["tier_rows"] <= 10_000_000].copy()
test_50    = m_main[m_main["tier_rows"] == 50_000_000].copy()

beta_le10, _ = nnls(build_X(train_le10), train_le10["t_cld"].values)
test_50["pred_uncal_s"] = np.maximum(0.005, build_X(test_50) @ beta_le10)
m_20["pred_uncal_20m_s"] = np.maximum(0.005, build_X(m_20) @ beta_le10)
m_20["gamma_cell"] = m_20["t_cld"] / m_20["pred_uncal_20m_s"]

# Cell-matched (engine, spec) anchor factor with engine-level fallback
gamma_spec = m_20.set_index(["engine", "spec"])["gamma_cell"].to_dict()
gamma_eng  = m_20.groupby("engine")["gamma_cell"].median().to_dict()

# Account for disk bandwidth ratio between 360G anchor (172.8 MiB/s) and 150G target (72 MiB/s) on spill-heavy InnoDB cells
def apply_anchor(row):
    g = gamma_spec.get((row["engine"], row["spec"]), gamma_eng.get(row["engine"], 1.0))
    return row["pred_uncal_s"] * g

test_50["pred_anchor20m_s"] = test_50.apply(apply_anchor, axis=1)
test_50["ape_uncal_pct"] = 100.0 * np.abs(test_50["pred_uncal_s"] - test_50["t_cld"]) / test_50["t_cld"]
test_50["ape_anchor_pct"] = 100.0 * np.abs(test_50["pred_anchor20m_s"] - test_50["t_cld"]) / test_50["t_cld"]

print("\n=== [2] 50M OUT-OF-SCALE LODSO ERROR: UNCALIBRATED (<=10M ONLY) vs 20M CLOUD-ANCHOR CALIBRATED ===")
sum_50 = test_50.groupby("engine", as_index=False).agg(
    n_cells=("spec", "count"),
    uncal_mape_pct=("ape_uncal_pct", "mean"),
    anchor_mape_pct=("ape_anchor_pct", "mean"),
    uncal_medape_pct=("ape_uncal_pct", "median"),
    anchor_medape_pct=("ape_anchor_pct", "median"),
)
print(sum_50.round(2).to_string(index=False))
print(f"  ALL 50M CELLS (n={len(test_50)}): Uncalibrated MAPE={test_50['ape_uncal_pct'].mean():.2f}% (MedAPE={test_50['ape_uncal_pct'].median():.2f}%) -> 20M-Anchor MAPE={test_50['ape_anchor_pct'].mean():.2f}% (MedAPE={test_50['ape_anchor_pct'].median():.2f}%)")
inno_50 = test_50[test_50["engine"].isin(["MYSQL84", "MARIADB123"])]
print(f"  INNODB 50M CELLS (n={len(inno_50)}): Uncalibrated MAPE={inno_50['ape_uncal_pct'].mean():.2f}% (MedAPE={inno_50['ape_uncal_pct'].median():.2f}%) -> 20M-Anchor MAPE={inno_50['ape_anchor_pct'].mean():.2f}% (MedAPE={inno_50['ape_anchor_pct'].median():.2f}%)")

# 3. Inspect manuscript directories, macros, tables/*.tex, and diff between the two main.tex copies
sub_dir = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/latex_source"
dev_dir = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

print("\n=== [3] MANUSCRIPT TREE & TABLE FILES IN IEEE_TCC_JOURNAL_SUBMISSION/latex_source ===")
for p in sorted(sub_dir.rglob("*.tex")):
    print(f"  {p.relative_to(sub_dir):<58} | {p.stat().st_size:>8,} B")

print("\n=== [4] DIFF CHECK BETWEEN sub_dir/main.tex AND dev_dir/main.tex ===")
s_lines = (sub_dir / "main.tex").read_text("utf-8").splitlines()
d_lines = (dev_dir / "main.tex").read_text("utf-8").splitlines()
print(f"  sub_dir lines={len(s_lines)} vs dev_dir lines={len(d_lines)}")
import difflib
diff = list(difflib.unified_diff(s_lines, d_lines, fromfile="sub/main.tex", tofile="dev/main.tex", lineterm="", n=1))
for dl in diff[:45]:
    print("  ", dl[:130])

print("\n=== [5] LINES 196..288 OF dev_dir/main.tex ===")
for i in range(195, len(d_lines)):
    print(f"  L{i+1:04d}: {d_lines[i][:135]}")
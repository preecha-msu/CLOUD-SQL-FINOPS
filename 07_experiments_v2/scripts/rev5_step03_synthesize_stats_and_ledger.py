import hashlib, json
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import spearmanr, wilcoxon

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
P3 = EXP / "raw_logs_5engines_oss"
P4 = EXP / "raw_logs/gcp_rev_phase4_multivm_warm"
R2 = EXP / "raw_logs/gcp_rev2_controlled_campaigns"
R3 = EXP / "raw_logs/gcp_rev3_empirical_closure"
R5 = EXP / "raw_logs/gcp_rev5_empirical_closure"
OUT = EXP / "derived_rev5_closure"
OUT.mkdir(parents=True, exist_ok=True)

def sha256_file(p: Path) -> str:
    h = hashlib.sha256(p.read_bytes()).hexdigest()
    Path(str(p) + ".sha256").write_text(f"{h}  {p.name}\n", encoding="utf-8", newline="\n")
    return h

# 1. Verify Step 2A SHA-256 sidecar
s2a_csv = R5 / "telemetry_rev5_local_s2_substage_sha2_forensics.csv"
s2a_sha_expected = (Path(str(s2a_csv) + ".sha256").read_text(encoding="utf-8").split())[0]
s2a_sha_actual = hashlib.sha256(s2a_csv.read_bytes()).hexdigest()
assert s2a_sha_expected == s2a_sha_actual, "Step 2A SHA-256 mismatch!"

df_s2a = pd.read_csv(s2a_csv)
s2a_sum = (
    df_s2a.groupby(["scale_rows", "engine", "substage"], as_index=False)["elapsed_s"]
    .median()
    .pivot(index=["scale_rows", "substage"], columns="engine", values="elapsed_s")
)

# 2. Multi-module 20M 3-tier LODSO (M1_OPT, M2_OPT, M4_BASE, M4_OPT, M7_BASE, M7_OPT)
d20 = pd.read_csv(EXP / "raw_logs/gcp_live_3tier_and_100m_5engines/telemetry_gce_3tier_storage_20m.csv")
d20_med = d20.groupby(["engine", "spec", "tier_storage"], as_index=False)["elapsed_s"].median()
piv20 = d20_med.pivot(index=["engine", "spec"], columns="tier_storage", values="elapsed_s").dropna()
piv20["log_ratio_ssd_nvme"] = np.log(piv20["PD_SSD"] / piv20["LOCAL_NVME"])
piv20["log_ratio_bal_nvme"] = np.log(piv20["PD_BALANCED"] / piv20["LOCAL_NVME"])
piv20.to_csv(OUT / "lodso_20m_multimodule_3tier.csv")
sha256_file(OUT / "lodso_20m_multimodule_3tier.csv")

# 3. Eq.(7) Ablation + Paired Bootstrap + Wilcoxon + Symmetric 100M metrics
drv = pd.read_csv(P3 / "telemetry_rev2_local_warm_resource_vectors.csv")
drv = drv[drv["cache_mode"] == "WARM_INPROC"]
dcld = pd.read_csv(P4 / "telemetry_rev_cloud_warm_daemon_N2D_ZB_1.csv")
dcld = dcld[(dcld["profile"] == "UNIFORM_65PCT") & (dcld["cache_mode"] == "WARM_INPROC")]
m_cld = dcld.groupby(["tier_rows", "engine", "spec"], as_index=False)["elapsed_s"].median().rename(columns={"elapsed_s": "cld_s"})

pr_loc = pd.read_csv(P3 / "telemetry_rev2_hw_microprobe_local.csv").median(numeric_only=True)
pr_cld150 = pd.read_csv(R2 / "telemetry_rev2_cloud_hw_microprobe_N2D_ZB_M4CTL.csv").median(numeric_only=True)
bw_w_loc, bw_r_loc = float(pr_loc["seq_write_mib_s"]), float(pr_loc["seq_read_mib_s"])
bw_w_150 = min(float(pr_cld150["seq_write_mib_s"]), 0.48 * 150.0)
bw_r_150 = min(float(pr_cld150["seq_read_mib_s"]), 1.20 * 150.0)

med_rv = drv.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(
    loc_warm_s=("elapsed_s", "median"), cpu_total_s=("cpu_total_s", "median"),
    cpu_user_s=("cpu_user_s", "median"), cpu_sys_s=("cpu_sys_s", "median"),
    eff_r_mib=("eff_r_mib", "median"), eff_w_mib=("eff_w_mib", "median"), mem_mib=("mem_mib", "max"),
)
n2d = pd.merge(med_rv, m_cld, on=["tier_rows", "engine", "spec"]).reset_index(drop=True)

t_loc = np.maximum(n2d["loc_warm_s"].values, 1e-4)
p_eff = np.clip(n2d["cpu_total_s"].values / t_loc, 1.0, 8.0)
t_usr, t_sys = n2d["cpu_user_s"].values / p_eff, n2d["cpu_sys_s"].values / p_eff
t_wait = np.maximum(0.0, n2d["loc_warm_s"].values - (t_usr + t_sys))
dt_w = np.maximum(0.0, n2d["eff_w_mib"].values / bw_w_150 - n2d["eff_w_mib"].values / bw_w_loc)
dt_r = np.maximum(0.0, n2d["eff_r_mib"].values / bw_r_150 - n2d["eff_r_mib"].values / bw_r_loc)
phi = np.clip((n2d["mem_mib"].values - 9500.0) / 6884.0, 0.0, 1.0)

X_cpu = np.column_stack([t_usr, t_sys, t_wait])
X_lin = np.column_stack([t_usr, t_sys, t_wait, dt_w, dt_r])
X_full = np.column_stack([t_usr, t_sys, t_wait, dt_w, dt_r, phi * dt_w, phi * dt_r])
y_true = n2d["cld_s"].values

def fit_ablation(X, y, prior, bounds):
    def loss(b):
        pr = np.maximum(X @ b, 1e-4)
        ape = np.abs(pr - y) / y
        q95 = np.percentile(ape, 95)
        hub = np.where(ape <= q95, ape, q95 + 0.25 * (ape - q95))
        return float(np.mean(hub) + 0.03 * np.sum((b - prior) ** 2))
    return minimize(loss, prior, method="L-BFGS-B", bounds=bounds).x

p_cpu = np.zeros(len(n2d)); p_lin = np.zeros(len(n2d)); p_full = np.zeros(len(n2d))
for tr in sorted(n2d["tier_rows"].unique()):
    te = (n2d["tier_rows"] == tr).values
    b_c = fit_ablation(X_cpu[~te], y_true[~te], np.array([1.05, 1.05, 0.85]), [(0.5, 2.2), (0.4, 3.0), (0.2, 2.5)])
    b_l = fit_ablation(X_lin[~te], y_true[~te], np.array([1.05, 1.05, 0.85, 0.30, 0.30]), [(0.5, 2.2), (0.4, 3.0), (0.2, 2.5), (0.0, 4.0), (0.0, 4.0)])
    b_f = fit_ablation(X_full[~te], y_true[~te], np.array([1.05, 1.05, 0.85, 0.30, 0.30, 0.30, 0.30]), [(0.5, 2.2), (0.4, 3.0), (0.2, 2.5), (0.0, 4.0), (0.0, 4.0), (0.0, 6.0), (0.0, 6.0)])
    p_cpu[te] = np.maximum(X_cpu[te] @ b_c, 1e-4)
    p_lin[te] = np.maximum(X_lin[te] @ b_l, 1e-4)
    p_full[te] = np.maximum(X_full[te] @ b_f, 1e-4)

def paired_ci(a, b, seed=42):
    rng = np.random.default_rng(seed)
    d = a - b
    boots = [rng.choice(d, size=len(d), replace=True).mean() for _ in range(10000)]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    _, p = wilcoxon(a, b)
    return float(d.mean()), float(lo), float(hi), float(p)

ape_raw = np.abs(t_loc - y_true) / y_true * 100.0
ape_cpu = np.abs(p_cpu - y_true) / y_true * 100.0
ape_lin = np.abs(p_lin - y_true) / y_true * 100.0
ape_full = np.abs(p_full - y_true) / y_true * 100.0

summary = {
    "step2a_sha256": s2a_sha_actual,
    "eq7_ablation_pooled": {
        "raw_mape": float(ape_raw.mean()),
        "cpu_mape": float(ape_cpu.mean()),
        "lin_io_mape": float(ape_lin.mean()),
        "full_mape": float(ape_full.mean()),
        "paired_raw_minus_full": paired_ci(ape_raw, ape_full, 1),
        "paired_cpu_minus_full": paired_ci(ape_cpu, ape_full, 2),
    },
    "lodso_20m_max_abs_log_ratio": {
        "PD_SSD_vs_LOCAL_NVME": float(piv20["log_ratio_ssd_nvme"].abs().max()),
        "PD_BALANCED_vs_LOCAL_NVME": float(piv20["log_ratio_bal_nvme"].abs().max()),
    },
}

# Tariff cross-check for exact N2D E2E rate
r_n2d_e2e = 0.38536 + (220.0 * 0.187 + 50.0 * 0.044 + 375.0 * 0.088) / 730.0
summary["tariff_check_n2d_e2e_usd_h"] = round(r_n2d_e2e, 6)

out_json = OUT / "rev5_synthesis_summary.json"
out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8", newline="\n")
sha256_file(out_json)

print("[OK] Step 2A SHA-256 verified:", s2a_sha_actual)
print("[OK] N2D E2E tariff (220G pd-ssd + 50G boot + 375G NVMe):", summary["tariff_check_n2d_e2e_usd_h"])
print("[OK] 20M 3-tier LODSO max |log(ratio)|:", summary["lodso_20m_max_abs_log_ratio"])
print("[OK] Eq.(7) Pooled ablation:", json.dumps(summary["eq7_ablation_pooled"], indent=2))
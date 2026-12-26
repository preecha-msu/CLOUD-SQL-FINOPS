import re
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import spearmanr

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"

print("======================================================================")
print(" [2C-1] EXACT CORPUS COUNTING LOGIC IN rev_step17 (LINES 100..260)")
print("======================================================================")
s17_lines = (EXP / "scripts/rev_step17_master_final_synthesis.py").read_text(encoding="utf-8", errors="replace").splitlines()
for i in range(95, min(265, len(s17_lines))):
    ln = s17_lines[i]
    if any(k in ln for k in ("csv", "CSV", "run", "RUN", "total", "TOTAL", "glob", "4899", "ssd", "SSD", "disk", "R_")):
        print(f"  L{i+1:03d}: {ln[:130]}")

print("\n======================================================================")
print(" [2C-2] EXACT VM & DISK SPECS IN ORCHESTRATORS (GiB & $/h)")
print("======================================================================")
for fn in ["rev_step5b_gce_multi_instance_orchestrator.py", "rev2_step03_gce_controlled_campaigns.py", "rev3_step05_gce_orchestrator.py"]:
    p = EXP / "scripts" / fn
    if p.exists():
        print(f"--- {fn} ---")
        for i, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines()[:95], 1):
            if any(k in ln for k in ("tag", "ssd", "gb", "GB", "GiB", "vm_hr", "RATE", "zone", "mtype", "nvme", "500", "400")):
                print(f"  L{i:03d}: {ln.strip()[:135]}")

print("\n======================================================================")
print(" [2C-3] STRICT <=10M -> 100M EXTRAPOLATION + 10K BOOTSTRAP 95% CIs")
print("======================================================================")
df_loc = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_onprem_multiscale_5engines.csv")
df_cld_1_10 = pd.read_csv(EXP / "raw_logs/gcp_dual_arch/GCE_N2D_AMD_PDSSD/telemetry_onprem_multiscale_5engines.csv")
df_cld_100 = pd.read_csv(EXP / "raw_logs/gcp_live_3tier_and_100m_5engines/telemetry_gce_100m_5engines_quiesced.csv")

m_loc = df_loc.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(
    loc_s=("elapsed_s", "median"),
    cpu_s=("cgroup_cpu_s", "median"),
    mem_mb=("cgroup_mem_mb", "max"),
    r_mb=("blk_read_mb", "median"),
    w_mb=("blk_write_mb", "median"),
    disk_mb=("disk_mb", "median"),
)
c1 = df_cld_1_10.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(cld_s=("elapsed_s", "median"))
c2 = df_cld_100.groupby(["tier_rows", "engine", "spec"], as_index=False).agg(cld_s=("elapsed_s", "median"))
m_cld = pd.concat([c1[c1["tier_rows"].isin([1_000_000, 10_000_000])], c2[c2["tier_rows"] == 100_000_000]], ignore_index=True)

paired = pd.merge(m_loc, m_cld, on=["tier_rows", "engine", "spec"], how="inner").reset_index(drop=True)
print(f"  Matched Multiscale cells = {len(paired)} | Per tier: {paired['tier_rows'].value_counts().sort_index().to_dict()}")

pr_loc = pd.read_csv(EXP / "raw_logs_5engines_oss/telemetry_rev2_hw_microprobe_local.csv").median(numeric_only=True)
pr_cld360 = pd.read_csv(EXP / "raw_logs/gcp_rev3_empirical_closure/telemetry_rev3_cloud_hw_microprobe_N2D_W2_360E2E.csv").median(numeric_only=True)
bw_w_loc, bw_r_loc = float(pr_loc["seq_write_mib_s"]), float(pr_loc["seq_read_mib_s"])
bw_w_cld500 = min(float(pr_cld360["seq_write_mib_s"]), 0.48 * 500.0)
bw_r_cld500 = min(float(pr_cld360["seq_read_mib_s"]), 1.20 * 500.0)

def feat_ms(d: pd.DataFrame) -> np.ndarray:
    tl = np.maximum(d["loc_s"].values, 1e-4)
    peff = np.clip(d["cpu_s"].values / tl, 1.0, 8.0)
    t_cpu = d["cpu_s"].values / peff
    t_wait = np.maximum(0.0, tl - t_cpu)
    eff_w = np.maximum(d["w_mb"].values, d["disk_mb"].values)
    eff_r = d["r_mb"].values
    dtw = np.maximum(0.0, eff_w / bw_w_cld500 - eff_w / bw_w_loc)
    dtr = np.maximum(0.0, eff_r / bw_r_cld500 - eff_r / bw_r_loc)
    phi = np.clip((d["mem_mb"].values - 9500.0) / 6884.0, 0.0, 1.0)
    return np.column_stack([t_cpu, t_wait, dtw, dtr, phi * dtw, phi * dtr])

tr_mask = paired["tier_rows"] <= 10_000_000
te_mask = paired["tier_rows"] == 100_000_000
X_tr, y_tr = feat_ms(paired[tr_mask]), paired.loc[tr_mask, "cld_s"].values
X_te, y_te = feat_ms(paired[te_mask]), paired.loc[te_mask, "cld_s"].values

te_df = paired[te_mask].copy().reset_index(drop=True)
loc10_map = paired[paired["tier_rows"] == 10_000_000].set_index(["engine", "spec"])["loc_s"]
cld10_map = paired[paired["tier_rows"] == 10_000_000].set_index(["engine", "spec"])["cld_s"]

te_df["p_raw_loc100"] = te_df["loc_s"].values
te_df["p_naive10x_loc10"] = np.array([10.0 * loc10_map.get((r["engine"], r["spec"]), r["loc_s"] / 10.0) for _, r in te_df.iterrows()])
alpha_le10 = np.median(y_tr / np.maximum(paired.loc[tr_mask, "loc_s"].values, 1e-4))
te_df["p_scalar_le10"] = alpha_le10 * te_df["loc_s"].values

def fit_ms_rv(X, y):
    b0 = np.array([1.10, 0.80, 0.35, 0.35, 0.50, 0.50])
    prior = np.array([1.10, 0.80, 0.30, 0.30, 0.40, 0.40])
    def loss(b):
        pr = np.maximum(X @ b, 1e-4)
        ape = np.abs(pr - y) / y
        q90 = np.percentile(ape, 90)
        hub = np.where(ape <= q90, ape, q90 + 0.25 * (ape - q90))
        return float(np.mean(hub) + 0.03 * np.sum((b - prior) ** 2))
    bounds = [(0.5, 2.5), (0.1, 2.5), (0.0, 4.0), (0.0, 4.0), (0.0, 6.0), (0.0, 6.0)]
    return minimize(loss, b0, method="L-BFGS-B", bounds=bounds).x

b_rv10 = fit_ms_rv(X_tr, y_tr)
p_rv_100 = np.maximum(X_te @ b_rv10, 1e-4)
te_df["p_rv_le10"] = p_rv_100

X_10 = feat_ms(paired[paired["tier_rows"] == 10_000_000])
rv10_map = pd.Series(np.maximum(X_10 @ b_rv10, 1e-4), index=paired[paired["tier_rows"] == 10_000_000].set_index(["engine", "spec"]).index)
te_df["p_cld10_anchored_rv"] = np.array([
    cld10_map[(r["engine"], r["spec"])] * (p_rv_100[idx] / rv10_map[(r["engine"], r["spec"])])
    for idx, r in te_df.iterrows()
])
te_df["p_naive10x_cld10"] = np.array([
    (1.0 if "M3" in r["spec"] else 10.0) * cld10_map[(r["engine"], r["spec"])]
    for _, r in te_df.iterrows()
])

rng = np.random.default_rng(20261222)
def report_boot(df_sub, tag):
    print(f"\n  --- {tag} (n={len(df_sub)} cells) ---")
    yt = df_sub["cld_s"].values
    blks = [g for _, g in df_sub.groupby("spec") if len(g) >= 2]
    idx_m = rng.integers(0, len(blks), size=(10000, len(blks)))
    for label, col in [
        ("1. Naive 10x Local@10M", "p_naive10x_loc10"),
        ("2. Uncalibrated Local@100M", "p_raw_loc100"),
        ("3. Scalar-LOSO (Train<=10M)", "p_scalar_le10"),
        ("4. Physics-RV (Train<=10M, 0 Cloud)", "p_rv_le10"),
        ("5. Naive 10x Cloud@10M Anchor", "p_naive10x_cld10"),
        ("6. 10M-Cloud-Anchored Physics-RV", "p_cld10_anchored_rv"),
    ]:
        pv = df_sub[col].values
        ape = np.abs(pv - yt) / yt * 100.0
        cape = np.abs(np.maximum(60.0, pv) - np.maximum(60.0, yt)) / np.maximum(60.0, yt) * 100.0
        rho, _ = spearmanr(pv, yt)
        b_a = [np.abs(g[col].values - g["cld_s"].values) / g["cld_s"].values * 100.0 for g in blks]
        b_c = [np.abs(np.maximum(60.0, g[col].values) - np.maximum(60.0, g["cld_s"].values)) / np.maximum(60.0, g["cld_s"].values) * 100.0 for g in blks]
        bm = np.array([np.concatenate([b_a[k] for k in row]).mean() for row in idx_m])
        bmd = np.array([np.median(np.concatenate([b_a[k] for k in row])) for row in idx_m])
        bc = np.array([np.concatenate([b_c[k] for k in row]).mean() for row in idx_m])
        print(
            f"  {label:<35} | MAPE={ape.mean():5.1f}% [{np.percentile(bm,2.5):4.1f},{np.percentile(bm,97.5):5.1f}] "
            f"| MdAPE={np.median(ape):4.1f}% [{np.percentile(bmd,2.5):4.1f},{np.percentile(bmd,97.5):4.1f}] "
            f"| Cost60s={cape.mean():4.1f}% [{np.percentile(bc,2.5):4.1f},{np.percentile(bc,97.5):4.1f}] | rho={rho:.4f}"
        )

report_boot(te_df, "ALL 100M CELLS (5 Engines x Modules)")
report_boot(te_df[te_df["engine"].isin(["PG17", "CLICKHOUSE", "DUCKDB"])], "100M NON-CLIFF ENGINES (PG17, CLICKHOUSE, DUCKDB)")
report_boot(te_df[te_df["engine"].isin(["MYSQL84", "MARIADB123"])], "100M CLUSTERED-BTREE SPILL ENGINES (MYSQL84, MARIADB123)")

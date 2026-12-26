import json, re, subprocess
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
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

mac_txt = (SUB / "finops_v2_verified_macros.tex").read_text(encoding="utf-8")
macros = {m.group(1): m.group(2).strip() for m in re.finditer(r"\\newcommand\{\\([A-Za-z0-9]+)\}\{(.+)\}", mac_txt)}

# ==============================================================================
# [AUDIT 1] EXACT RHO_S MACROS + WITHIN-ENGINE & CLOSE-PAIR RANK CONCORDANCE
# ==============================================================================
print("=== [AUDIT 1] Exact Rho_s Macros vs. Within-Engine & Close-Pair Concordance ===")
for k in sorted(macros):
    if "Rho" in k or "Ecal" in k or "Tau" in k:
        print(f"  \\{k:<36} = {macros[k]}")

drv = pd.read_csv(P3 / "telemetry_rev2_local_warm_resource_vectors.csv")
drv = drv[drv["cache_mode"] == "WARM_INPROC"]
dcld = pd.read_csv(P4 / "telemetry_rev_cloud_warm_daemon_N2D_ZB_1.csv")
dcld = dcld[(dcld["profile"] == "UNIFORM_65PCT") & (dcld["cache_mode"] == "WARM_INPROC")]

m_loc = drv.groupby(["tier_rows", "engine", "spec"], as_index=False)["elapsed_s"].median().rename(columns={"elapsed_s": "loc_s"})
m_cld = dcld.groupby(["tier_rows", "engine", "spec"], as_index=False)["elapsed_s"].median().rename(columns={"elapsed_s": "cld_s"})
m_warm = pd.merge(m_loc, m_cld, on=["tier_rows", "engine", "spec"])

print("\n  [Per-Tier Pooled vs Within-Engine Median Rho_s & Close-Pair (<2x, <3x) Concordance]:")
for tr, g in m_warm.groupby("tier_rows"):
    rho_all, _ = spearmanr(g["loc_s"], g["cld_s"])
    eng_rhos = {}
    for eng, ge in g.groupby("engine"):
        if len(ge) >= 4:
            r_e, _ = spearmanr(ge["loc_s"], ge["cld_s"])
            eng_rhos[eng] = round(float(r_e), 3)
    # Pairwise concordance among close pairs within the same tier & spec (or across specs) where 1.05 < max/min <= 2.0 or 3.0
    lv, cv = g["loc_s"].values, g["cld_s"].values
    conc_all, tot_all, conc_2x, tot_2x, conc_3x, tot_3x = 0, 0, 0, 0, 0, 0
    for i in range(len(g)):
        for j in range(i + 1, len(g)):
            if cv[i] == cv[j] or lv[i] == lv[j]:
                continue
            same_dir = (lv[i] - lv[j]) * (cv[i] - cv[j]) > 0
            ratio = max(cv[i], cv[j]) / max(min(cv[i], cv[j]), 1e-6)
            tot_all += 1; conc_all += int(same_dir)
            if ratio <= 2.0:
                tot_2x += 1; conc_2x += int(same_dir)
            if ratio <= 3.0:
                tot_3x += 1; conc_3x += int(same_dir)
    c2 = f"{100*conc_2x/tot_2x:.1f}% ({conc_2x}/{tot_2x})" if tot_2x else "N/A"
    c3 = f"{100*conc_3x/tot_3x:.1f}% ({conc_3x}/{tot_3x})" if tot_3x else "N/A"
    print(f"    tier={tr:>10,} (n={len(g):>2}) | Pooled rho={rho_all:.4f} | Close<=2x={c2} | Close<=3x={c3} | Per-Engine={eng_rhos}")

# ==============================================================================
# [AUDIT 2] TARIFF FORMULA ($0.4899 vs $0.4908), 100M E2E STAGES & TUNED 360G CSV
# ==============================================================================
print("\n=== [AUDIT 2] Tariff Formula, ClickHouse OPTIMIZE FINAL Split & 100M Tuned E2E Coverage ===")
pe_txt = (EXP / "scripts/phaseE_master_synthesis_and_verifier.py").read_text(encoding="utf-8", errors="replace")
for i, ln in enumerate(pe_txt.splitlines(), 1):
    if any(k in ln for k in ("0.4899", "0.5165", "0.38536", "0.187", "400", "boot", "R_exec", "tariff")):
        if i < 650:
            print(f"  [phaseE L{i:03d}] {ln.strip()[:135]}")

e2e_zb = pd.read_csv(EXP / "raw_logs/gcp_phaseC_multivm_calibration/telemetry_phaseC_e2e_100m_n10_N2D_100M_ZB.csv")
e2e_zc = pd.read_csv(EXP / "raw_logs/gcp_phaseC_multivm_calibration/telemetry_phaseC_e2e_100m_n10_N2D_100M_ZC.csv")
e2e_all = pd.concat([e2e_zb, e2e_zc], ignore_index=True)
print("  [Phase C 2-Zone 100M E2E columns]:", list(e2e_all.columns))
stage_cols = [c for c in e2e_all.columns if any(k in c.lower() for k in ("s1", "s2", "s3", "s4", "elaps", "opt", "total"))]
print(e2e_all.groupby("engine")[stage_cols].median(numeric_only=True).to_string())

e2e_360 = pd.read_csv(R3 / "telemetry_rev3_cloud_100m_e2e_enginetuned_vs_uniform_N2D_W2_360E2E.csv")
print("\n  [Rev-3 360 GiB 100M E2E Tuned vs Uniform rows]:")
print(e2e_360.groupby([c for c in ("engine", "profile", "tune_mode") if c in e2e_360.columns]).median(numeric_only=True).to_string())

m4_2m = pd.read_csv(R2 / "telemetry_rev2_cloud_3rdbms_fullddl_fixedchunk_N2D_ZB_M4CTL.csv")
print("\n  [Rev-2 2M 3-RDBMS Full-DDL columns & medians]:", list(m4_2m.columns))
print(m4_2m.groupby([c for c in ("engine", "pattern") if c in m4_2m.columns]).median(numeric_only=True).to_string())

# ==============================================================================
# [AUDIT 3] TPC-H SF=10 DDL / INDEX PARITY & TABLE 7A DISCREPANCY
# ==============================================================================
print("\n=== [AUDIT 3] TPC-H SF=10 CSVs (Rev-2 vs Rev-3 Forensics) & DDL Scripts ===")
tpch_r2 = pd.read_csv(R2 / "telemetry_rev2_cloud_tpch_sf10_6configs_N2D_ZC_TPCH10.csv")
print("  [Rev-2 SF=10 medians (Table 7A source)]:")
piv_r2 = tpch_r2.pivot_table(index="query", columns=[c for c in ("config", "engine") if c in tpch_r2.columns][0], values="elapsed_s", aggfunc="median")
print(piv_r2.to_string())

tpch_r3 = pd.read_csv(R3 / "telemetry_rev3_cloud_mariadb_mysql_sf10_q6_q12_forensics_N2D_W1A_CTL.csv")
print("\n  [Rev-3 SF=10 Q6/Q12 Forensics CSV]:")
print(tpch_r3.groupby([c for c in ("engine", "index_mode", "cache_mode", "query") if c in tpch_r3.columns])[["elapsed_s"] + [c for c in ("blk_read_mib", "read_mib") if c in tpch_r3.columns]].median().to_string())

for sc in sorted((EXP / "scripts").glob("*tpch*")) + sorted((EXP / "scripts").glob("*rev2*")) + sorted((EXP / "scripts").glob("*rev3*")):
    stxt = sc.read_text(encoding="utf-8", errors="replace")
    for idx, ln in enumerate(stxt.splitlines(), 1):
        if any(k in ln for k in ("CREATE INDEX", "idx_lineitem", "l_shipdate", "l_receiptdate", "PRIMARY KEY (l_orderkey")):
            print(f"  [DDL {sc.name}:L{idx:03d}] {ln.strip()[:125]}")

# ==============================================================================
# [AUDIT 4] EQ.(7) FEATURE ABLATION, PAIRED BOOTSTRAP & SYMMETRIC METRICS
# ==============================================================================
print("\n=== [AUDIT 4] Eq.(7) Feature Ablation (CPU-Only vs CPU+IO vs Full) & Paired Bootstrap ===")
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

p_cpu, p_lin, p_full, p_scl = np.zeros(len(n2d)), np.zeros(len(n2d)), np.zeros(len(n2d)), np.zeros(len(n2d))
for tr in sorted(n2d["tier_rows"].unique()):
    te = (n2d["tier_rows"] == tr).values
    p_scl[te] = np.median(y_true[~te] / t_loc[~te]) * t_loc[te]
    b_c = fit_ablation(X_cpu[~te], y_true[~te], np.array([1.05, 1.05, 0.85]), [(0.5, 2.2), (0.4, 3.0), (0.2, 2.5)])
    b_l = fit_ablation(X_lin[~te], y_true[~te], np.array([1.05, 1.05, 0.85, 0.30, 0.30]), [(0.5, 2.2), (0.4, 3.0), (0.2, 2.5), (0.0, 4.0), (0.0, 4.0)])
    b_f = fit_ablation(X_full[~te], y_true[~te], np.array([1.05, 1.05, 0.85, 0.30, 0.30, 0.30, 0.30]), [(0.5, 2.2), (0.4, 3.0), (0.2, 2.5), (0.0, 4.0), (0.0, 4.0), (0.0, 6.0), (0.0, 6.0)])
    p_cpu[te] = np.maximum(X_cpu[te] @ b_c, 1e-4)
    p_lin[te] = np.maximum(X_lin[te] @ b_l, 1e-4)
    p_full[te] = np.maximum(X_full[te] @ b_f, 1e-4)

n2d["ape_raw"] = np.abs(t_loc - y_true) / y_true * 100.0
n2d["ape_scl"] = np.abs(p_scl - y_true) / y_true * 100.0
n2d["ape_cpu"] = np.abs(p_cpu - y_true) / y_true * 100.0
n2d["ape_lin"] = np.abs(p_lin - y_true) / y_true * 100.0
n2d["ape_full"] = np.abs(p_full - y_true) / y_true * 100.0

for lbl, g in [("POOLED_223", n2d), ("50M_47", n2d[n2d["tier_rows"] == 50_000_000])]:
    diff_raw_full = g["ape_raw"].values - g["ape_full"].values
    rng = np.random.default_rng(42)
    boots = [rng.choice(diff_raw_full, size=len(diff_raw_full), replace=True).mean() for _ in range(10000)]
    ci_lo, ci_hi = np.percentile(boots, [2.5, 97.5])
    _, p_wil = wilcoxon(g["ape_raw"].values, g["ape_full"].values)
    print(f"  [{lbl:<10}] Raw={g['ape_raw'].mean():5.1f}% | Scalar={g['ape_scl'].mean():5.1f}% | CPU-Only={g['ape_cpu'].mean():5.1f}% | CPU+LinIO={g['ape_lin'].mean():5.1f}% | FullEq7={g['ape_full'].mean():5.1f}% | Paired dAPE(Raw-Full)=+{diff_raw_full.mean():.1f}pp [{ci_lo:+.1f}, {ci_hi:+.1f}], Wilcoxon p={p_wil:.2e}")

# Check 100M Extrapolation Symmetric Metrics
ext100 = pd.read_csv(EXP / "derived_rev4_closure/extrapolation_le10m_to_100m_47cells.csv")
print("\n  [100M Extrapolation SYMMETRIC Metrics (Latency MAPE, MdAPE, MFold, All-Cost60s, >60s-Only Cost60s)]:")
for lbl, g in [
    ("ALL_100M (n=47)", ext100),
    ("NON_CLIFF (n=29)", ext100[ext100["engine"].isin(["PG17", "CLICKHOUSE", "DUCKDB"])]),
    ("BTREE_SPILL (n=18)", ext100[ext100["engine"].isin(["MYSQL84", "MARIADB123"])]),
]:
    yt, pv, ps = g["cld_s"].values, g["pred_rv_loso"].values, g["pred_scalar_loso"].values
    ape = np.abs(pv - yt) / yt * 100.0
    mfold = float(np.exp(np.median(np.abs(np.log(np.maximum(pv, 1e-4) / yt)))))
    c_all = np.abs(np.maximum(60.0, pv) - np.maximum(60.0, yt)) / np.maximum(60.0, yt) * 100.0
    gt60 = np.maximum(pv, yt) > 60.0
    c_gt60 = c_all[gt60].mean() if gt60.sum() > 0 else 0.0
    diff_sc_rv = (np.abs(ps - yt) / yt - np.abs(pv - yt) / yt) * 100.0
    print(f"    {lbl:<19} | LatMAPE={ape.mean():5.1f}% | MdAPE={np.median(ape):5.1f}% | MFold={mfold:.2f}x | Cost60_All={c_all.mean():5.1f}% | Cost60_>60s(n={gt60.sum():>2})={c_gt60:5.1f}% | dAPE(Scl-RV)={diff_sc_rv.mean():+.1f}pp")

# ==============================================================================
# [AUDIT 5] EXISTING 20M/50M DATA FOR CLOUD-ANCHOR & LODSO COVERAGE
# ==============================================================================
print("\n=== [AUDIT 5] Checking Existing 20M 3-Tier & 50M LODSO CSVs ===")
d20_3t = pd.read_csv(EXP / "raw_logs/gcp_live_3tier_and_100m_5engines/telemetry_gce_3tier_storage_20m.csv")
print("  [20M 3-Tier Storage columns & engines/specs]:", list(d20_3t.columns))
print("   Tiers:", d20_3t[d20_3t.columns[0]].unique()[:10] if "tier" not in d20_3t.columns else d20_3t["tier"].unique())
for col in ("storage_tier", "disk_tier", "engine", "spec"):
    if col in d20_3t.columns:
        print(f"   {col}: {sorted(d20_3t[col].astype(str).unique())}")

for fp in sorted(R3.glob("telemetry_rev3_cloud_disk_throttle_*.csv")):
    dt = pd.read_csv(fp)
    print(f"  [LODSO {fp.name}] rows={len(dt)} | cols={list(dt.columns)}")

# ==============================================================================
# [AUDIT 6] RESIDUAL TEXT, .AUX FIGURE REF BUGS & FIG 1 STRINGS
# ==============================================================================
print("\n=== [AUDIT 6] Scanning Residual Defects (Sec 7.1 dup, captionOut-of-sample, .aux refs, audit tokens, Fig 1) ===")
mt = (SUB / "main.tex").read_text(encoding="utf-8")
print("  '$0.129' count in main.tex :", mt.count("$0.129"))
print("  'captionOut-of-sample' cnt :", mt.count("captionOut-of-sample"))
print("  '8\\times 5' count (all tex):", sum(p.read_text("utf-8").count("8\\times 5") for p in [SUB / "main.tex"] + list((SUB / "tables").glob("*.tex"))))

for idx, ln in enumerate(mt.splitlines(), 1):
    if re.search(r"audit|captionOut|fig:spearman", ln, flags=re.IGNORECASE):
        print(f"  [main.tex:L{idx:03d}] {ln.strip()[:135]}")

aux_p = SUB / "main.aux"
if aux_p.exists():
    for ln in aux_p.read_text(encoding="utf-8", errors="replace").splitlines():
        if "\\newlabel{fig:" in ln or "\\newlabel{tab:" in ln:
            print(f"  [main.aux] {ln.strip()}")

s17_txt = (EXP / "scripts/rev_step17_master_final_synthesis.py").read_text(encoding="utf-8")
i_s = s17_txt.find("fig, ax = plt.subplots(figsize=(11.6, 4.25))")
for idx, ln in enumerate(s17_txt[i_s : i_s + 7500].splitlines(), 1):
    if any(k in ln.lower() for k in ("four", "vm", "phase", "audit", "config")):
        print(f"  [Fig1 code +L{idx:03d}] {ln.strip()[:130]}")

# ==============================================================================
# [AUDIT 7] DOCKER & GCLOUD CLI READINESS FOR MICRO-CAMPAIGNS
# ==============================================================================
print("\n=== [AUDIT 7] Local Docker & gcloud Project Readiness ===")
for cmd in (["docker", "--version"], ["gcloud", "config", "get-value", "project"]):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10, shell=True)
        print(f"  CMD {' '.join(cmd)} -> rc={r.returncode} | {r.stdout.strip()} {r.stderr.strip()[:80]}")
    except Exception as ex:
        print(f"  CMD {' '.join(cmd)} -> ERROR: {ex}")
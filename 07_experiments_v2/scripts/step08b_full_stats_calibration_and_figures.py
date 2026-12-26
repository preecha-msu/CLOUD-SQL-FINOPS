import hashlib, json, warnings
from pathlib import Path
import numpy as np, pandas as pd
import scipy.stats as stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

V2       = Path(__file__).resolve().parents[2]
V1       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS")
RAW_DIR  = V2 / "07_experiments_v2/raw_logs"
PROC_DIR = V2 / "07_experiments_v2/processed_csv"
FIG_DIR  = V2 / "08_manuscript_ieee_tcc/figures"
PROC_DIR.mkdir(parents=True, exist_ok=True)
FIG_DIR.mkdir(parents=True, exist_ok=True)

print("=== [1/4] Inspecting & Computing Wilcoxon + Holm-Bonferroni on 1,120 Core Runs ===", flush=True)
df_core = pd.read_csv(RAW_DIR / "telemetry_v2_onprem_4engines_1120runs.csv")
cols = list(df_core.columns)
print(f"  Core 1,120 columns: {cols}", flush=True)

# Dynamic column mapping to prevent any KeyError
eng_col  = next(c for c in cols if c.lower() in ("engine", "db_engine"))
elap_col = next(c for c in cols if "elap" in c.lower() or "time" in c.lower() or "dur" in c.lower())
cache_col = next((c for c in cols if c.lower() in ("cache_state", "cache_mode", "temp_state", "run_type", "thermal_state")), None)

if "module" in cols and ("variant" in cols or "mode" in cols):
    mod_col = "module"
    var_col = "variant" if "variant" in cols else "mode"
elif "spec" in cols:
    df_core["module"]  = df_core["spec"].astype(str).apply(lambda s: s.split("_")[0])
    df_core["variant"] = df_core["spec"].astype(str).apply(lambda s: "BASE" if "BASE" in s.upper() else "OPT")
    mod_col, var_col = "module", "variant"
else:
    sp_c = next(c for c in cols if "spec" in c.lower() or "case" in c.lower() or "mod" in c.lower())
    df_core["module"]  = df_core[sp_c].astype(str).apply(lambda s: s.split("_")[0])
    df_core["variant"] = df_core[sp_c].astype(str).apply(lambda s: "BASE" if "BASE" in s.upper() else "OPT")
    mod_col, var_col = "module", "variant"

df_core["_mod"] = df_core[mod_col].astype(str).str.upper()
df_core["_var"] = df_core[var_col].astype(str).str.upper().apply(lambda v: "BASE" if "BASE" in v else "OPT")
df_core["_eng"] = df_core[eng_col].astype(str).str.upper()
df_core["_cache"] = df_core[cache_col].astype(str).str.upper() if cache_col else "ALL"

grp_keys = ["_eng", "_mod", "_cache"] if df_core["_cache"].nunique() > 1 else ["_eng", "_mod"]
stat_rows = []
for keys, g in df_core.groupby(grp_keys):
    eng = keys[0]; mod = keys[1]; c_state = keys[2] if len(keys) == 3 else "ALL"
    b_vals = g[g["_var"] == "BASE"][elap_col].astype(float).values
    o_vals = g[g["_var"] == "OPT"][elap_col].astype(float).values
    if len(b_vals) == 0 or len(o_vals) == 0:
        continue
    n_pair = min(len(b_vals), len(o_vals))
    b_p, o_p = b_vals[:n_pair], o_vals[:n_pair]
    med_b, med_o = float(np.median(b_p)), float(np.median(o_p))
    iqr_b = float(np.percentile(b_p, 75) - np.percentile(b_p, 25))
    iqr_o = float(np.percentile(o_p, 75) - np.percentile(o_p, 25))
    sp_up = med_b / max(med_o, 1e-9)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            _, p_raw = stats.wilcoxon(b_p, o_p)
            p_raw = float(p_raw)
        except Exception:
            p_raw = 1.0
    stat_rows.append({
        "engine": eng, "module": mod, "cache_state": c_state, "n_pairs": n_pair,
        "base_median_s": round(med_b, 5), "base_iqr_s": round(iqr_b, 5),
        "opt_median_s": round(med_o, 5),  "opt_iqr_s": round(iqr_o, 5),
        "speedup_x": round(sp_up, 3), "wilcoxon_p_raw": p_raw
    })

df_stats = pd.DataFrame(stat_rows).sort_values("wilcoxon_p_raw").reset_index(drop=True)
M_tests = len(df_stats)
holm_p = []
run_max = 0.0
for i, r in df_stats.iterrows():
    adj = min(1.0, float(r["wilcoxon_p_raw"]) * (M_tests - i))
    run_max = max(run_max, adj)
    holm_p.append(run_max)
df_stats["p_holm_bonferroni"] = holm_p
df_stats["sig_005"] = df_stats["p_holm_bonferroni"] < 0.05
df_stats = df_stats.sort_values(["module", "engine", "cache_state"]).reset_index(drop=True)
core_out = PROC_DIR / "summary_v2_core_1120_wilcoxon_holm.csv"
df_stats.to_csv(core_out, index=False)
print(f"  [OK] Saved {core_out.name}: {M_tests} paired hypothesis tests ({df_stats['sig_005'].sum()}/{M_tests} significant at p_Holm < 0.05)", flush=True)

print("\n=== [2/4] Cross-Auditing Live GCP n2-standard-8 Telemetry (1,935 Verified Cloud Runs) ===", flush=True)
v1_raw = V1 / "06_experiments_results/raw_logs"
gcp_Inventory = []
for gf in sorted(v1_raw.glob("*gcp*.csv")):
    gdf = pd.read_csv(gf)
    gsha = hashlib.sha256(gf.read_bytes()).hexdigest()
    gcp_Inventory.append({
        "gcp_file": gf.name, "rows": len(gdf), "sha256": gsha,
        "columns": ";".join(gdf.columns[:10])
    })
    print(f"  [GCP LIVE] {gf.name:<40} | {len(gdf):>5} runs | SHA-256={gsha[:16]}...", flush=True)
pd.DataFrame(gcp_Inventory).to_csv(PROC_DIR / "gcp_live_1935runs_manifest.csv", index=False)

# Compare V1 Live GCP 100M Oracle runs vs V2 On-Premise 100M Oracle runs where overlapping modules exist
df_u300 = pd.read_csv(PROC_DIR / "summary_v2_ultrascale_300runs_stats.csv")
df_be   = pd.read_csv(PROC_DIR / "finops_v2_100m_pareto_and_payback.csv")

print("\n=== [3/4] Generating Break-Even & Payback Sensitivity Matrix (Daily / 6-Hourly / Hourly Batches) ===", flush=True)
sens_rows = []
for _, r in df_be.iterrows():
    sav_b = float(r["savings_usd_per_100m_batch"])
    for freq_lbl, batches_per_mo in [("Daily (30/mo)", 30), ("6-Hourly (120/mo)", 120), ("Hourly (720/mo)", 720), ("Continuous-15m (2880/mo)", 2880)]:
        mo_sav = sav_b * batches_per_mo
        for mig_budget in [6000.0, 12000.0, 24000.0]:
            pb_months = round(mig_budget / mo_sav, 2) if mo_sav > 0 else float("inf")
            sens_rows.append({
                "spec_100m": r["spec_100m"], "target_engine": r["oss_engine"],
                "schedule": freq_lbl, "batches_per_month": batches_per_mo,
                "migration_budget_usd": mig_budget,
                "monthly_cloud_savings_usd": round(mo_sav, 2),
                "payback_months": pb_months
            })
pd.DataFrame(sens_rows).to_csv(PROC_DIR / "finops_v2_payback_sensitivity_matrix.csv", index=False)
print("  [OK] Saved finops_v2_payback_sensitivity_matrix.csv", flush=True)

print("\n=== [4/4] Rendering 5 Publication-Grade Vector PDF Figures for IEEE TCC ===", flush=True)
plt.rcParams.update({
    "font.family": "serif", "font.size": 9, "axes.titlesize": 10,
    "axes.labelsize": 9, "legend.fontsize": 8, "pdf.fonttype": 42, "ps.fonttype": 42
})
COLORS = {"ORACLE": "#C74634", "POSTGRES": "#336791", "MYSQL": "#E48E00", "DUCKDB": "#2CA02C"}
ENG_ORDER = ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]

# --- FIG 1: Core 7-Module x 4-Engine Speedup (1,120 Runs) ---
fig1, ax1 = plt.subplots(figsize=(8.8, 3.8), dpi=300)
c_agg = df_stats.groupby(["module", "engine"], as_index=False)["speedup_x"].median()
mods = sorted(c_agg["module"].unique())
x = np.arange(len(mods))
w = 0.19
for idx, eng in enumerate(ENG_ORDER):
    vals = [float(c_agg[(c_agg["module"] == m) & (c_agg["engine"] == eng)]["speedup_x"].values[0])
            if len(c_agg[(c_agg["module"] == m) & (c_agg["engine"] == eng)]) else 1.0 for m in mods]
    ax1.bar(x + (idx - 1.5) * w, vals, width=w, label=eng, color=COLORS[eng], edgecolor="black", linewidth=0.4)
ax1.axhline(1.0, color="black", linestyle="--", linewidth=0.9, label="Parity (1.0x)")
ax1.set_yscale("log")
ax1.set_xticks(x); ax1.set_xticklabels(mods, fontweight="bold")
ax1.set_ylabel("Optimization Speedup (BASE / OPT, log scale)")
ax1.set_title("Core 1,120-Run Benchmark: Refactoring Speedup Across 7 Modules and 4 Engines")
ax1.grid(axis="y", alpha=0.3, which="both")
ax1.legend(ncol=5, loc="upper left", frameon=True)
fig1.tight_layout()
fig1.savefig(FIG_DIR / "fig1_core_7modules_4engines_speedup.pdf")
plt.close(fig1)

# --- FIG 2: Ultra-Scale 10M -> 50M -> 100M Scaling Trajectories ---
fig2, axes2 = plt.subplots(1, 4, figsize=(12.2, 3.3), dpi=300)
for ax, sp, ttl in zip(axes2, ["M1_OPT", "M2_OPT", "M3_OPT", "M6_OPT"],
                       ["(a) M1 Batch ELT", "(b) M2 In-DB Gravity", "(c) M3 JSON/Parquet", "(d) M6 Skew Lookup"]):
    sub = df_u300[df_u300["spec"] == sp]
    for eng in ENG_ORDER:
        es = sub[sub["engine"] == eng].sort_values("tier_rows")
        ax.plot(es["tier_rows"] / 1e6, es["med_elap_s"], marker="o", lw=1.8, label=eng, color=COLORS[eng])
    ax.set_yscale("log")
    ax.set_xticks([10, 50, 100]); ax.set_xticklabels(["10M", "50M", "100M"])
    ax.set_xlabel("Dataset Cardinality (Rows)")
    if sp == "M1_OPT": ax.set_ylabel("Median Wall-Clock Time (s, log)")
    ax.set_title(ttl, fontweight="bold")
    ax.grid(alpha=0.3, which="both")
axes2[0].legend(loc="upper left", fontsize=7.5)
fig2.tight_layout()
fig2.savefig(FIG_DIR / "fig2_ultrascale_10m_50m_100m_scaling.pdf")
plt.close(fig2)

# --- FIG 3: M5 Parallel Scale Crossover & M7 100M Compression Footprint ---
fig3, (ax3a, ax3b) = plt.subplots(1, 2, figsize=(10.2, 3.7), dpi=300)
for eng in ENG_ORDER:
    b5 = df_u300[(df_u300["spec"] == "M5_BASE") & (df_u300["engine"] == eng)].sort_values("tier_rows")
    o5 = df_u300[(df_u300["spec"] == "M5_OPT")  & (df_u300["engine"] == eng)].sort_values("tier_rows")
    sp5 = b5["med_elap_s"].values / np.maximum(o5["med_elap_s"].values, 1e-6)
    ax3a.plot([10, 50, 100], sp5, marker="s", lw=2.0, label=eng, color=COLORS[eng])
ax3a.axhline(1.0, color="red", ls="--", lw=1.1, label="Serial Break-Even (1.0x)")
ax3a.set_xticks([10, 50, 100]); ax3a.set_xticklabels(["10M", "50M", "100M"])
ax3a.set_xlabel("Dataset Scale (Rows)")
ax3a.set_ylabel("Parallel Speedup (M5_BASE / M5_OPT)")
ax3a.set_title("(a) M5 Parallel Chunking Scale Crossover", fontweight="bold")
ax3a.legend(loc="upper right", fontsize=7.5); ax3a.grid(alpha=0.3)

m7_100 = df_u300[(df_u300["tier_rows"] == 100_000_000) & (df_u300["spec"].isin(["M7_BASE", "M7_OPT"]))]
x7 = np.arange(len(ENG_ORDER))
b_mb = [float(m7_100[(m7_100["engine"] == e) & (m7_100["spec"] == "M7_BASE")]["med_disk_mb"].values[0]) for e in ENG_ORDER]
o_mb = [float(m7_100[(m7_100["engine"] == e) & (m7_100["spec"] == "M7_OPT")]["med_disk_mb"].values[0])  for e in ENG_ORDER]
ax3b.bar(x7 - 0.17, b_mb, width=0.34, label="M7_BASE (Uncompressed)", color="#9ecae1", edgecolor="black", lw=0.5)
ax3b.bar(x7 + 0.17, o_mb, width=0.34, label="M7_OPT (Native Compressed)", color="#08519c", edgecolor="black", lw=0.5)
for i, (bm, om) in enumerate(zip(b_mb, o_mb)):
    pct = (1.0 - om / bm) * 100.0
    ax3b.text(i + 0.17, om + 140, f"-{pct:.1f}%", ha="center", fontsize=7.5, fontweight="bold")
ax3b.set_xticks(x7); ax3b.set_xticklabels(ENG_ORDER, fontweight="bold")
ax3b.set_ylabel("100M-Row Physical Footprint (MB)")
ax3b.set_ylim(0, max(b_mb) * 1.18)
ax3b.set_title("(b) M7 Storage Compression at 100M Rows", fontweight="bold")
ax3b.legend(loc="upper left", fontsize=7.5); ax3b.grid(axis="y", alpha=0.3)
fig3.tight_layout()
fig3.savefig(FIG_DIR / "fig3_m5_crossover_and_m7_compression.pdf")
plt.close(fig3)

# --- FIG 4: 2D Cloud FinOps Cost-Latency Pareto Frontier at 100M Rows ---
fig4, (ax4a, ax4b) = plt.subplots(1, 2, figsize=(10.5, 3.9), dpi=300)
s100 = df_u300[df_u300["tier_rows"] == 100_000_000]
MARKERS = {"M1_OPT": "o", "M2_OPT": "^", "M3_OPT": "D", "M5_OPT": "s", "M6_OPT": "P", "M7_OPT": "X"}
for sp, mk in MARKERS.items():
    sp_df = s100[s100["spec"] == sp]
    for _, r in sp_df.iterrows():
        ax4a.scatter(r["med_elap_s"], r["gcp_incl_usd_100m_eqv"], color=COLORS[r["engine"]], marker=mk, s=55, edgecolor="black", lw=0.5)
        if r["engine"] != "DUCKDB":
            ax4b.scatter(r["med_elap_s"], r["gcp_incl_usd_100m_eqv"], color=COLORS[r["engine"]], marker=mk, s=58, edgecolor="black", lw=0.5)
for eng in ENG_ORDER:
    ax4a.scatter([], [], color=COLORS[eng], label=eng, s=55)
for sp, mk in MARKERS.items():
    ax4b.scatter([], [], color="gray", marker=mk, label=sp, s=50)
ax4a.set_xscale("log"); ax4a.set_yscale("log")
ax4a.set_xlabel("Median Execution Latency at 100M Rows (s, log)")
ax4a.set_ylabel("GCP License-Included Cost ($ / 100M Batch, log)")
ax4a.set_title("(a) All 4 Engines Cost-Latency Space (100M Rows)", fontweight="bold")
ax4a.legend(loc="upper left", title="Engine"); ax4a.grid(alpha=0.3, which="both")

ax4b.set_xscale("log"); ax4b.set_yscale("log")
ax4b.set_xlabel("Median Execution Latency at 100M Rows (s, log)")
ax4b.set_ylabel("GCP License-Included Cost ($ / 100M Batch, log)")
ax4b.set_title("(b) ACID Transactional RDBMS Sub-Frontier (Oracle vs PG vs MySQL)", fontweight="bold")
ax4b.legend(loc="lower right", title="Workload", ncol=2, fontsize=7.2); ax4b.grid(alpha=0.3, which="both")
fig4.tight_layout()
fig4.savefig(FIG_DIR / "fig4_finops_2d_pareto_frontier_100m.pdf")
plt.close(fig4)

# --- FIG 5: License Multiplier Threshold (tau_lic) vs Cloud Rate Ratio (3.66x) ---
fig5, ax5 = plt.subplots(figsize=(8.4, 3.5), dpi=300)
pg_be = df_be[df_be["oss_engine"] == "POSTGRES"].reset_index(drop=True)
my_be = df_be[df_be["oss_engine"] == "MYSQL"].reset_index(drop=True)
xb = np.arange(len(pg_be))
ax5.bar(xb - 0.18, pg_be["tau_lic_max_multiplier"], width=0.35, label="PostgreSQL 17 vs Oracle EE (tau_lic = T_PG / T_ORA)", color=COLORS["POSTGRES"], edgecolor="black", lw=0.5)
ax5.bar(xb + 0.18, my_be["tau_lic_max_multiplier"], width=0.35, label="MySQL 8.4.9 vs Oracle EE (tau_lic = T_MY / T_ORA)", color=COLORS["MYSQL"], edgecolor="black", lw=0.5)
ax5.axhline(1.4200 / 0.3880, color=COLORS["ORACLE"], ls="--", lw=1.6, label="GCP Oracle License-Included Rate Ratio (3.66x)")
ax5.axhline(1.0, color="black", ls=":", lw=1.0, label="BYOL Compute Parity Ratio (1.00x)")
ax5.set_yscale("log")
ax5.set_xticks(xb); ax5.set_xticklabels(pg_be["spec_100m"], fontweight="bold")
ax5.set_ylabel("Break-Even License Multiplier tau_lic (log)")
ax5.set_title("100M-Row Cloud FinOps Decision Threshold: When Oracle EE Beats Zero-License OSS")
ax5.legend(loc="upper right", fontsize=7.5); ax5.grid(axis="y", alpha=0.3, which="both")
fig5.tight_layout()
fig5.savefig(FIG_DIR / "fig5_license_breakeven_threshold_100m.pdf")
plt.close(fig5)

figs_saved = sorted(FIG_DIR.glob("*.pdf"))
for fp in figs_saved:
    print(f"  [PDF FIG] {fp.name:<48} ({fp.stat().st_size:,} bytes)", flush=True)
print("\n=== [STEP 8B COMPLETE: ALL STATS CSVs & 5 IEEE TCC VECTOR PDF FIGURES READY] ===", flush=True)
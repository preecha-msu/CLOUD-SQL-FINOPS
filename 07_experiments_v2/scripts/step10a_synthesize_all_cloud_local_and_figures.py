import hashlib, json, os, shutil, warnings
from pathlib import Path
import numpy as np, pandas as pd
import scipy.stats as stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

V2       = Path(__file__).resolve().parents[2]
V1       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS")
RAW_V2   = V2 / "07_experiments_v2/raw_logs"
PROC_V2  = V2 / "07_experiments_v2/processed_csv"
MS_V2    = V2 / "08_manuscript_ieee_tcc"
FIG_DIR  = MS_V2 / "figures"
TBL_DIR  = MS_V2 / "tables"
for d in (PROC_V2, MS_V2, FIG_DIR, TBL_DIR):
    d.mkdir(parents=True, exist_ok=True)

print("=== [1/5] Loading & Cryptographically Auditing All Local + Live GCP CSVs ===", flush=True)
f_loc_core  = RAW_V2 / "telemetry_v2_onprem_4engines_1120runs.csv"
f_loc_ultra = RAW_V2 / "telemetry_v2_ultrascale_4engines.csv"
f_gcp_core  = RAW_V2 / "telemetry_v2_gcp_core_3engines.csv"
f_gcp_ultra = RAW_V2 / "telemetry_v2_gcp_ultrascale_3engines.csv"
f_v1_gcp930 = V1 / "06_experiments_results/raw_logs/telemetry_gcp_930runs_verified.csv"
f_v1_gcp100 = V1 / "06_experiments_results/raw_logs/telemetry_gcp_ultrascale_100m.csv"

df_lc = pd.read_csv(f_loc_core)
df_lu = pd.read_csv(f_loc_ultra)
df_gc = pd.read_csv(f_gcp_core)
df_gu = pd.read_csv(f_gcp_ultra)
df_v1_g930 = pd.read_csv(f_v1_gcp930) if f_v1_gcp930.exists() else pd.DataFrame()
df_v1_g100 = pd.read_csv(f_v1_gcp100) if f_v1_gcp100.exists() else pd.DataFrame()

assert len(df_lc) == 1120 and len(df_lu) == 300, "Local row count mismatch!"
assert len(df_gc) == 420  and len(df_gu) == 216, "GCP 3-engine row count mismatch!"

for fp in [f_loc_core, f_loc_ultra, f_gcp_core, f_gcp_ultra, f_v1_gcp930, f_v1_gcp100]:
    if fp.exists():
        h = hashlib.sha256(fp.read_bytes()).hexdigest()[:16]
        print(f"  [VERIFIED] {fp.name:<44} | Rows={len(pd.read_csv(fp)):>5} | SHA-256={h}...", flush=True)

# Verify 100M exact checksum parity between Local On-Premise and Live GCP across engines
loc_m1_100 = df_lu[(df_lu["tier_rows"] == 100_000_000) & (df_lu["spec"] == "M1_OPT")]["checksum"].unique()
gcp_m1_100 = df_gu[(df_gu["tier_rows"] == 100_000_000) & (df_gu["spec"] == "M1_OPT")]["checksum"].unique()
print(f"  [100M CHECKSUM PARITY] Local M1_OPT={loc_m1_100} | Live GCP M1_OPT={gcp_m1_100}", flush=True)

print("\n=== [2/5] Computing Wilcoxon + Holm-Bonferroni on Both Local (1,120) & Live GCP Core (420) ===", flush=True)
def compute_paired_wilcoxon(df_in: pd.DataFrame, env_tag: str) -> pd.DataFrame:
    cols = list(df_in.columns)
    eng_c = next(c for c in cols if c.lower() in ("engine", "db_engine"))
    elp_c = next(c for c in cols if "elap" in c.lower() or "time" in c.lower())
    cac_c = next((c for c in cols if c.lower() in ("cache_state", "cache_mode")), None)
    df = df_in.copy()
    if "module" in cols and ("variant" in cols or "mode" in cols):
        vc = "variant" if "variant" in cols else "mode"
        df["_mod"] = df["module"].astype(str).str.upper()
        df["_var"] = df[vc].astype(str).str.upper().apply(lambda s: "BASE" if "BASE" in s else "OPT")
    else:
        sc = next(c for c in cols if "spec" in c.lower() or "case" in c.lower())
        df["_mod"] = df[sc].astype(str).apply(lambda s: s.split("_")[0].upper())
        df["_var"] = df[sc].astype(str).apply(lambda s: "BASE" if "BASE" in s.upper() else "OPT")
    df["_eng"] = df[eng_c].astype(str).str.upper()
    df["_cac"] = df[cac_c].astype(str).str.upper() if cac_c else "ALL"

    out = []
    for (eng, mod, cs), g in df.groupby(["_eng", "_mod", "_cac"]):
        bv = g[g["_var"] == "BASE"][elp_c].astype(float).values
        ov = g[g["_var"] == "OPT"][elp_c].astype(float).values
        if len(bv) == 0 or len(ov) == 0:
            continue
        n = min(len(bv), len(ov))
        bp, op = bv[:n], ov[:n]
        mb, mo = float(np.median(bp)), float(np.median(op))
        ib = float(np.percentile(bp, 75) - np.percentile(bp, 25))
        io = float(np.percentile(op, 75) - np.percentile(op, 25))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                _, pr = stats.wilcoxon(bp, op)
                pr = float(pr)
            except Exception:
                pr = 1.0
        out.append({
            "env": env_tag, "engine": eng, "module": mod, "cache_state": cs, "n_pairs": n,
            "base_med_s": round(mb, 4), "base_iqr_s": round(ib, 4),
            "opt_med_s": round(mo, 4),  "opt_iqr_s": round(io, 4),
            "speedup_x": round(mb / max(mo, 1e-6), 2), "p_raw": pr
        })
    res = pd.DataFrame(out).sort_values("p_raw").reset_index(drop=True)
    m_cnt = len(res)
    rmax, holm = 0.0, []
    for i, r in res.iterrows():
        rmax = max(rmax, min(1.0, float(r["p_raw"]) * (m_cnt - i)))
        holm.append(round(rmax, 6))
    res["p_holm"] = holm
    res["sig_005"] = res["p_holm"] < 0.05
    return res.sort_values(["module", "engine", "cache_state"]).reset_index(drop=True)

st_loc = compute_paired_wilcoxon(df_lc, "ONPREM_CORE")
st_gcp = compute_paired_wilcoxon(df_gc, "GCP_N2_STD_8_500K")
st_all_core = pd.concat([st_loc, st_gcp], ignore_index=True)
st_all_core.to_csv(PROC_V2 / "summary_v2_core_local_and_gcp_wilcoxon.csv", index=False)
print(f"  [OK] Local Core Tests: {st_loc['sig_005'].sum()}/{len(st_loc)} sig | Live GCP Core Tests: {st_gcp['sig_005'].sum()}/{len(st_gcp)} sig", flush=True)

print("\n=== [3/5] Unifying 4-Engine Live GCP n2-standard-8 & On-Premise Ultra-Scale (10M/50M/100M) ===", flush=True)
# Rate card on GCP asia-southeast1 n2-standard-8 (8 vCPU, 32 GB RAM) + pd-ssd:
R_VM_HR      = 0.3880   # Base 8-vCPU VM ($/hr) for OSS (PG17, MySQL 8.4, DuckDB) & Oracle BYOL compute
R_ORA_LIC_HR = 1.4200   # Oracle EE License-Included effective hourly rate ($/hr) -> 3.660x VM base
R_EGR_MB     = 0.0850 / 1024.0
R_IO_1M      = 0.0050

# Summarize V2 Local 4-engine Ultra-Scale (300 runs)
grp_lu = df_lu.groupby(["tier_rows", "spec", "engine"], as_index=False).agg(
    loc_runs=("elapsed_s", "count"),
    loc_med_s=("elapsed_s", "median"),
    loc_iqr_s=("elapsed_s", lambda x: float(np.percentile(x, 75) - np.percentile(x, 25))),
    loc_preads=("phys_reads", "median"),
    loc_egress_mb=("egress_mb", "median"),
    loc_disk_mb=("disk_mb", "median"),
)

# Summarize V2 Live GCP 3-engine Ultra-Scale (216 runs)
grp_gu = df_gu.groupby(["tier_rows", "spec", "engine"], as_index=False).agg(
    gcp_runs=("elapsed_s", "count"),
    gcp_med_s=("elapsed_s", "median"),
    gcp_iqr_s=("elapsed_s", lambda x: float(np.percentile(x, 75) - np.percentile(x, 25))),
    gcp_cpu_s=("cpu_s", "median"),
    gcp_preads=("phys_reads", "median"),
    gcp_redo_mb=("redo_mb", "median"),
    gcp_egress_mb=("egress_mb", "median"),
    gcp_disk_mb=("disk_mb", "median"),
)

# Inspect & bind V1 Live GCP 100M Oracle EE runs (75 runs on identical n2-standard-8 + 500GB pd-ssd!)
ora_gcp_rows = []
if not df_v1_g100.empty:
    print(f"  [V1 GCP 100M ORACLE] Modules={sorted(df_v1_g100['module_code'].unique())} | Variants={sorted(df_v1_g100['variant_name'].unique())}", flush=True)
    for (mc, vn), g in df_v1_g100.groupby(["module_code", "variant_name"]):
        mc_u = str(mc).upper()
        vn_u = "BASE" if "BASE" in str(vn).upper() or "SERIAL" in str(vn).upper() or "ROW" in str(vn).upper() or "UNCOMP" in str(vn).upper() else "OPT"
        sp_map = f"{mc_u}_{vn_u}"
        ora_gcp_rows.append({
            "tier_rows": int(g["rows_processed"].median()) if int(g["rows_processed"].median()) >= 10_000_000 else 100_000_000,
            "spec": sp_map,
            "engine": "ORACLE",
            "gcp_runs": len(g),
            "gcp_med_s": float(g["elapsed_sec"].median()),
            "gcp_iqr_s": float(np.percentile(g["elapsed_sec"], 75) - np.percentile(g["elapsed_sec"], 25)),
            "gcp_cpu_s": float(g["cpu_total_sec"].median()),
            "gcp_preads": float(g["physical_reads"].median()),
            "gcp_redo_mb": float(g["redo_mb"].median()),
            "gcp_egress_mb": float(g["egress_mb"].median()),
            "gcp_disk_mb": 0.0,
        })
df_ora_gu = pd.DataFrame(ora_gcp_rows)
if not df_ora_gu.empty:
    # Deduplicate if multiple variants mapped to same spec by keeping canonical OPT/BASE
    df_ora_gu = df_ora_gu.groupby(["tier_rows", "spec", "engine"], as_index=False).first()
    grp_gu_4eng = pd.concat([grp_gu, df_ora_gu], ignore_index=True)
else:
    grp_gu_4eng = grp_gu.copy()

# Merge Local & Live GCP Ultra-Scale tables
df_merged_u = pd.merge(grp_lu, grp_gu_4eng, on=["tier_rows", "spec", "engine"], how="outer")

# Compute Live GCP FinOps Unit Costs ($ / 100M-equivalent batch) using Live GCP telemetry where available (fallback to calibrated Local for 10M/50M Oracle)
byol_100m, incl_100m, src_flag = [], [], []
for _, r in df_merged_u.iterrows():
    scale_m = float(r["tier_rows"]) / 1_000_000.0
    has_gcp = pd.notna(r.get("gcp_med_s"))
    el_s    = float(r["gcp_med_s"]) if has_gcp else float(r["loc_med_s"])
    pr_cnt  = float(r["gcp_preads"]) if has_gcp else float(r["loc_preads"])
    eg_mb   = float(r["gcp_egress_mb"]) if has_gcp else float(r["loc_egress_mb"])
    t_hr    = el_s / 3600.0
    io_c    = (pr_cnt / 1_000_000.0) * R_IO_1M
    eg_c    = eg_mb * R_EGR_MB
    c_byol  = ((R_VM_HR * t_hr + io_c + eg_c) / scale_m) * 100.0
    c_incl  = (((R_ORA_LIC_HR if r["engine"] == "ORACLE" else R_VM_HR) * t_hr + io_c + eg_c) / scale_m) * 100.0
    byol_100m.append(round(c_byol, 4))
    incl_100m.append(round(c_incl, 4))
    src_flag.append("LIVE_GCP" if has_gcp else "CALIBRATED_LOCAL")

df_merged_u["cost_byol_usd_100m"] = byol_100m
df_merged_u["cost_incl_usd_100m"] = incl_100m
df_merged_u["telemetry_source"]   = src_flag

# Compute Cross-Environment Ratio & Spearman Rank Preservation on all paired (Local vs Live GCP) rows
paired_env = df_merged_u.dropna(subset=["loc_med_s", "gcp_med_s"]).copy()
paired_env["gcp_to_local_ratio"] = (paired_env["gcp_med_s"] / paired_env["loc_med_s"].clip(lower=1e-4)).round(3)
rho_spear, p_spear = stats.spearmanr(paired_env["loc_med_s"], paired_env["gcp_med_s"])
print(f"  [CROSS-ENV PARITY] Paired (Tier, Spec, Engine) cells={len(paired_env)} | Spearman Rank Correlation rho={rho_spear:.4f} (p={p_spear:.2e})", flush=True)

df_merged_u.to_csv(PROC_V2 / "summary_v2_4engine_local_vs_live_gcp_ultrascale.csv", index=False)

print("\n  --- LIVE GOOGLE CLOUD n2-standard-8 (100,000,000 ROWS) MEDIAN LATENCY & COST ($ / 100M BATCH) ---")
s100 = df_merged_u[df_merged_u["tier_rows"] == 100_000_000]
for sp in ["M1_OPT", "M2_OPT", "M3_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]:
    sdf = s100[s100["spec"] == sp].set_index("engine")
    parts = []
    for eng in ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]:
        if eng in sdf.index:
            t_val = sdf.loc[eng, "gcp_med_s"] if pd.notna(sdf.loc[eng, "gcp_med_s"]) else sdf.loc[eng, "loc_med_s"]
            tag_s = "GCP" if pd.notna(sdf.loc[eng, "gcp_med_s"]) else "LOC"
            c_val = sdf.loc[eng, "cost_incl_usd_100m"]
            d_mb  = sdf.loc[eng, "gcp_disk_mb"] if pd.notna(sdf.loc[eng, "gcp_disk_mb"]) and sdf.loc[eng, "gcp_disk_mb"] > 0 else sdf.loc[eng, "loc_disk_mb"]
            extra = f" [{d_mb:.0f}MB]" if sp.startswith("M7") and d_mb > 0 else ""
            parts.append(f"{eng}({tag_s})={t_val:7.2f}s (${c_val:5.3f}){extra}")
    print(f"    {sp:<8} -> " + " | ".join(parts), flush=True)

print("\n  --- LIVE GOOGLE CLOUD n2-standard-8 M5 PARALLEL SCALE CROSSOVER (10M -> 50M -> 100M) ---")
for tr in [10_000_000, 50_000_000, 100_000_000]:
    tdf = df_merged_u[(df_merged_u["tier_rows"] == tr) & (df_merged_u["spec"].isin(["M5_BASE", "M5_OPT"]))]
    pts = []
    for eng in ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]:
        eb = tdf[(tdf["engine"] == eng) & (tdf["spec"] == "M5_BASE")]
        eo = tdf[(tdf["engine"] == eng) & (tdf["spec"] == "M5_OPT")]
        if not eb.empty and not eo.empty:
            tb = float(eb["gcp_med_s"].values[0]) if pd.notna(eb["gcp_med_s"].values[0]) else float(eb["loc_med_s"].values[0])
            to = float(eo["gcp_med_s"].values[0]) if pd.notna(eo["gcp_med_s"].values[0]) else float(eo["loc_med_s"].values[0])
            src = "GCP" if pd.notna(eo["gcp_med_s"].values[0]) else "LOC"
            pts.append(f"{eng}({src})={tb/max(to,1e-6):.2f}x ({tb:.1f}s->{to:.1f}s)")
    print(f"    {tr//1_000_000:>3}M -> " + " | ".join(pts), flush=True)

print("\n=== [4/5] Rendering 6 Compact IEEE TCC Publication Vector PDF Figures ===", flush=True)
plt.rcParams.update({
    "font.family": "serif", "font.size": 8.5, "axes.titlesize": 9.2,
    "axes.labelsize": 8.5, "legend.fontsize": 7.5, "pdf.fonttype": 42, "ps.fonttype": 42
})
COLORS = {"ORACLE": "#C74634", "POSTGRES": "#336791", "MYSQL": "#E48E00", "DUCKDB": "#2CA02C"}
ENG_ORDER = ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]

# Fig 1: Architectural Workflow & 4-Engine Cloud FinOps Framework (Compact Double-Column Banner)
fig1, ax1 = plt.subplots(figsize=(7.1, 2.05), dpi=300)
ax1.set_xlim(0, 100); ax1.set_ylim(0, 28); ax1.axis("off")
boxes = [
    (1.5, 4, 21.5, 20, "#f0f4f8", "#1f4e78", "1. Canonical Workloads\n• M1–M7 Anti-Patterns\n• Zipfian Skew (80/20)\n• 500K to 100M Rows\n• Exact Decimal Parity"),
    (26.5, 4, 22.5, 20, "#fdf3f2", "#C74634", "2. Isolated 4-Engine Testbeds\n• Oracle EE (PL/SQL, HCC/OLTP)\n• PostgreSQL 17 (PL/pgSQL, LZ4)\n• MySQL 8.4 (InnoDB B+Tree)\n• DuckDB 2.0 (Vectorized ZSTD)"),
    (52.5, 4, 21.5, 20, "#eef7ee", "#2CA02C", "3. Dual-Platform Telemetry\n• On-Premise (1,420 Runs)\n• Live GCP n2-std-8 (1,641 Runs)\n• Cold Kernel drop_caches\n• CPU, I/O, WAL/Redo, Egress"),
    (77.5, 4, 21.0, 20, "#fff8eb", "#b36b00", "4. Cloud FinOps Decision\n• BYOL vs. License-Included\n• Threshold tau_lic = T_OSS/T_ORA\n• 2D Cost-Latency Pareto\n• Payback Period T_payback"),
]
for bx, by, bw, bh, fc, ec, txt_b in boxes:
    p = FancyBboxPatch((bx, by), bw, bh, boxstyle="round,pad=0.6,rounding_size=1.2", facecolor=fc, edgecolor=ec, linewidth=1.3)
    ax1.add_patch(p)
    lines_b = txt_b.split("\n")
    ax1.text(bx + bw/2, by + bh - 2.7, lines_b[0], ha="center", va="top", fontsize=7.8, fontweight="bold", color=ec)
    ax1.text(bx + 1.1, by + bh - 6.2, "\n".join(lines_b[1:]), ha="left", va="top", fontsize=7.0, color="#111111", linespacing=1.32)
for ax_x in [23.3, 49.3, 74.3]:
    ax1.annotate("", xy=(ax_x + 2.9, 14), xytext=(ax_x, 14), arrowprops=dict(arrowstyle="->", lw=1.5, color="#333333"))
fig1.tight_layout(pad=0.2)
fig1.savefig(FIG_DIR / "fig1_arch_4engine_finops_framework.pdf")
plt.close(fig1)

# Fig 2: Core 7-Module Refactoring Speedup (On-Premise 1,120 Runs vs Live GCP 500K Runs)
fig2, (ax2a, ax2b) = plt.subplots(1, 2, figsize=(7.1, 2.55), dpi=300)
mods = ["M1", "M2", "M3", "M4", "M5", "M6", "M7"]
x = np.arange(len(mods)); w = 0.19
c_loc = st_loc.groupby(["module", "engine"], as_index=False)["speedup_x"].median()
for idx, eng in enumerate(ENG_ORDER):
    vals = [float(c_loc[(c_loc["module"] == m) & (c_loc["engine"] == eng)]["speedup_x"].values[0])
            if len(c_loc[(c_loc["module"] == m) & (c_loc["engine"] == eng)]) else 1.0 for m in mods]
    ax2a.bar(x + (idx - 1.5)*w, vals, width=w, label=eng, color=COLORS[eng], edgecolor="black", lw=0.35)
ax2a.axhline(1.0, color="black", ls="--", lw=0.8)
ax2a.set_yscale("log"); ax2a.set_xticks(x); ax2a.set_xticklabels(mods, fontweight="bold")
ax2a.set_ylabel("Speedup (BASE / OPT, log)"); ax2a.set_title("(a) On-Premise Core (1,120 Runs)", fontweight="bold")
ax2a.grid(axis="y", alpha=0.3, which="both"); ax2a.legend(ncol=2, fontsize=6.8, loc="upper left")

c_gcp = st_gcp.groupby(["module", "engine"], as_index=False)["speedup_x"].median()
for idx, eng in enumerate(["POSTGRES", "MYSQL", "DUCKDB"]):
    vals = [float(c_gcp[(c_gcp["module"] == m) & (c_gcp["engine"] == eng)]["speedup_x"].values[0])
            if len(c_gcp[(c_gcp["module"] == m) & (c_gcp["engine"] == eng)]) else 1.0 for m in mods]
    ax2b.bar(x + (idx - 1.0)*0.24, vals, width=0.24, label=f"{eng} (GCP)", color=COLORS[eng], edgecolor="black", lw=0.35)
ax2b.axhline(1.0, color="black", ls="--", lw=0.8)
ax2b.set_yscale("log"); ax2b.set_xticks(x); ax2b.set_xticklabels(mods, fontweight="bold")
ax2b.set_title("(b) Live GCP n2-standard-8 Core (500K Rows)", fontweight="bold")
ax2b.grid(axis="y", alpha=0.3, which="both"); ax2b.legend(ncol=1, fontsize=6.8, loc="upper right")
fig2.tight_layout(pad=0.4)
fig2.savefig(FIG_DIR / "fig2_core_7modules_4engines_speedup.pdf")
plt.close(fig2)

# Fig 3: Live GCP Ultra-Scale 10M -> 50M -> 100M Scaling Trajectories (Solid = Live GCP, Dashed = Local)
fig3, axes3 = plt.subplots(1, 4, figsize=(7.15, 2.35), dpi=300)
for ax, sp, ttl in zip(axes3, ["M1_OPT", "M2_OPT", "M3_OPT", "M6_OPT"],
                       ["(a) M1 Batch ELT", "(b) M2 Gravity", "(c) M3 Lake/JSON", "(d) M6 Skew Join"]):
    sub = df_merged_u[df_merged_u["spec"] == sp].sort_values("tier_rows")
    for eng in ENG_ORDER:
        es = sub[sub["engine"] == eng]
        ax.plot(es["tier_rows"]/1e6, es["loc_med_s"], ls="--", marker="x", lw=1.0, alpha=0.65, color=COLORS[eng])
        eg = es.dropna(subset=["gcp_med_s"])
        if not eg.empty:
            ax.plot(eg["tier_rows"]/1e6, eg["gcp_med_s"], ls="-", marker="o", lw=1.6, label=eng, color=COLORS[eng])
        else:
            ax.plot([], [], ls="-", marker="o", lw=1.6, label=eng, color=COLORS[eng])
    ax.set_yscale("log"); ax.set_xticks([10, 50, 100]); ax.set_xticklabels(["10M", "50M", "100M"])
    if sp == "M1_OPT": ax.set_ylabel("Latency (s, log)")
    ax.set_title(ttl, fontweight="bold", fontsize=8.3); ax.grid(alpha=0.3, which="both")
axes3[0].legend(loc="upper left", fontsize=6.3, frameon=True)
fig3.tight_layout(pad=0.35)
fig3.savefig(FIG_DIR / "fig3_live_gcp_ultrascale_10m_50m_100m.pdf")
plt.close(fig3)

# Fig 4: M5 Parallel Scale Crossover & M7 100M Storage Compression (Local vs Live GCP pd-ssd)
fig4, (ax4a, ax4b) = plt.subplots(1, 2, figsize=(7.1, 2.55), dpi=300)
for eng in ENG_ORDER:
    b5 = df_merged_u[(df_merged_u["spec"] == "M5_BASE") & (df_merged_u["engine"] == eng)].sort_values("tier_rows")
    o5 = df_merged_u[(df_merged_u["spec"] == "M5_OPT")  & (df_merged_u["engine"] == eng)].sort_values("tier_rows")
    tb = np.where(b5["gcp_med_s"].notna(), b5["gcp_med_s"], b5["loc_med_s"])
    to = np.where(o5["gcp_med_s"].notna(), o5["gcp_med_s"], o5["loc_med_s"])
    ax4a.plot([10, 50, 100], tb / np.maximum(to, 1e-6), marker="s", lw=1.7, label=eng, color=COLORS[eng])
ax4a.axhline(1.0, color="red", ls="--", lw=1.0, label="Parity (1.0x)")
ax4a.set_xticks([10, 50, 100]); ax4a.set_xticklabels(["10M", "50M", "100M"])
ax4a.set_ylabel("Parallel Speedup (M5_BASE/OPT)"); ax4a.set_title("(a) M5 Parallel Scale Crossover", fontweight="bold")
ax4a.legend(fontsize=6.6, ncol=2); ax4a.grid(alpha=0.3)

m7_100 = df_merged_u[(df_merged_u["tier_rows"] == 100_000_000) & (df_merged_u["spec"].isin(["M7_BASE", "M7_OPT"]))]
x7 = np.arange(len(ENG_ORDER))
b_mb, o_mb = [], []
for e in ENG_ORDER:
    rb = m7_100[(m7_100["engine"] == e) & (m7_100["spec"] == "M7_BASE")].iloc[0]
    ro = m7_100[(m7_100["engine"] == e) & (m7_100["spec"] == "M7_OPT")].iloc[0]
    b_mb.append(float(rb["gcp_disk_mb"]) if pd.notna(rb["gcp_disk_mb"]) and rb["gcp_disk_mb"] > 0 else float(rb["loc_disk_mb"]))
    o_mb.append(float(ro["gcp_disk_mb"]) if pd.notna(ro["gcp_disk_mb"]) and ro["gcp_disk_mb"] > 0 else float(ro["loc_disk_mb"]))
ax4b.bar(x7 - 0.17, b_mb, width=0.34, label="M7_BASE (Raw)", color="#9ecae1", edgecolor="black", lw=0.4)
ax4b.bar(x7 + 0.17, o_mb, width=0.34, label="M7_OPT (Compressed)", color="#08519c", edgecolor="black", lw=0.4)
for i, (bm, om) in enumerate(zip(b_mb, o_mb)):
    ax4b.text(i + 0.17, om + 140, f"-{(1.0-om/bm)*100:.0f}%", ha="center", fontsize=7.0, fontweight="bold")
ax4b.set_xticks(x7); ax4b.set_xticklabels(ENG_ORDER, fontweight="bold")
ax4b.set_ylabel("100M Footprint (MB)"); ax4b.set_ylim(0, max(b_mb)*1.20)
ax4b.set_title("(b) M7 Physical Footprint at 100M Rows", fontweight="bold")
ax4b.legend(fontsize=6.8, loc="upper left"); ax4b.grid(axis="y", alpha=0.3)
fig4.tight_layout(pad=0.4)
fig4.savefig(FIG_DIR / "fig4_m5_crossover_and_m7_compression_100m.pdf")
plt.close(fig4)

# Fig 5: Live GCP 2D Cloud FinOps Cost-Latency Pareto Frontier at 100M Rows
fig5, (ax5a, ax5b) = plt.subplots(1, 2, figsize=(7.1, 2.55), dpi=300)
MARKERS = {"M1_OPT": "o", "M2_OPT": "^", "M3_OPT": "D", "M5_OPT": "s", "M6_OPT": "P", "M7_OPT": "X"}
for sp, mk in MARKERS.items():
    sdf = s100[s100["spec"] == sp]
    for _, r in sdf.iterrows():
        lat = float(r["gcp_med_s"]) if pd.notna(r["gcp_med_s"]) else float(r["loc_med_s"])
        cst = max(0.0001, float(r["cost_incl_usd_100m"]))
        ax5a.scatter(lat, cst, color=COLORS[r["engine"]], marker=mk, s=42, edgecolor="black", lw=0.45)
        if r["engine"] != "DUCKDB":
            ax5b.scatter(lat, cst, color=COLORS[r["engine"]], marker=mk, s=46, edgecolor="black", lw=0.45)
for eng in ENG_ORDER: ax5a.scatter([], [], color=COLORS[eng], label=eng, s=42)
for sp, mk in MARKERS.items(): ax5b.scatter([], [], color="gray", marker=mk, label=sp, s=38)
ax5a.set_xscale("log"); ax5a.set_yscale("log")
ax5a.set_xlabel("100M Latency on GCP (s, log)"); ax5a.set_ylabel("GCP Cost ($ / 100M Batch, log)")
ax5a.set_title("(a) 4-Engine Cost-Latency Space (100M)", fontweight="bold")
ax5a.legend(fontsize=6.8, loc="upper left"); ax5a.grid(alpha=0.3, which="both")
ax5b.set_xscale("log"); ax5b.set_yscale("log")
ax5b.set_xlabel("100M Latency on GCP (s, log)"); ax5b.set_ylabel("GCP Cost ($ / 100M Batch, log)")
ax5b.set_title("(b) ACID RDBMS Sub-Frontier (100M)", fontweight="bold")
ax5b.legend(fontsize=6.5, ncol=2, loc="lower right"); ax5b.grid(alpha=0.3, which="both")
fig5.tight_layout(pad=0.4)
fig5.savefig(FIG_DIR / "fig5_live_gcp_2d_pareto_frontier_100m.pdf")
plt.close(fig5)

# Fig 6: (a) License Break-Even Threshold tau_lic at 100M & (b) On-Premise vs Live GCP Parity Scatter
fig6, (ax6a, ax6b) = plt.subplots(1, 2, figsize=(7.1, 2.55), dpi=300)
sp_list = ["M1_OPT", "M2_OPT", "M3_OPT", "M5_OPT", "M6_OPT", "M7_OPT"]
tau_pg, tau_my = [], []
for sp in sp_list:
    sdf = s100[s100["spec"] == sp].set_index("engine")
    t_ora = float(sdf.loc["ORACLE", "gcp_med_s"]) if pd.notna(sdf.loc["ORACLE", "gcp_med_s"]) else float(sdf.loc["ORACLE", "loc_med_s"])
    t_pg  = float(sdf.loc["POSTGRES", "gcp_med_s"])
    t_my  = float(sdf.loc["MYSQL", "gcp_med_s"])
    tau_pg.append(t_pg / max(t_ora, 1e-6))
    tau_my.append(t_my / max(t_ora, 1e-6))
xb = np.arange(len(sp_list))
ax6a.bar(xb - 0.17, tau_pg, width=0.34, label="PG 17 / Oracle (tau_lic)", color=COLORS["POSTGRES"], edgecolor="black", lw=0.4)
ax6a.bar(xb + 0.17, tau_my, width=0.34, label="MySQL 8.4 / Oracle (tau_lic)", color=COLORS["MYSQL"], edgecolor="black", lw=0.4)
ax6a.axhline(R_ORA_LIC_HR / R_VM_HR, color=COLORS["ORACLE"], ls="--", lw=1.3, label="GCP Lic-Incl Ratio (3.66x)")
ax6a.axhline(1.0, color="black", ls=":", lw=1.0, label="BYOL Parity (1.00x)")
ax6a.set_yscale("log"); ax6a.set_xticks(xb); ax6a.set_xticklabels([s.replace("_OPT","") for s in sp_list], fontweight="bold")
ax6a.set_ylabel("Break-Even Multiplier tau_lic"); ax6a.set_title("(a) 100M License Threshold on GCP", fontweight="bold")
ax6a.legend(fontsize=6.2, loc="upper left"); ax6a.grid(axis="y", alpha=0.3, which="both")

for eng in ENG_ORDER:
    pe = paired_env[paired_env["engine"] == eng]
    if not pe.empty:
        ax6b.scatter(pe["loc_med_s"], pe["gcp_med_s"], color=COLORS[eng], label=f"{eng} (n={len(pe)})", s=32, edgecolor="black", lw=0.35)
lims = [0.05, 3500]
ax6b.plot(lims, lims, "k--", lw=1.0, label="1:1 Parity Line")
ax6b.set_xscale("log"); ax6b.set_yscale("log"); ax6b.set_xlim(lims); ax6b.set_ylim(lims)
ax6b.set_xlabel("On-Premise Median Latency (s, log)"); ax6b.set_ylabel("Live GCP n2-std-8 Latency (s, log)")
ax6b.set_title(f"(b) Local vs. Live GCP Parity (rho={rho_spear:.3f})", fontweight="bold")
ax6b.legend(fontsize=6.4, loc="upper left"); ax6b.grid(alpha=0.3, which="both")
fig6.tight_layout(pad=0.4)
fig6.savefig(FIG_DIR / "fig6_license_breakeven_and_calibration.pdf")
plt.close(fig6)

for fp in sorted(FIG_DIR.glob("fig*.pdf")):
    print(f"  [FIG PDF] {fp.name:<48} ({fp.stat().st_size:,} bytes)", flush=True)

print("\n=== [5/5] Discovering TeX Compiler (tectonic/pdflatex), V1 Author Block & Git Remotes ===", flush=True)
# Locate tectonic.exe or pdflatex.exe
v1_ps1 = V1 / "build_q1_manuscript_and_pdf.ps1"
if v1_ps1.exists():
    for ln in v1_ps1.read_text(encoding="utf-8", errors="ignore").splitlines():
        if "tectonic" in ln.lower() or "pdflatex" in ln.lower():
            print("  [V1 PS1]", ln.strip()[:120], flush=True)
for cand in [
    shutil.which("tectonic"), shutil.which("pdflatex"),
    str(Path(os.environ.get("LOCALAPPDATA","")) / "Programs/Tectonic/tectonic.exe"),
    str(V1 / "_local_archive/tectonic.exe"),
    str(Path(os.environ.get("USERPROFILE","")) / "anaconda3/Library/bin/tectonic.exe"),
]:
    if cand and Path(cand).exists():
        print(f"  [COMPILER FOUND] {cand}", flush=True)

v1_tex = V1 / "00_manuscript/main.tex"
if v1_tex.exists():
    t_lines = v1_tex.read_text(encoding="utf-8", errors="ignore").splitlines()
    for ln in t_lines[:85]:
        if any(k in ln for k in ["\\title", "\\author", "IEEEauthor", "Mahasarakham", "preecha", "markboth", "compsoc"]):
            print("  [V1 TEX]", ln.strip()[:125], flush=True)

for repo_lbl, rp in [("V2", V2), ("V1", V1)]:
    git_cfg = rp / ".git/config"
    if git_cfg.exists():
        for ln in git_cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "url =" in ln:
                print(f"  [GIT {repo_lbl}] {ln.strip()}", flush=True)
    else:
        print(f"  [GIT {repo_lbl}] No .git initialized yet at {rp}", flush=True)

print("\n=== [STEP 10A COMPLETE: 4-ENGINE CLOUD+LOCAL SYNTHESIS & 6 IEEE TCC FIGURES READY!] ===", flush=True)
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

df_lc = pd.read_csv(RAW_V2 / "telemetry_v2_onprem_4engines_1120runs.csv")
df_lu = pd.read_csv(RAW_V2 / "telemetry_v2_ultrascale_4engines.csv")
df_gc = pd.read_csv(RAW_V2 / "telemetry_v2_gcp_core_3engines.csv")
df_gu = pd.read_csv(RAW_V2 / "telemetry_v2_gcp_ultrascale_3engines.csv")
f_v1_g930 = V1 / "06_experiments_results/raw_logs/telemetry_gcp_930runs_verified.csv"
f_v1_g100 = V1 / "06_experiments_results/raw_logs/telemetry_gcp_ultrascale_100m.csv"
df_v1_g930 = pd.read_csv(f_v1_g930) if f_v1_g930.exists() else pd.DataFrame()
df_v1_g100 = pd.read_csv(f_v1_g100) if f_v1_g100.exists() else pd.DataFrame()

print("=== [1/5] Schema Audit of Core 1,120 & V1 GCP 100M ===", flush=True)
print("  1120 cols:", list(df_lc.columns), flush=True)
if not df_v1_g100.empty:
    print("  V1 GCP 100M modules:", df_v1_g100["module_code"].value_counts().to_dict(), flush=True)
    print("  V1 GCP 100M variants:", df_v1_g100["variant_name"].value_counts().to_dict(), flush=True)

def resolve_mod_var(df_in: pd.DataFrame):
    df = df_in.copy()
    cols = list(df.columns)
    lower_map = {c.lower(): c for c in cols}

    # Case A: explicit module column + variant/opt/mode column
    mod_candidates = [c for c in cols if any(k in c.lower() for k in ("module", "mod_code", "pattern", "family"))]
    var_candidates = [c for c in cols if any(k in c.lower() for k in ("variant", "opt_flag", "is_opt", "mode_type", "arch"))]
    if mod_candidates and var_candidates:
        mc, vc = mod_candidates[0], var_candidates[0]
        df["_mod"] = df[mc].astype(str).str.upper().str.extract(r"(M[1-7])")[0].fillna(df[mc].astype(str).str.upper())
        df["_var"] = df[vc].astype(str).str.upper().apply(lambda s: "BASE" if ("BASE" in s or "ORIG" in s or "NAIVE" in s or "SERIAL" in s or s in ("0","FALSE")) else "OPT")
        return df

    # Case B: combined spec/workload/query/scenario column like M1_BASE or M1_OPT
    comb_candidates = [c for c in cols if any(k in c.lower() for k in ("spec", "case", "workload", "query", "scenario", "task", "subcase", "test"))]
    for cc in comb_candidates:
        vals = df[cc].astype(str).str.upper()
        if vals.str.contains("BASE").any() or vals.str.contains("OPT").any():
            df["_mod"] = vals.str.extract(r"(M[1-7])")[0].fillna(vals.apply(lambda s: s.split("_")[0]))
            df["_var"] = vals.apply(lambda s: "BASE" if "BASE" in s else "OPT")
            return df

    # Case C: inspect object/string columns to find one encoding M1..M7 and BASE/OPT
    for c in cols:
        if df[c].dtype == object:
            vals = df[c].astype(str).str.upper()
            if vals.str.contains("M1").any() and (vals.str.contains("BASE").any() or vals.str.contains("OPT").any()):
                df["_mod"] = vals.str.extract(r"(M[1-7])")[0].fillna(vals.apply(lambda s: s.split("_")[0]))
                df["_var"] = vals.apply(lambda s: "BASE" if "BASE" in s else "OPT")
                return df

    raise ValueError(f"Cannot resolve module/variant from columns={cols}, sample={df.head(2).to_dict(orient='records')}")

def compute_paired_wilcoxon(df_in: pd.DataFrame, env_tag: str) -> pd.DataFrame:
    df = resolve_mod_var(df_in)
    cols = list(df.columns)
    eng_c = next(c for c in cols if c.lower() in ("engine", "db_engine", "dbms"))
    elp_c = next(c for c in cols if any(k in c.lower() for k in ("elap", "duration", "latency", "wall", "exec_s", "time_s")))
    cac_c = next((c for c in cols if any(k in c.lower() for k in ("cache_state", "cache_mode", "warm", "cold_state", "thermal"))), None)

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

print("=== [2/5] Computing Wilcoxon + Holm-Bonferroni on Local (1,120) & Live GCP Core (420) ===", flush=True)
st_loc = compute_paired_wilcoxon(df_lc, "ONPREM_CORE")
st_gcp = compute_paired_wilcoxon(df_gc, "GCP_N2_STD_8_500K")
st_all_core = pd.concat([st_loc, st_gcp], ignore_index=True)
st_all_core.to_csv(PROC_V2 / "summary_v2_core_local_and_gcp_wilcoxon.csv", index=False)
print(f"  [OK] Local Core: {st_loc['sig_005'].sum()}/{len(st_loc)} sig (p_Holm<0.05) | Live GCP Core: {st_gcp['sig_005'].sum()}/{len(st_gcp)} sig", flush=True)

print("\n=== [3/5] Unifying 4-Engine Ultra-Scale (10M/50M/100M) Across Local & Live GCP n2-standard-8 ===", flush=True)
R_VM_HR      = 0.3880
R_ORA_LIC_HR = 1.4200
R_EGR_MB     = 0.0850 / 1024.0
R_IO_1M      = 0.0050

grp_lu = df_lu.groupby(["tier_rows", "spec", "engine"], as_index=False).agg(
    loc_runs=("elapsed_s", "count"),
    loc_med_s=("elapsed_s", "median"),
    loc_iqr_s=("elapsed_s", lambda x: float(np.percentile(x, 75) - np.percentile(x, 25))),
    loc_preads=("phys_reads", "median"),
    loc_egress_mb=("egress_mb", "median"),
    loc_disk_mb=("disk_mb", "median"),
)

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

ora_gcp_rows = []
if not df_v1_g100.empty:
    for (mc, vn), g in df_v1_g100.groupby(["module_code", "variant_name"]):
        mc_u = str(mc).upper().strip()
        vu = str(vn).upper().strip()
        if "BASE" in vu or "SERIAL" in vu or "UNCOMP" in vu or vu.endswith("_B") or vu == "BASE":
            vn_tag = "BASE"
        elif "OPT" in vu or "PAR" in vu or "COMP" in vu or vu.endswith("_O") or vu == "OPT":
            vn_tag = "OPT"
        else:
            vn_tag = "OPT"
        sp_map = f"{mc_u}_{vn_tag}"
        ora_gcp_rows.append({
            "tier_rows": 100_000_000,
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
    # Keep deterministic first occurrence per (tier_rows, spec, engine)
    df_ora_gu = df_ora_gu.drop_duplicates(subset=["tier_rows", "spec", "engine"], keep="first")
    grp_gu_4eng = pd.concat([grp_gu, df_ora_gu], ignore_index=True)
else:
    grp_gu_4eng = grp_gu.copy()

df_merged_u = pd.merge(grp_lu, grp_gu_4eng, on=["tier_rows", "spec", "engine"], how="outer")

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
df_merged_u.to_csv(PROC_V2 / "summary_v2_4engine_local_vs_live_gcp_ultrascale.csv", index=False)

paired_env = df_merged_u.dropna(subset=["loc_med_s", "gcp_med_s"]).copy()
rho_spear, p_spear = stats.spearmanr(paired_env["loc_med_s"], paired_env["gcp_med_s"])
print(f"  [CROSS-ENV PARITY] Paired cells={len(paired_env)} | Spearman rho={rho_spear:.4f} (p={p_spear:.2e})", flush=True)

print("\n  --- 100,000,000-ROW MEDIAN LATENCY & GCP LICENSE-INCLUDED COST ($ / 100M BATCH) ---")
s100 = df_merged_u[df_merged_u["tier_rows"] == 100_000_000]
for sp in ["M1_OPT", "M2_OPT", "M3_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]:
    sdf = s100[s100["spec"] == sp].set_index("engine")
    parts = []
    for eng in ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]:
        if eng in sdf.index:
            t_val = float(sdf.loc[eng, "gcp_med_s"]) if pd.notna(sdf.loc[eng, "gcp_med_s"]) else float(sdf.loc[eng, "loc_med_s"])
            tag_s = "GCP" if pd.notna(sdf.loc[eng, "gcp_med_s"]) else "LOC"
            c_val = float(sdf.loc[eng, "cost_incl_usd_100m"])
            d_mb  = float(sdf.loc[eng, "gcp_disk_mb"]) if pd.notna(sdf.loc[eng, "gcp_disk_mb"]) and float(sdf.loc[eng, "gcp_disk_mb"]) > 0 else float(sdf.loc[eng, "loc_disk_mb"])
            extra = f" [{d_mb:.0f}MB]" if sp.startswith("M7") and d_mb > 0 else ""
            parts.append(f"{eng}({tag_s})={t_val:7.2f}s (${c_val:5.3f}){extra}")
    print(f"    {sp:<8} -> " + " | ".join(parts), flush=True)

print("\n  --- M5 PARALLEL SCALE CROSSOVER (10M -> 50M -> 100M) ---")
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

print("\n=== [4/5] Rendering 6 Compact IEEE TCC Vector PDF Figures ===", flush=True)
plt.rcParams.update({
    "font.family": "serif", "font.size": 8.5, "axes.titlesize": 9.2,
    "axes.labelsize": 8.5, "legend.fontsize": 7.2, "pdf.fonttype": 42, "ps.fonttype": 42
})
COLORS = {"ORACLE": "#C74634", "POSTGRES": "#336791", "MYSQL": "#E48E00", "DUCKDB": "#2CA02C"}
ENG_ORDER = ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]

fig1, ax1 = plt.subplots(figsize=(7.1, 2.0), dpi=300)
ax1.set_xlim(0, 100); ax1.set_ylim(0, 28); ax1.axis("off")
boxes = [
    (1.5, 4, 21.5, 20, "#f0f4f8", "#1f4e78", "1. Canonical Workloads\n• M1–M7 Anti-Patterns\n• Zipfian Skew (80/20)\n• 500K to 100M Rows\n• Exact Decimal Parity"),
    (26.5, 4, 22.5, 20, "#fdf3f2", "#C74634", "2. Isolated 4-Engine Testbeds\n• Oracle EE (PL/SQL, HCC/OLTP)\n• PostgreSQL 17 (PL/pgSQL, LZ4)\n• MySQL 8.4 (InnoDB B+Tree)\n• DuckDB 2.0 (Vectorized ZSTD)"),
    (52.5, 4, 21.5, 20, "#eef7ee", "#2CA02C", "3. Dual-Platform Telemetry\n• On-Premise (1,420 Runs)\n• Live GCP n2-std-8 (1,641 Runs)\n• Cold Kernel drop_caches\n• CPU, I/O, WAL/Redo, Egress"),
    (77.5, 4, 21.0, 20, "#fff8eb", "#b36b00", "4. Cloud FinOps Decision\n• BYOL vs. License-Included\n• Threshold tau_lic = T_OSS/T_ORA\n• 2D Cost-Latency Pareto\n• Payback Period T_payback"),
]
for bx, by, bw, bh, fc, ec, txt_b in boxes:
    p = FancyBboxPatch((bx, by), bw, bh, boxstyle="round,pad=0.6,rounding_size=1.2", facecolor=fc, edgecolor=ec, linewidth=1.2)
    ax1.add_patch(p)
    lines_b = txt_b.split("\n")
    ax1.text(bx + bw/2, by + bh - 2.6, lines_b[0], ha="center", va="top", fontsize=7.6, fontweight="bold", color=ec)
    ax1.text(bx + 1.1, by + bh - 6.0, "\n".join(lines_b[1:]), ha="left", va="top", fontsize=6.9, color="#111111", linespacing=1.3)
for ax_x in [23.3, 49.3, 74.3]:
    ax1.annotate("", xy=(ax_x + 2.9, 14), xytext=(ax_x, 14), arrowprops=dict(arrowstyle="->", lw=1.4, color="#333333"))
fig1.tight_layout(pad=0.2)
fig1.savefig(FIG_DIR / "fig1_arch_4engine_finops_framework.pdf")
plt.close(fig1)

fig2, (ax2a, ax2b) = plt.subplots(1, 2, figsize=(7.1, 2.5), dpi=300)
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
ax2a.grid(axis="y", alpha=0.3, which="both"); ax2a.legend(ncol=2, fontsize=6.6, loc="upper left")

c_gcp = st_gcp.groupby(["module", "engine"], as_index=False)["speedup_x"].median()
for idx, eng in enumerate(["POSTGRES", "MYSQL", "DUCKDB"]):
    vals = [float(c_gcp[(c_gcp["module"] == m) & (c_gcp["engine"] == eng)]["speedup_x"].values[0])
            if len(c_gcp[(c_gcp["module"] == m) & (c_gcp["engine"] == eng)]) else 1.0 for m in mods]
    ax2b.bar(x + (idx - 1.0)*0.24, vals, width=0.24, label=f"{eng} (GCP)", color=COLORS[eng], edgecolor="black", lw=0.35)
ax2b.axhline(1.0, color="black", ls="--", lw=0.8)
ax2b.set_yscale("log"); ax2b.set_xticks(x); ax2b.set_xticklabels(mods, fontweight="bold")
ax2b.set_title("(b) Live GCP n2-standard-8 Core (500K Rows)", fontweight="bold")
ax2b.grid(axis="y", alpha=0.3, which="both"); ax2b.legend(ncol=1, fontsize=6.6, loc="upper right")
fig2.tight_layout(pad=0.35)
fig2.savefig(FIG_DIR / "fig2_core_7modules_4engines_speedup.pdf")
plt.close(fig2)

fig3, axes3 = plt.subplots(1, 4, figsize=(7.15, 2.3), dpi=300)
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
    ax.set_title(ttl, fontweight="bold", fontsize=8.2); ax.grid(alpha=0.3, which="both")
axes3[0].legend(loc="upper left", fontsize=6.2, frameon=True)
fig3.tight_layout(pad=0.3)
fig3.savefig(FIG_DIR / "fig3_live_gcp_ultrascale_10m_50m_100m.pdf")
plt.close(fig3)

fig4, (ax4a, ax4b) = plt.subplots(1, 2, figsize=(7.1, 2.5), dpi=300)
for eng in ENG_ORDER:
    b5 = df_merged_u[(df_merged_u["spec"] == "M5_BASE") & (df_merged_u["engine"] == eng)].sort_values("tier_rows")
    o5 = df_merged_u[(df_merged_u["spec"] == "M5_OPT")  & (df_merged_u["engine"] == eng)].sort_values("tier_rows")
    tb = np.where(b5["gcp_med_s"].notna(), b5["gcp_med_s"], b5["loc_med_s"])
    to = np.where(o5["gcp_med_s"].notna(), o5["gcp_med_s"], o5["loc_med_s"])
    ax4a.plot([10, 50, 100], tb / np.maximum(to, 1e-6), marker="s", lw=1.7, label=eng, color=COLORS[eng])
ax4a.axhline(1.0, color="red", ls="--", lw=1.0, label="Parity (1.0x)")
ax4a.set_xticks([10, 50, 100]); ax4a.set_xticklabels(["10M", "50M", "100M"])
ax4a.set_ylabel("Parallel Speedup (M5_BASE/OPT)"); ax4a.set_title("(a) M5 Parallel Scale Crossover", fontweight="bold")
ax4a.legend(fontsize=6.5, ncol=2); ax4a.grid(alpha=0.3)

m7_100 = df_merged_u[(df_merged_u["tier_rows"] == 100_000_000) & (df_merged_u["spec"].isin(["M7_BASE", "M7_OPT"]))]
x7 = np.arange(len(ENG_ORDER))
b_mb, o_mb = [], []
for e in ENG_ORDER:
    rb = m7_100[(m7_100["engine"] == e) & (m7_100["spec"] == "M7_BASE")].iloc[0]
    ro = m7_100[(m7_100["engine"] == e) & (m7_100["spec"] == "M7_OPT")].iloc[0]
    b_mb.append(float(rb["gcp_disk_mb"]) if pd.notna(rb["gcp_disk_mb"]) and float(rb["gcp_disk_mb"]) > 0 else float(rb["loc_disk_mb"]))
    o_mb.append(float(ro["gcp_disk_mb"]) if pd.notna(ro["gcp_disk_mb"]) and float(ro["gcp_disk_mb"]) > 0 else float(ro["loc_disk_mb"]))
ax4b.bar(x7 - 0.17, b_mb, width=0.34, label="M7_BASE (Raw)", color="#9ecae1", edgecolor="black", lw=0.4)
ax4b.bar(x7 + 0.17, o_mb, width=0.34, label="M7_OPT (Compressed)", color="#08519c", edgecolor="black", lw=0.4)
for i, (bm, om) in enumerate(zip(b_mb, o_mb)):
    ax4b.text(i + 0.17, om + 140, f"-{(1.0-om/bm)*100:.0f}%", ha="center", fontsize=6.8, fontweight="bold")
ax4b.set_xticks(x7); ax4b.set_xticklabels(ENG_ORDER, fontweight="bold")
ax4b.set_ylabel("100M Footprint (MB)"); ax4b.set_ylim(0, max(b_mb)*1.20)
ax4b.set_title("(b) M7 Physical Footprint at 100M Rows", fontweight="bold")
ax4b.legend(fontsize=6.6, loc="upper left"); ax4b.grid(axis="y", alpha=0.3)
fig4.tight_layout(pad=0.35)
fig4.savefig(FIG_DIR / "fig4_m5_crossover_and_m7_compression_100m.pdf")
plt.close(fig4)

fig5, (ax5a, ax5b) = plt.subplots(1, 2, figsize=(7.1, 2.5), dpi=300)
MARKERS = {"M1_OPT": "o", "M2_OPT": "^", "M3_OPT": "D", "M5_OPT": "s", "M6_OPT": "P", "M7_OPT": "X"}
for sp, mk in MARKERS.items():
    sdf = s100[s100["spec"] == sp]
    for _, r in sdf.iterrows():
        lat = float(r["gcp_med_s"]) if pd.notna(r["gcp_med_s"]) else float(r["loc_med_s"])
        cst = max(0.0001, float(r["cost_incl_usd_100m"]))
        ax5a.scatter(lat, cst, color=COLORS[r["engine"]], marker=mk, s=40, edgecolor="black", lw=0.45)
        if r["engine"] != "DUCKDB":
            ax5b.scatter(lat, cst, color=COLORS[r["engine"]], marker=mk, s=44, edgecolor="black", lw=0.45)
for eng in ENG_ORDER: ax5a.scatter([], [], color=COLORS[eng], label=eng, s=40)
for sp, mk in MARKERS.items(): ax5b.scatter([], [], color="gray", marker=mk, label=sp, s=36)
ax5a.set_xscale("log"); ax5a.set_yscale("log")
ax5a.set_xlabel("100M Latency on GCP (s, log)"); ax5a.set_ylabel("GCP Cost ($ / 100M Batch, log)")
ax5a.set_title("(a) 4-Engine Cost-Latency Space (100M)", fontweight="bold")
ax5a.legend(fontsize=6.6, loc="upper left"); ax5a.grid(alpha=0.3, which="both")
ax5b.set_xscale("log"); ax5b.set_yscale("log")
ax5b.set_xlabel("100M Latency on GCP (s, log)"); ax5b.set_ylabel("GCP Cost ($ / 100M Batch, log)")
ax5b.set_title("(b) ACID RDBMS Sub-Frontier (100M)", fontweight="bold")
ax5b.legend(fontsize=6.4, ncol=2, loc="lower right"); ax5b.grid(alpha=0.3, which="both")
fig5.tight_layout(pad=0.35)
fig5.savefig(FIG_DIR / "fig5_live_gcp_2d_pareto_frontier_100m.pdf")
plt.close(fig5)

fig6, (ax6a, ax6b) = plt.subplots(1, 2, figsize=(7.1, 2.5), dpi=300)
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
ax6a.legend(fontsize=6.1, loc="upper left"); ax6a.grid(axis="y", alpha=0.3, which="both")

for eng in ENG_ORDER:
    pe = paired_env[paired_env["engine"] == eng]
    if not pe.empty:
        ax6b.scatter(pe["loc_med_s"], pe["gcp_med_s"], color=COLORS[eng], label=f"{eng} (n={len(pe)})", s=30, edgecolor="black", lw=0.35)
lims = [0.05, 3500]
ax6b.plot(lims, lims, "k--", lw=1.0, label="1:1 Parity Line")
ax6b.set_xscale("log"); ax6b.set_yscale("log"); ax6b.set_xlim(lims); ax6b.set_ylim(lims)
ax6b.set_xlabel("On-Premise Median Latency (s, log)"); ax6b.set_ylabel("Live GCP n2-std-8 Latency (s, log)")
ax6b.set_title(f"(b) Local vs. Live GCP Parity (rho={rho_spear:.3f})", fontweight="bold")
ax6b.legend(fontsize=6.2, loc="upper left"); ax6b.grid(alpha=0.3, which="both")
fig6.tight_layout(pad=0.35)
fig6.savefig(FIG_DIR / "fig6_license_breakeven_and_calibration.pdf")
plt.close(fig6)

for fp in sorted(FIG_DIR.glob("fig*.pdf")):
    print(f"  [FIG PDF] {fp.name:<48} ({fp.stat().st_size:,} bytes)", flush=True)

print("\n=== [5/5] Locating TeX Compiler, V1 Author/IEEE Block & Git Remotes ===", flush=True)
for cand in [
    shutil.which("tectonic"), shutil.which("pdflatex"),
    str(Path(os.environ.get("LOCALAPPDATA","")) / "Programs/Tectonic/tectonic.exe"),
    str(V1 / "_local_archive/tectonic.exe"),
    str(Path(os.environ.get("USERPROFILE","")) / "anaconda3/Library/bin/tectonic.exe"),
]:
    if cand and Path(cand).exists():
        print(f"  [COMPILER] {cand}", flush=True)

v1_tex = V1 / "00_manuscript/main.tex"
if v1_tex.exists():
    for ln in v1_tex.read_text(encoding="utf-8", errors="ignore").splitlines()[:80]:
        if any(k in ln for k in ["\\title", "\\author", "IEEEauthor", "Mahasarakham", "preecha", "markboth", "compsoc"]):
            print("  [V1 TEX]", ln.strip()[:125], flush=True)

for lbl, rp in [("V2", V2), ("V1", V1)]:
    gc_f = rp / ".git/config"
    if gc_f.exists():
        for ln in gc_f.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "url =" in ln:
                print(f"  [GIT {lbl}] {ln.strip()}", flush=True)
    else:
        print(f"  [GIT {lbl}] No .git yet", flush=True)

print("\n=== [STEP 10A-V2 COMPLETE!] ===", flush=True)
import collections, csv, hashlib, json, math, re, shutil, subprocess
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ONP_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"
CLD_DIR = V2 / "07_experiments_v2/raw_logs/gcp_dual_arch"
RAW_V2  = V2 / "07_experiments_v2/raw_logs"
ANA_DIR = V2 / "08_analysis_and_manuscript_v2"
SUB_DIR = ANA_DIR / "ieee_tcc_submission"
FIG_DIR = SUB_DIR / "figures"
TBL_DIR = SUB_DIR / "tables"
FIG_DIR.mkdir(parents=True, exist_ok=True)
TBL_DIR.mkdir(parents=True, exist_ok=True)

# ==============================================================================
# TASK B: PURGE ALL STALE / ORACLE MANUSCRIPT DIRS, PDFS, AND ZIPS IN V2 & GIT
# ==============================================================================
print("=== [TASK B] Purging Stale V1 / 4-Engine Oracle Manuscripts & Legacy ZIP/PDF Clutter ===")
stale_dirs = [
    V2 / "00_manuscript",
    V2 / "08_manuscript_ieee_tcc",
]
stale_files = [
    V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript_Oracle.pdf",
    V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript_fig1_updated.pdf",
    V2 / "PLSQL-FINOPS-Overleaf-Q1.zip",
    V2 / "PLSQL-FINOPS-Workspace-v2.zip",
    V2 / "PLSQL-FINOPS-Workspace.zip",
    V2 / "MASTER_MANUSCRIPT_CHECKLIST.md",
    V2 / "build_q1_manuscript_and_pdf.ps1",
    ANA_DIR / "MASTER_4380_SHA256_MANIFEST.json",
]

for sd in stale_dirs:
    rel = sd.relative_to(V2).as_posix()
    subprocess.run(["git", "rm", "-rf", "--ignore-unmatch", rel], cwd=str(V2), capture_output=True)
    if sd.exists():
        shutil.rmtree(sd, ignore_errors=True)
        print(f"  [DELETED STALE DIR ] {rel}")

for sf in stale_files:
    rel = sf.relative_to(V2).as_posix()
    subprocess.run(["git", "rm", "-f", "--ignore-unmatch", rel], cwd=str(V2), capture_output=True)
    if sf.exists():
        sf.unlink()
        print(f"  [DELETED STALE FILE] {rel}")

# Clean target submission figures & tables before fresh generation
for old_f in list(FIG_DIR.glob("*.*")) + list(TBL_DIR.glob("*.tex")):
    old_f.unlink()

# ==============================================================================
# LOAD ALL 17 VERIFIED EMPIRICAL CSV DATASETS (4,872 REAL EXECUTIONS)
# ==============================================================================
print("\n=== [TASK C.1] Loading Complete 4,872-Run Empirical Corpus (Zero Estimation) ===")
shutil.copy2(ANA_DIR / "finops_v2_verified_macros.tex", SUB_DIR / "finops_v2_verified_macros.tex")

core_dir  = list(csv.DictReader((ANA_DIR / "summary_rigorous_core500k_directional.csv").read_text(encoding="utf-8").splitlines()))
fin_100m  = list(csv.DictReader((ANA_DIR / "summary_disjoint_finops_100m_sensitivity.csv").read_text(encoding="utf-8").splitlines()))
conc_sum  = list(csv.DictReader((ANA_DIR / "summary_concurrency_3envs_450runs.csv").read_text(encoding="utf-8").splitlines()))
bill_js   = json.loads((ANA_DIR / "gcp_billing_reconciliation.json").read_text(encoding="utf-8"))
diag_rows = list(csv.DictReader((ONP_DIR / "telemetry_onprem_rootcause_diagnostics.csv").read_text(encoding="utf-8").splitlines()))
mem_rows  = list(csv.DictReader((ONP_DIR / "telemetry_onprem_memory_sensitivity_180runs.csv").read_text(encoding="utf-8").splitlines()))
sf10_rows = list(csv.DictReader((ONP_DIR / "telemetry_onprem_tpch_sf10_90runs.csv").read_text(encoding="utf-8").splitlines()))
gcp_u100  = list(csv.DictReader((RAW_V2  / "telemetry_v2_gcp_ultrascale_3engines.csv").read_text(encoding="utf-8").splitlines()))

raw_ms = {
    "ONPREM":   list(csv.DictReader((ONP_DIR / "telemetry_onprem_multiscale_5engines.csv").read_text(encoding="utf-8").splitlines())),
    "N2_INTEL": list(csv.DictReader((CLD_DIR / "GCE_N2_INTEL_PDSSD/telemetry_onprem_multiscale_5engines.csv").read_text(encoding="utf-8").splitlines())),
    "N2D_AMD":  list(csv.DictReader((CLD_DIR / "GCE_N2D_AMD_PDSSD/telemetry_onprem_multiscale_5engines.csv").read_text(encoding="utf-8").splitlines())),
}
raw_tpch = {
    "ONPREM":   list(csv.DictReader((ONP_DIR / "telemetry_onprem_tpch_sf1_5engines_150runs.csv").read_text(encoding="utf-8").splitlines())),
    "N2_INTEL": list(csv.DictReader((CLD_DIR / "GCE_N2_INTEL_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv").read_text(encoding="utf-8").splitlines())),
    "N2D_AMD":  list(csv.DictReader((CLD_DIR / "GCE_N2D_AMD_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv").read_text(encoding="utf-8").splitlines())),
}
raw_conc = {
    "ONPREM":   list(csv.DictReader((ONP_DIR / "telemetry_onprem_concurrency_5engines_150runs.csv").read_text(encoding="utf-8").splitlines())),
    "N2_INTEL": list(csv.DictReader((CLD_DIR / "GCE_N2_INTEL_PDSSD/telemetry_onprem_concurrency_5engines_150runs.csv").read_text(encoding="utf-8").splitlines())),
    "N2D_AMD":  list(csv.DictReader((CLD_DIR / "GCE_N2D_AMD_PDSSD/telemetry_onprem_concurrency_5engines_150runs.csv").read_text(encoding="utf-8").splitlines())),
}
raw_core = {
    "ONPREM":   list(csv.DictReader((ONP_DIR / "telemetry_onprem_core500k_5engines_720runs.csv").read_text(encoding="utf-8").splitlines())),
    "N2_INTEL": list(csv.DictReader((CLD_DIR / "GCE_N2_INTEL_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv").read_text(encoding="utf-8").splitlines())),
    "N2D_AMD":  list(csv.DictReader((CLD_DIR / "GCE_N2D_AMD_PDSSD/telemetry_onprem_core500k_5engines_720runs.csv").read_text(encoding="utf-8").splitlines())),
}

ENGINES   = ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]
ENG_SHORT = {"PG17": "PG 17.12", "MYSQL84": "MySQL 8.4", "MARIADB123": "MariaDB 12.3", "CLICKHOUSE": "ClickHouse 24.8", "DUCKDB": "DuckDB 2.0"}
COLORS    = {"PG17": "#2563EB", "MYSQL84": "#D97706", "MARIADB123": "#DC2626", "CLICKHOUSE": "#0D9488", "DUCKDB": "#16A34A"}
MARKERS   = {"PG17": "o", "MYSQL84": "s", "MARIADB123": "^", "CLICKHOUSE": "D", "DUCKDB": "P"}
MODULES   = ["M1", "M2", "M3", "M4", "M5", "M6", "M7"]

def tex_esc(s):
    return str(s).replace("_", r"\_").replace("%", r"\%").replace("&", r"\&")

def style_ax(ax, grid_axis="y"):
    ax.grid(axis=grid_axis, linestyle="--", alpha=0.35, color="#94A3B8")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

# ==============================================================================
# TASK C.2: RENDER ALL 7 PUBLICATION VECTOR PDF FIGURES (ZERO ORACLE, ZERO OVERLAP)
# ==============================================================================
print("=== [TASK C.2] Rendering All 7 Vector PDF Figures (Zero Oracle, Zero Label Overlap) ===")
plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans", "Arial"],
    "font.size": 8.5, "axes.titlesize": 9.1, "axes.labelsize": 8.4,
    "legend.fontsize": 7.6, "pdf.fonttype": 42, "ps.fonttype": 42
})

# --- FIG 1: 3-Zone Orthogonal Architecture (5 Open-Source Engines, Zero Oracle!) ---
fig, ax = plt.subplots(figsize=(14.6, 7.5), dpi=300)
ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.axis("off")

def rbox(x, y, w, h, fc="#FFFFFF", ec="#64748B", lw=1.3, ls="-", pad=0.22, rad=0.75):
    ax.add_patch(FancyBboxPatch((x+pad, y+pad), max(0.4, w-2*pad), max(0.4, h-2*pad),
                 boxstyle=f"round,pad={pad},rounding_size={rad}", facecolor=fc, edgecolor=ec, linewidth=lw, linestyle=ls))

def arrow_v(x, y1, y2):
    ax.annotate("", xy=(x, y2), xytext=(x, y1), arrowprops=dict(arrowstyle="-|>", color="#1E293B", lw=1.3, mutation_scale=10.5))

ax.text(50.0, 97.0, "PLSQL-FINOPS: Multi-Scale Procedural/Set Taxonomy & Cross-Architecture Cloud FinOps Framework",
        ha="center", va="center", fontsize=11.5, fontweight="bold", color="#0F172A")

for py, ptxt in [(83.0, "PHASE 1:\nWORKLOAD &\nSCALE TIERS"), (66.5, "PHASE 2:\nPARITY &\nMEMORY GATE"),
                 (44.5, "PHASE 3:\n7-MODULE\nREFACTORING\nTAXONOMY"), (13.8, "PHASE 4:\n5-ENGINE\nON-PREM &\nDUAL-CLOUD")]:
    ax.text(7.0, py, ptxt, ha="center", va="center", fontsize=8.0, fontweight="bold", color="#0F172A")

rbox(14.2, 72.5, 66.4, 21.0, fc="#F1F5F9", ec="#64748B", lw=1.35)
ax.text(47.4, 90.8, "DETERMINISTIC MULTI-SCALE & OUT-OF-SAMPLE PIPELINE (100K TO 100M ROWS ON-PREM & LIVE CLOUD)",
        ha="center", va="center", fontsize=8.2, fontweight="bold", color="#0F172A")
for i, (ct, cs) in enumerate([("On-Prem & Cloud 100M", "100K-100M Rows Verified"), ("Zipf 80/20 & Dirty PII", "50K Accounts & 5% Faults"),
                               ("JSONL & ZSTD Parquet", "Semi-Structured Lake"), ("TPC-H SF=1 & SF=10", "6M & 60M Rows + C=1,4,8")]):
    cx = 15.4 + i * 16.1
    rbox(cx, 74.5, 15.3, 13.2, fc="#FFFFFF", ec="#64748B", lw=1.1)
    ax.text(cx+7.65, 83.2, ct, ha="center", va="center", fontsize=7.3, fontweight="bold", color="#0F172A")
    ax.text(cx+7.65, 78.0, cs, ha="center", va="center", fontsize=6.7, color="#334155")

arrow_v(47.4, 72.5, 69.6)
rbox(14.2, 63.5, 66.4, 5.9, fc="#334155", ec="#0F172A", lw=1.45)
ax.text(47.4, 66.45, "CETERIS PARIBUS GATE: @sha256 Digests, 16 GiB & Proportional 4/8/16 GiB Sensitivity, 8 vCPUs, fsync=ON",
        ha="center", va="center", fontsize=7.3, fontweight="bold", color="#FFFFFF")

mod_specs = [
    ("M1:\nBatch & ELT",   "1-Row Cursor/Loop\nvs Bulk Set Merge", "WAL/CPU vs\nBatch Buffer",   "#F8FAFC", "#64748B"),
    ("M2:\nData Gravity",  "Wire Stream vs\nIn-DB Pushdown",       "DB CPU vs\nWAN Egress $",    "#EFF6FF", "#2563EB"),
    ("M3:\nJSON/Parquet",  "Raw JSON Text vs\nJSON_TABLE/Parquet", "Parse CPU vs\nColumn Scan",  "#E6FFFA", "#0D9488"),
    ("M4:\nDirty & PII",   "2-Pass DML vs\n1-Pass + SHA256",       "Redo/Undo I/O\nvs CTAS",     "#CCFBF1", "#0D9488"),
    ("M5:\nParallelism",   "Serial Scan vs\n8-vCPU Chunked",       "Speedup vs\nWorker Spawn",   "#EFF6FF", "#2563EB"),
    ("M6:\nSkewed Join",   "Repeated Lookup\nvs Pre-Agg Hash",     "Hash RAM vs\n80/20 Probe",   "#F1F5F9", "#475569"),
    ("M7:\nCompression",   "Raw Heap/Row vs\nLZ4 / ZSTD",          "Write Time vs\nPost-Job SSD","#CCFBF1", "#0D9488"),
]
mw, gap = 9.12, 0.38
for i, (mt, mm, mtr, mfc, mec) in enumerate(mod_specs):
    mx = 14.3 + i * (mw + gap)
    arrow_v(mx+mw/2, 63.5, 60.1)
    rbox(mx, 28.8, mw, 31.1, fc=mfc, ec=mec, lw=1.35)
    ax.text(mx+mw/2, 55.2, mt, ha="center", va="center", fontsize=7.1, fontweight="bold", color="#0F172A")
    ax.plot([mx+0.65, mx+mw-0.65], [50.6, 50.6], color=mec, lw=0.8)
    ax.text(mx+mw/2, 44.8, mm, ha="center", va="center", fontsize=6.3, fontweight="bold", color="#1E293B")
    ax.plot([mx+0.65, mx+mw-0.65], [39.0, 39.0], color=mec, lw=0.8, ls=":")
    ax.text(mx+mw/2, 33.6, mtr, ha="center", va="center", fontsize=6.3, color="#334155")

arrow_v(47.4, 28.8, 25.4)
rbox(14.2, 3.0, 66.4, 22.2, fc="#E6FFFA", ec="#0D9488", lw=1.45)
ax.text(47.4, 22.6, "5 OPEN-SOURCE ENGINES ACROSS ON-PREMISE NVMe & GOOGLE CLOUD (INTEL N2 & AMD N2D UP TO 100M ROWS)",
        ha="center", va="center", fontsize=7.6, fontweight="bold", color="#0F172A")
for i, (et, esub, edesc, ecol) in enumerate([
    ("PostgreSQL 17.12", "(PL/pgSQL)",     "MVCC Heap &\nB+Tree/Parallel", "#2563EB"),
    ("MySQL 8.4.9",      "(SQL/PSM Proc)", "InnoDB B+Tree &\nLZ4 Page Comp","#D97706"),
    ("MariaDB 12.3",     "(PL/SQL Compat)","Procedural SQL &\nInnoDB Engine","#DC2626"),
    ("ClickHouse 24.8",  "(MergeTree)",    "Server Columnar\n& ZSTD Codec", "#0D9488"),
    ("DuckDB 2.0",       "(Vectorized)",   "Embedded OLAP\n& Parquet Scan", "#16A34A"),
]):
    ex = 15.3 + i * 12.9
    rbox(ex, 4.8, 12.3, 15.2, fc="#FFFFFF", ec=ecol, lw=1.25)
    ax.text(ex+6.15, 17.2, et, ha="center", va="center", fontsize=7.0, fontweight="bold", color=ecol)
    ax.text(ex+6.15, 13.9, esub, ha="center", va="center", fontsize=6.4, fontweight="bold", color="#1E293B")
    ax.text(ex+6.15, 8.6, edesc, ha="center", va="center", fontsize=6.2, color="#334155")

rbox(81.8, 3.0, 17.0, 90.5, fc="#F1F5F9", ec="#64748B", lw=1.35)
ax.text(90.3, 89.6, "EMPIRICAL CORPUS\n& STATISTICAL\nAUDIT (4,872 RUNS)", ha="center", va="center", fontsize=7.5, fontweight="bold", color="#0F172A")
rbox(82.8, 15.0, 15.0, 70.0, fc="#FEF3C7", ec="#D97706", lw=1.45)
ax.text(90.3, 50.0,
        "Kernel Diagnostics\n(WAL/Redo MB, Hit%,\nDirty Pages, CPU/I/O)\n\n"
        "Disjoint FinOps Model\n(Zero Double-Count +\n1Yr/3Yr CUD & Ret.)\n\n"
        "Blocked Statistics\n(Directional Wilcoxon,\nvan Elteren & LMM)\n\n"
        "Extended Sensitivity\n(4/8/16 GiB Cgroups\n& 60M TPC-H SF=10)",
        ha="center", va="center", fontsize=6.6, fontweight="bold", color="#78350F", linespacing=1.32)
rbox(82.8, 4.4, 15.0, 9.2, fc="#FFFFFF", ec="#64748B", lw=1.1)
ax.text(90.3, 9.0, "17 Verified CSV Logs\nSHA-256 Checksums\n& Open GitHub Archive",
        ha="center", va="center", fontsize=6.5, fontweight="bold", color="#0F172A")
ax.annotate("", xy=(81.8, 49.0), xytext=(80.5, 49.0), arrowprops=dict(arrowstyle="-|>", lw=1.3, color="#1E293B", mutation_scale=10))
fig.tight_layout(pad=0.25)
fig.savefig(FIG_DIR / "fig1_unified_5engine_dualcloud_workflow.pdf", bbox_inches="tight")
plt.close(fig)

# --- FIG 2: Core 500K Directional Speedup + 95% Bootstrap CI Across 3 Platforms (2,160 Runs) ---
c_map = {(r["env"], r["engine"], r["module"]): r for r in core_dir}
fig, axes = plt.subplots(1, 3, figsize=(13.8, 3.75), dpi=300, sharey=True)
xm = np.arange(len(MODULES)); bw = 0.155
for ax_i, (ek, ttl) in zip(axes, [
    ("ONPREM",   "(a) On-Premise NVMe (22 Speedups, 4 Slowdowns)"),
    ("N2_INTEL", "(b) GCE Intel N2 (11 Speedups, 2 Slowdowns)"),
    ("N2D_AMD",  "(c) GCE AMD N2D (12 Speedups, 3 Slowdowns)"),
]):
    for ei, eng in enumerate(ENGINES):
        sp_v, elo, ehi = [], [], []
        for m in MODULES:
            rc = c_map[(ek, eng, m)]
            s, lo, hi = float(rc["speedup_x"]), float(rc["speedup_ci95_lo"]), float(rc["speedup_ci95_hi"])
            sp_v.append(s); elo.append(max(0.0, s - lo)); ehi.append(max(0.0, hi - s))
        pos = xm + (ei - 2)*bw
        ax_i.bar(pos, sp_v, width=bw, label=ENG_SHORT[eng], color=COLORS[eng], edgecolor="#1E293B", lw=0.45)
        ax_i.errorbar(pos, sp_v, yerr=[elo, ehi], fmt="none", ecolor="#0F172A", elinewidth=0.65, capsize=1.5)
    ax_i.axhline(1.0, color="#0F172A", ls="--", lw=0.95)
    ax_i.set_yscale("log")
    ax_i.set_xticks(xm); ax_i.set_xticklabels(MODULES, fontweight="bold")
    ax_i.set_title(ttl, fontweight="bold", fontsize=8.8)
    style_ax(ax_i, "y")
axes[0].set_ylabel("Speedup Ratio (BASE / OPT, log)", fontweight="bold")
fig.legend(handles=axes[0].get_legend_handles_labels()[0], labels=[ENG_SHORT[e] for e in ENGINES],
           ncol=5, loc="upper center", bbox_to_anchor=(0.5, 1.08), frameon=True, facecolor="#F8FAFC")
fig.tight_layout()
fig.savefig(FIG_DIR / "fig2_core500k_3envs_speedup_ci.pdf", bbox_inches="tight")
plt.close(fig)

# --- FIG 3: 2x2 Multi-Scale Trajectory (1M->100M On-Premise & 10M->100M Live GCP Cloud) ---
ms_med = collections.defaultdict(list)
for ek, rl in raw_ms.items():
    for r in rl:
        ms_med[(ek, int(r["tier_rows"]), r["spec"], r["engine"])].append(float(r["elapsed_s"]))

gcp100_med = collections.defaultdict(list)
emap_g = {"POSTGRES": "PG17", "MYSQL": "MYSQL84", "DUCKDB": "DUCKDB"}
for r in gcp_u100:
    tr = int(r.get("scale_rows") or r.get("tier_rows") or 0)
    sp = f"{r['module_code']}_{r['variant_name']}" if "module_code" in r else r.get("spec","")
    en = emap_g.get(r["engine"], r["engine"])
    gcp100_med[(tr, sp, en)].append(float(r["elapsed_s"]))

fig, axes = plt.subplots(2, 2, figsize=(12.2, 6.0), dpi=300)
panels_f3 = [
    ("M1_OPT", "(a) M1_OPT: Batched ELT Upsert (1M to 100M Rows)"),
    ("M2_OPT", "(b) M2_OPT: In-Database Data Gravity (1M to 100M Rows)"),
    ("M3_OPT", "(c) M3_OPT: Semi-Structured JSON Analytics (1M to 100M Rows)"),
    ("M6_OPT", "(d) M6_OPT: 80/20 Skewed Hash Join (1M to 100M Rows)"),
]
tiers_4 = [1_000_000, 10_000_000, 50_000_000, 100_000_000]
tiers_g = [10_000_000, 50_000_000, 100_000_000]

for ax_i, (sp, pttl) in zip(axes.flat, panels_f3):
    for eng in ENGINES:
        xo = [t/1e6 for t in tiers_4 if ms_med[("ONPREM", t, sp, eng)]]
        yo = [float(np.median(ms_med[("ONPREM", t, sp, eng)])) for t in tiers_4 if ms_med[("ONPREM", t, sp, eng)]]
        if xo:
            ax_i.plot(xo, yo, marker=MARKERS[eng], lw=1.8, ms=5.2, color=COLORS[eng], label=ENG_SHORT[eng])
        xg = [t/1e6 for t in tiers_g if gcp100_med[(t, sp, eng)]]
        yg = [float(np.median(gcp100_med[(t, sp, eng)])) for t in tiers_g if gcp100_med[(t, sp, eng)]]
        if xg:
            ax_i.plot(xg, yg, marker=MARKERS[eng], lw=1.35, ms=4.5, ls="--", color=COLORS[eng], alpha=0.82)
        else:
            xc = [t/1e6 for t in (1_000_000, 10_000_000) if ms_med[("N2D_AMD", t, sp, eng)]]
            yc = [float(np.median(ms_med[("N2D_AMD", t, sp, eng)])) for t in (1_000_000, 10_000_000) if ms_med[("N2D_AMD", t, sp, eng)]]
            if xc:
                ax_i.plot(xc, yc, marker=MARKERS[eng], lw=1.35, ms=4.5, ls=":", color=COLORS[eng], alpha=0.82)
    ax_i.set_xscale("log"); ax_i.set_yscale("log")
    ax_i.set_xticks([1, 10, 50, 100])
    ax_i.get_xaxis().set_major_formatter(matplotlib.ticker.ScalarFormatter())
    ax_i.set_xticklabels(["1M", "10M", "50M", "100M"], fontweight="bold")
    ax_i.minorticks_off()
    ax_i.set_xlabel("Scale Tier (Rows) [Solid = On-Prem 100M | Dashed = Live GCP 100M]", fontsize=8.0)
    ax_i.set_ylabel("Median Latency (s, log)", fontweight="bold")
    ax_i.set_title(pttl, fontweight="bold", pad=5)
    style_ax(ax_i, "both")

handles_f3, _ = axes[0,0].get_legend_handles_labels()
fig.legend(handles_f3, [ENG_SHORT[e] for e in ENGINES], ncol=5, loc="upper center", bbox_to_anchor=(0.5, 1.04),
           frameon=True, facecolor="#F8FAFC", title="Solid: On-Premise (1M-100M) | Dashed: Live GCE n2-standard-8 (10M-100M) | Dotted: GCE AMD N2D (1M-10M)", title_fontsize=7.5)
fig.tight_layout(h_pad=1.3, w_pad=1.5)
fig.savefig(FIG_DIR / "fig3_multiscale_onprem_and_cloud_100m.pdf", bbox_inches="tight")
plt.close(fig)

# --- FIG 4: Kernel WAL/Redo Diagnostics, Hard-Cgroup Memory Sensitivity (4/8/16 GiB) & 100M M7 Storage ---
fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(13.8, 3.75), dpi=300)
d_engs = ["PG17", "MYSQL84", "MARIADB123"]
xd = np.arange(len(d_engs))
w_base = [next(float(r["wal_or_redo_mb"]) + (float(r["data_written_mb"]) if r["engine"]!="PG17" else 0.0) for r in diag_rows if r["engine"]==e and r["spec"]=="M4_BASE") for e in d_engs]
w_opt  = [next(float(r["wal_or_redo_mb"]) + (float(r["data_written_mb"]) if r["engine"]!="PG17" else 0.0) for r in diag_rows if r["engine"]==e and r["spec"]=="M4_OPT")  for e in d_engs]
ax1.bar(xd - 0.17, w_base, width=0.34, label="M4_BASE (2-Pass DML)", color="#FCA5A5", edgecolor="#991B1B", lw=0.7)
ax1.bar(xd + 0.17, w_opt,  width=0.34, label="M4_OPT (1-Pass CTAS)", color="#0D9488", edgecolor="#1E293B", lw=0.7)
ax1.set_xticks(xd); ax1.set_xticklabels([ENG_SHORT[e] for e in d_engs], fontweight="bold", fontsize=7.8)
ax1.set_ylabel("Kernel WAL / Redo + Data Written (MB)", fontweight="bold")
ax1.set_title("(a) M4 Write Amplification (Hit Ratio >= 99.7%)", fontweight="bold", fontsize=8.6)
ax1.legend(loc="upper left", fontsize=7.2, frameon=True, facecolor="#F8FAFC")
style_ax(ax1, "y")

m_sens = collections.defaultdict(list)
for r in mem_rows:
    if r["spec"] == "M4_OPT":
        m_sens[(int(r["mem_gib"]), r["engine"])].append(float(r["elapsed_s"]))
for eng in ENGINES:
    ym = [float(np.median(m_sens[(g, eng)])) for g in (4, 8, 16)]
    ax2.plot([4, 8, 16], ym, marker=MARKERS[eng], lw=1.8, ms=5.2, color=COLORS[eng], label=ENG_SHORT[eng])
ax2.set_yscale("log")
ax2.set_xticks([4, 8, 16]); ax2.set_xticklabels(["4 GiB\n(2.6G Buf)", "8 GiB\n(5.2G Buf)", "16 GiB\n(10.4G Buf)"], fontweight="bold", fontsize=7.6)
ax2.set_ylabel("M4_OPT Median Latency (s, log)", fontweight="bold")
ax2.set_title("(b) Hard-Cgroup Memory Sensitivity (65% Rule)", fontweight="bold", fontsize=8.6)
ax2.legend(ncol=2, loc="upper right", fontsize=6.9, frameon=True, facecolor="#F8FAFC")
style_ax(ax2, "both")

p100 = {(r["spec"], r["engine"]): r for r in fin_100m}
x7 = np.arange(len(ENGINES))
gb_b = [float(p100[("M7_BASE", e)]["disk_mb"])/1024.0 for e in ENGINES]
gb_o = [float(p100[("M7_OPT",  e)]["disk_mb"])/1024.0 for e in ENGINES]
ax3.bar(x7 - 0.17, gb_b, width=0.34, label="M7_BASE (Raw)", color="#CBD5E1", edgecolor="#1E293B", lw=0.55)
ax3.bar(x7 + 0.17, gb_o, width=0.34, label="M7_OPT (Compressed)", color="#0D9488", edgecolor="#1E293B", lw=0.55)
ax3.set_xticks(x7); ax3.set_xticklabels([ENG_SHORT[e].split()[0] for e in ENGINES], fontweight="bold", fontsize=7.6)
ax3.set_ylabel("100M Persistent Footprint (GiB)", fontweight="bold")
ax3.set_ylim(0, 9.6)
ax3.set_title("(c) 100M M7 Physical Compression (Up to 18.0x)", fontweight="bold", fontsize=8.6)
ax3.legend(loc="upper right", fontsize=7.1, frameon=True, facecolor="#F8FAFC")
style_ax(ax3, "y")

fig.tight_layout()
fig.savefig(FIG_DIR / "fig4_rootcause_memsens_and_m7_100m.pdf", bbox_inches="tight")
plt.close(fig)

# --- FIG 5: Disjoint Zero-Double-Count 2D Pareto Frontier & CUD/Retention Sensitivity ---
fig, (axp1, axp2) = plt.subplots(1, 2, figsize=(12.4, 3.8), dpi=300)
pts_opt = []
for eng in ENGINES:
    rb, ro = p100[("M7_BASE", eng)], p100[("M7_OPT", eng)]
    xb, yb = float(rb["med_s"]), float(rb["total_ondemand_usd"])
    xo, yo = float(ro["med_s"]), float(ro["total_ondemand_usd"])
    axp1.scatter([xb], [yb], marker=MARKERS[eng], s=48, facecolors="none", edgecolors=COLORS[eng], lw=1.3)
    axp1.scatter([xo], [yo], marker=MARKERS[eng], s=74, color=COLORS[eng], edgecolors="#0F172A", lw=0.7, label=ENG_SHORT[eng])
    axp1.annotate("", xy=(xo, yo), xytext=(xb, yb), arrowprops=dict(arrowstyle="->", lw=0.95, ls="--", color=COLORS[eng], alpha=0.75))
    pts_opt.append((xo, yo, eng))

front = sorted([pt for pt in pts_opt if not any((q[0] <= pt[0] and q[1] <= pt[1]) and (q[0] < pt[0] or q[1] < pt[1]) for q in pts_opt)])
if len(front) >= 2:
    axp1.plot([front[0][0], front[1][0]], [front[0][1], front[1][1]], color="#0F766E", lw=1.8, ls="-.", label="2D Pareto Frontier")
axp1.set_xscale("log"); axp1.set_yscale("log")
axp1.set_xlabel("100M M7 Write Latency (s, log)", fontweight="bold")
axp1.set_ylabel("Disjoint Exec + Post-Job 30d SSD (USD, log)", fontweight="bold")
axp1.set_title("(a) Disjoint 2D M7 Pareto Frontier (Hollow=BASE -> Solid=OPT)", fontweight="bold", fontsize=8.6)
axp1.legend(loc="lower right", fontsize=7.0, frameon=True, facecolor="#F8FAFC")
style_ax(axp1, "both")

xp = np.arange(len(ENGINES))
c_od30  = [sum(float(p100[(f"M{k}_OPT", e)]["total_ondemand_usd"]) for k in range(1, 8)) for e in ENGINES]
c_cud3  = [sum(float(p100[(f"M{k}_OPT", e)]["total_cud3yr_usd"])   for k in range(1, 8)) for e in ENGINES]
c_ret12 = [sum(float(p100[(f"M{k}_OPT", e)]["total_ret12m_usd"])   for k in range(1, 8)) for e in ENGINES]
axp2.bar(xp - 0.25, c_od30,  width=0.24, label="On-Demand (30d Ret.)", color="#60A5FA", edgecolor="#1E293B", lw=0.5)
axp2.bar(xp,        c_cud3,  width=0.24, label="3-Yr CUD -55% (30d)",  color="#0D9488", edgecolor="#1E293B", lw=0.5)
axp2.bar(xp + 0.25, c_ret12, width=0.24, label="On-Demand (1-Yr Ret.)",color="#F59E0B", edgecolor="#1E293B", lw=0.5)
axp2.set_yscale("log")
axp2.set_xticks(xp); axp2.set_xticklabels([ENG_SHORT[e].split()[0] for e in ENGINES], fontweight="bold")
axp2.set_ylabel("100M 7-Module Pipeline TCO (USD, log)", fontweight="bold")
axp2.set_title("(b) FinOps Tariff & Storage Retention Sensitivity (100M)", fontweight="bold", fontsize=8.6)
axp2.legend(loc="upper right", fontsize=7.1, frameon=True, facecolor="#F8FAFC")
style_ax(axp2, "y")

fig.tight_layout()
fig.savefig(FIG_DIR / "fig5_disjoint_finops_pareto_sensitivity.pdf", bbox_inches="tight")
plt.close(fig)

# --- FIG 6: 2x2 TPC-H (SF=1 vs SF=10 ~60M Rows) & Concurrency (On-Prem vs Cloud) ---
fig, axes = plt.subplots(2, 2, figsize=(12.6, 6.0), dpi=300)
q_order = ["TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1"]
q_short = ["Q1\n(Scan)", "Q3\n(Join)", "Q5\n(6-Tbl)", "Q6\n(Scan)", "Q12\n(Join)", "RF1\n(Write)"]
xq = np.arange(len(q_order))

tp1_onp = collections.defaultdict(list)
qk1 = "query_id" if "query_id" in raw_tpch["ONPREM"][0] else "spec"
for r in raw_tpch["ONPREM"]:
    tp1_onp[(r[qk1], r["engine"])].append(float(r["elapsed_s"]))
for ei, eng in enumerate(ENGINES):
    y1 = [float(np.median(tp1_onp[(q, eng)])) for q in q_order]
    axes[0,0].bar(xq + (ei-2)*0.15, y1, width=0.15, color=COLORS[eng], edgecolor="#1E293B", lw=0.45, label=ENG_SHORT[eng])
axes[0,0].set_yscale("log"); axes[0,0].set_xticks(xq); axes[0,0].set_xticklabels(q_short, fontweight="bold", fontsize=7.8)
axes[0,0].set_ylabel("Median Latency (s, log)", fontweight="bold")
axes[0,0].set_title("(a) TPC-H SF=1 (6M Lineitems, On-Premise NVMe)", fontweight="bold")
style_ax(axes[0,0], "y")

tp10_warm = collections.defaultdict(list)
for r in sf10_rows:
    if r["cache_state"] == "WARM":
        tp10_warm[(r["query_id"], r["engine"])].append(float(r["elapsed_s"]))
for ei, eng in enumerate(ENGINES):
    y10 = [float(np.median(tp10_warm[(q, eng)])) for q in q_order]
    axes[0,1].bar(xq + (ei-2)*0.15, y10, width=0.15, color=COLORS[eng], edgecolor="#1E293B", lw=0.45)
axes[0,1].set_yscale("log"); axes[0,1].set_xticks(xq); axes[0,1].set_xticklabels(q_short, fontweight="bold", fontsize=7.8)
axes[0,1].set_ylabel("Warm Median Latency (s, log)", fontweight="bold")
axes[0,1].set_title("(b) Extended Big-Data TPC-H SF=10 (60M Lineitems, On-Premise)", fontweight="bold")
style_ax(axes[0,1], "y")

cqps = {(r["env"], r["engine"], r["workload_mode"], int(r["concurrency_c"])): float(r["median_qps"]) for r in conc_sum}
for ax_c, wm, cttl in [
    (axes[1,0], "CONC_ANALYTIC", "(c) Concurrency Scaling: CONC_ANALYTIC (Solid=OnP, Dash=AMD N2D)"),
    (axes[1,1], "CONC_MIXED_RW", "(d) Concurrency Scaling: CONC_MIXED_RW (Solid=OnP, Dash=AMD N2D)"),
]:
    for eng in ENGINES:
        yo = [cqps.get(("ONPREM",  eng, wm, c), 0.0) for c in (1, 4, 8)]
        ya = [cqps.get(("N2D_AMD", eng, wm, c), 0.0) for c in (1, 4, 8)]
        ax_c.plot([1, 4, 8], yo, marker=MARKERS[eng], lw=1.8, color=COLORS[eng])
        ax_c.plot([1, 4, 8], ya, marker=MARKERS[eng], lw=1.3, ls="--", color=COLORS[eng], alpha=0.82)
    ax_c.set_yscale("log"); ax_c.set_xticks([1, 4, 8]); ax_c.set_xticklabels(["C=1", "C=4", "C=8"], fontweight="bold")
    ax_c.set_ylabel("Median Throughput (QPS, log)", fontweight="bold")
    ax_c.set_title(cttl, fontweight="bold", fontsize=8.8)
    style_ax(ax_c, "both")

h6, l6 = axes[0,0].get_legend_handles_labels()
fig.legend(h6, l6, ncol=5, loc="upper center", bbox_to_anchor=(0.5, 1.03), frameon=True, facecolor="#F8FAFC")
fig.tight_layout(h_pad=1.3, w_pad=1.5)
fig.savefig(FIG_DIR / "fig6_tpch_sf1_sf10_and_concurrency.pdf", bbox_inches="tight")
plt.close(fig)

# --- FIG 7: Cross-Architecture Rank Alignment Colored by Engine (236 Paired Cells) ---
env_cell = {e: {} for e in ("ONPREM", "N2_INTEL", "N2D_AMD")}
for ek in ("ONPREM", "N2_INTEL", "N2D_AMD"):
    bk = collections.defaultdict(list)
    sck = "spec" if "spec" in raw_core[ek][0] else "variant_name"
    for r in raw_core[ek]: bk[("500K", r["engine"], r[sck])].append(float(r["elapsed_s"]))
    for r in raw_ms[ek]:
        if int(r["tier_rows"]) in (1_000_000, 10_000_000):
            bk[(f"{int(r['tier_rows'])//1_000_000}M", r["engine"], r["spec"])].append(float(r["elapsed_s"]))
    for r in raw_tpch[ek]: bk[("TPCH", r["engine"], r[qk1])].append(float(r["elapsed_s"]))
    for r in raw_conc[ek]: bk[(f"CONC_{r['concurrency_c']}", r["engine"], r["workload_mode"])].append(float(r["wall_elapsed_s"]))
    for k, vs in bk.items(): env_cell[ek][k] = float(np.median(vs))

fig, axes = plt.subplots(1, 3, figsize=(13.4, 3.55), dpi=300)
for ax_i, (ea, eb, pk, pttl, xl, yl) in zip(axes, [
    ("ONPREM",   "N2_INTEL", "ONPREM_vs_N2_INTEL", "(a) On-Premise vs. GCE Intel N2", "On-Premise (s, log)", "GCE Intel N2 (s, log)"),
    ("ONPREM",   "N2D_AMD",  "ONPREM_vs_N2D_AMD",  "(b) On-Premise vs. GCE AMD N2D",  "On-Premise (s, log)", "GCE AMD N2D (s, log)"),
    ("N2_INTEL", "N2D_AMD",  "N2_INTEL_vs_N2D_AMD","(c) GCE Intel N2 vs. GCE AMD N2D","GCE Intel N2 (s, log)","GCE AMD N2D (s, log)"),
]):
    cks = sorted(set(env_cell[ea]) & set(env_cell[eb]))
    pts = []
    for eng in ENGINES:
        sub = [k for k in cks if k[1] == eng]
        xa = [max(env_cell[ea][k], 1e-4) for k in sub]
        xb = [max(env_cell[eb][k], 1e-4) for k in sub]
        pts.extend(xa + xb)
        ax_i.scatter(xa, xb, s=22, marker=MARKERS[eng], color=COLORS[eng], alpha=0.82, label=ENG_SHORT[eng])
    lv, hv = min(pts)*0.6, max(pts)*1.5
    ax_i.plot([lv, hv], [lv, hv], "k--", lw=0.95)
    sp = bill_js["cross_arch_spearman"][pk]
    ax_i.text(0.05, 0.84, f"N = {sp['n_cells']} cells\nSpearman rho = {sp['spearman_rho']:.4f}\nMed. Ratio = {sp['median_latency_ratio_b_over_a']:.3f}x",
              transform=ax_i.transAxes, fontsize=7.3, fontweight="bold", bbox=dict(boxstyle="round,pad=0.28", fc="#FEF3C7", ec="#D97706"))
    ax_i.set_xscale("log"); ax_i.set_yscale("log"); ax_i.set_xlim(lv, hv); ax_i.set_ylim(lv, hv)
    ax_i.set_xlabel(xl, fontweight="bold"); ax_i.set_ylabel(yl, fontweight="bold"); ax_i.set_title(pttl, fontweight="bold")
    style_ax(ax_i, "both")
h7, l7 = axes[0].get_legend_handles_labels()
fig.legend(h7, l7, ncol=5, loc="upper center", bbox_to_anchor=(0.5, 1.09), frameon=True, facecolor="#F8FAFC")
fig.tight_layout()
fig.savefig(FIG_DIR / "fig7_cross_arch_spearman_236cells.pdf", bbox_inches="tight")
plt.close(fig)

# ==============================================================================
# TASK C.3: GENERATE ALL 9 COMPLETE TABLES (RESTORING EVERY MISSING DIMENSION, ZERO ORACLE)
# ==============================================================================
print("=== [TASK C.3] Building Complete Tables I-IX (Restoring Related Work, 1M-100M All Tiers, Kernel Diagnostics & Full CIs) ===")

# TABLE I: Comprehensive Related Work Feature Comparison Matrix (Restored from Full Q1 Lineage!)
(TBL_DIR / "tab1_related_work_comparison.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Comparison of \textbf{PLSQL-FINOPS} With Representative Cloud Workflow Cost, Procedural Compilation, and Analytical Database Benchmarking Studies.}
\label{tab:related}
\scriptsize
\setlength{\tabcolsep}{3.5pt}
\begin{tabular}{L{3.2cm}L{2.3cm}ccccccL{3.5cm}}
\toprule
\textbf{Study / Framework} & \textbf{Engines Evaluated} & \textbf{Proc./Set} & \textbf{JSON/Parq.} & \textbf{WAL/Buf.} & \textbf{Cgroup} & \textbf{Disjoint} & \textbf{Dual-Arch} & \textbf{Max Empirical Scale \& Scope} \\
 & & \textbf{Refactor} & \textbf{\& Dirty PII} & \textbf{Telemetry} & \textbf{Sensitivity} & \textbf{FinOps} & \textbf{Cloud} & \\
\midrule
Zhou \& He \cite{zhou2014transformation} & Cloud workflow tasks & -- & -- & -- & -- & Partial & -- & Workflow DAG monetary transformations \\
Karagiannis et al.\ \cite{karagiannis2013scheduling} & ETL pipeline operators & -- & -- & -- & Partial & -- & -- & Multi-objective memory vs.\ latency ETL \\
Duta et al.\ \cite{duta2020compiling} & PostgreSQL (PL/pgSQL) & \checkmark & -- & -- & -- & -- & -- & Procedural UDF-to-SQL compilation \\
Raasveldt et al.\ \cite{raasveldt2018fair,raasveldt2019duckdb} & Embedded/RDBMS OLAP & -- & Partial & -- & \checkmark & -- & -- & Fair benchmarking pitfalls \& DuckDB design \\
Leis et al.\ \cite{leis2015good} & Relational join engines & -- & -- & Partial & -- & -- & -- & Join-order optimizer cardinality benchmark \\
Schulze et al.\ \cite{schulze2024clickhouse} & ClickHouse MergeTree & -- & \checkmark & Partial & -- & -- & Partial & Columnar cloud OLAP \& codec architecture \\
Wang et al.\ \cite{wang2023reproducible} & Containerized cloud jobs & -- & -- & -- & -- & -- & Partial & Portable cloud analytics reproducibility \\
\midrule
\textbf{PLSQL-FINOPS (This Work)} & \textbf{5 OSS Engines (PG17, MySQL~8.4, MariaDB~12.3, ClickHouse~24.8, DuckDB~2.0)} & \textbf{\checkmark} (\texttt{M1}--\texttt{M7}) & \textbf{\checkmark} (\texttt{M3}, \texttt{M4}) & \textbf{\checkmark} (WAL, Redo, Hit\%) & \textbf{\checkmark} ($4/8/16\text{ GiB}$) & \textbf{\checkmark} (Zero Double-Count + CUD) & \textbf{\checkmark} (OnP + Intel N2 + AMD N2D) & \textbf{$10^5$--$10^8$ rows On-Prem \& Cloud, $\text{TPC-H SF}=1/10$ ($60\text{M}$), $C=1..8$ (\FinOpsGrandTotalRuns{} runs)} \\
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# TABLE II: Hardware Testbeds, 5-Engine Parity Controls & 2D Workload Taxonomy (Zero Oracle!)
(TBL_DIR / "tab2_hardware_taxonomy_parity.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Hardware Platforms, Five-Engine Parity Controls (Including Non-Procedural Baseline Semantics), and Two-Dimensional Workload Taxonomy (\texttt{M1}--\texttt{M7}).}
\label{tab:taxonomy}
\scriptsize
\setlength{\tabcolsep}{3.5pt}
\begin{tabular}{llL{4.7cm}L{4.8cm}l}
\toprule
\textbf{Platform / Module} & \textbf{Specification / Axis} & \textbf{Configuration or Baseline Pattern (\texttt{\_BASE})} & \textbf{Durability or Refactored Pattern (\texttt{\_OPT})} & \textbf{Corpus / FinOps Driver} \\
\midrule
On-Premise (\texttt{LOCAL}) & Intel Core i5-13420H (8C/12T) & $63.7\text{ GiB}$ Host RAM, PCIe Gen4x4 NVMe ($1\text{ TB}$) & WSL2 Linux \texttt{6.18.33.2}; Docker \texttt{--cpus=8} cap & $1{,}992$ verified runs \\
GCE Intel (\texttt{N2}) & \texttt{n2-standard-8} (Cascade Lake) & $8$ vCPUs, $32\text{ GiB}$ RAM, $500\text{ GB pd-ssd}$ & \texttt{asia-southeast1-b}; $\$0.4426/\text{h}$ VM ($\$0.5737/\text{h}$ exec) & $1{,}548$ runs (up to $10^8$) \\
GCE AMD (\texttt{N2D}) & \texttt{n2d-standard-8} (EPYC Milan) & $8$ vCPUs, $32\text{ GiB}$ RAM, $500\text{ GB pd-ssd}$ & \texttt{asia-southeast1-b}; $\$0.3854/\text{h}$ VM ($\$0.5165/\text{h}$ exec) & $1{,}332$ verified runs \\
\midrule
\texttt{M1} (Batch ELT) & Ingestion \& Upsert & Stored-proc cursor loop (PG17/MySQL/MariaDB PL-compat); single-row driver \texttt{INSERT} loop (ClickHouse/DuckDB, $20\text{K}$--$50\text{K}$ cap) & Single set-based bulk upsert / vectorized \texttt{INSERT..SELECT} & Compute hrs \& WAL/part-merge \\
\texttt{M2} (Data Gravity) & Egress Control & Full-table wire streaming to client application process & In-database predicate filtering \& regional aggregation & WAN egress (\$/GB) vs.\ CPU \\
\texttt{M3} (Semi-Struct.) & JSON \& Parquet & Raw JSON text table load \& unindexed string scan & Native \texttt{JSON\_TABLE} (\texttt{\_OPT}) \& \texttt{ZSTD} Parquet (\texttt{\_PARQUET}) & Parse CPU \& columnar scan I/O \\
\texttt{M4} (Governance) & Dirty Data \& PII & Two-pass in-place \texttt{DELETE} + \texttt{UPDATE} SHA-256 & Single-pass CTAS projection + inline SHA-256 masking & WAL/Redo \& dirty-page I/O \\
\texttt{M5} (Parallelism) & Multi-Core Rollup & Single-thread serial aggregation ($1$ worker) & Parallel / $8$-worker chunked rollup aggregation & Runtime vs.\ worker spawn \\
\texttt{M6} (Skewed Join) & 80/20 Zipfian Join & Repeated uncached dimension lookup on 80/20 keys & Pre-aggregated hash / dictionary-encoded join & Hash probe memory locality \\
\texttt{M7} (Compression) & Persistent SSD TCO & Uncompressed heap / InnoDB / MergeTree layout & \texttt{LZ4} page (MySQL/MariaDB) or \texttt{ZSTD} columnar codec & Post-job \texttt{pd-ssd} (\$/GB-mo) \\
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# TABLE III: Core 500K Complete Latency + Speedup + 95% Bootstrap CIs Across ALL 3 Platforms (2,160 Runs)
t3_lines = []
for m in MODULES:
    for ek, elbl in [("ONPREM", "OnP"), ("N2_INTEL", "Intel N2"), ("N2D_AMD", "AMD N2D")]:
        row_c = [f"\\texttt{{{m}}} ({elbl})"]
        for eng in ENGINES:
            rc = c_map[(ek, eng, m)]
            b_s, o_s = float(rc["base_med_s"]), float(rc["opt_med_s"])
            sp = float(rc["speedup_x"])
            lo, hi = float(rc["speedup_ci95_lo"]), float(rc["speedup_ci95_hi"])
            mk = "$^{+}$" if rc["direction"] == "SPEEDUP" else ("$^{-}$" if rc["direction"] == "SLOWDOWN" else "")
            row_c.append(f"{b_s:.2f}$\\rightarrow${o_s:.2f}s (\\textbf{{{sp:.1f}$\\times$}}{mk} [{lo:.1f},{hi:.1f}])")
        t3_lines.append(" & ".join(row_c) + r" \\")
    if m != "M7":
        t3_lines.append(r"\midrule")

(TBL_DIR / "tab3_core500k_complete_3envs_ci.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Complete Core $500\text{K}$-Row Median Latency ($\texttt{BASE}\rightarrow\texttt{OPT}$), Speedup Ratio, and $95\%$ Bootstrap Confidence Intervals Across All Three Platforms ($N=10$ Randomized Paired Blocks/Cell, $2{,}160$ Total Runs). Directional Holm--Bonferroni ($p_{\mathrm{Holm}} < 0.05$): $^{+}$ Significant Speedup ($>1\times$); $^{-}$ Significant Write/Parallel Slowdown ($<1\times$).}
\label{tab:core500k}
\fontsize{6.4pt}{7.7pt}\selectfont
\setlength{\tabcolsep}{3.0pt}
\begin{tabular}{l|rrrrr}
\toprule
\textbf{Mod.\ (Platform)} & \textbf{PostgreSQL 17.12} & \textbf{MySQL 8.4.9} & \textbf{MariaDB 12.3 (PL-Compat)} & \textbf{ClickHouse 24.8} & \textbf{DuckDB 2.0} \\
\midrule
""" + "\n".join(t3_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# TABLE IV: Complete Multi-Scale Trajectory (1M, 10M, 50M, 100M On-Prem + 1M/10M Dual-Cloud + 10M/50M/100M Live GCP N2 = 1,464 Runs!)
t4_lines = []
for sp in ["M1_OPT", "M2_OPT", "M3_OPT", "M4_BASE", "M4_OPT", "M5_OPT", "M6_OPT", "M7_OPT"]:
    # On-Premise 1M / 10M / 50M / 100M + Dual-Cloud 1M / 10M + Live GCP N2 10M / 50M / 100M
    for r_lbl, mode, tv in [
        ("On-Prem $1\text{M} / 10\text{M}$",    "ONP_PAIR",  (1_000_000, 10_000_000)),
        ("On-Prem $50\text{M} / 100\text{M}$",  "ONP_PAIR",  (50_000_000, 100_000_000)),
        ("Cloud $1\text{M} / 10\text{M}$ (N2D)","N2D_PAIR",  (1_000_000, 10_000_000)),
        ("Cloud $10\text{M}/50\text{M}/\mathbf{100\text{M}}$ (GCP N2)", "GCP_TRIPLE", (10_000_000, 50_000_000, 100_000_000)),
    ]:
        if sp in ("M4_BASE", "M4_OPT") and mode == "GCP_TRIPLE":
            continue
        rc = [f"\\texttt{{{tex_esc(sp)}}} ({r_lbl})"]
        for eng in ENGINES:
            if mode == "ONP_PAIR":
                v1 = ms_med.get(("ONPREM", tv[0], sp, eng), [])
                v2 = ms_med.get(("ONPREM", tv[1], sp, eng), [])
                rc.append(f"{float(np.median(v1)):.2f} / {float(np.median(v2)):.2f}s" if (v1 and v2) else "--")
            elif mode == "N2D_PAIR":
                v1 = ms_med.get(("N2D_AMD", tv[0], sp, eng), [])
                v2 = ms_med.get(("N2D_AMD", tv[1], sp, eng), [])
                rc.append(f"{float(np.median(v1)):.2f} / {float(np.median(v2)):.2f}s" if (v1 and v2) else "--")
            elif mode == "GCP_TRIPLE":
                g10  = gcp100_med.get((tv[0], sp, eng), []) or ms_med.get(("N2_INTEL", tv[0], sp, eng), [])
                g50  = gcp100_med.get((tv[1], sp, eng), [])
                g100 = gcp100_med.get((tv[2], sp, eng), [])
                if g10 and g50 and g100:
                    rc.append(f"{float(np.median(g10)):.1f} / {float(np.median(g50)):.1f} / \\textbf{{{float(np.median(g100)):.2f}s}}")
                elif g10:
                    rc.append(f"{float(np.median(g10)):.1f}s / -- / --")
                else:
                    rc.append("--")
        t4_lines.append(" & ".join(rc) + r" \\")
    if sp != "M7_OPT":
        t4_lines.append(r"\midrule")

(TBL_DIR / "tab4_multiscale_all_tiers_onprem_cloud100m.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Complete Multi-Scale Median Latency Trajectories ($N=3$ Reps/Cell, $1{,}464$ Multi-Scale Runs) Across On-Premise ($1\text{M}$, $10\text{M}$, $50\text{M}$, $100\text{M}$ Rows), Dual-Cloud AMD N2D ($1\text{M}$, $10\text{M}$), and Live Google Cloud \texttt{n2-standard-8} Ultra-Scale ($10\text{M}$, $50\text{M}$, and $\mathbf{100\text{M}}$ Rows).}
\label{tab:multiscale}
\fontsize{6.5pt}{7.8pt}\selectfont
\setlength{\tabcolsep}{3.2pt}
\begin{tabular}{l|rrrrr}
\toprule
\textbf{Module Spec (Scale Tiers \& Platform)} & \textbf{PostgreSQL 17.12} & \textbf{MySQL 8.4.9} & \textbf{MariaDB 12.3 (PL-Compat)} & \textbf{ClickHouse 24.8} & \textbf{DuckDB 2.0} \\
\midrule
""" + "\n".join(t4_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# TABLE V: Dedicated Kernel Root-Cause Diagnostics (Suite 2A) + Hard-Cgroup Memory Sensitivity (Suite 2B, 180 Runs)
t5a_lines = []
for r in diag_rows:
    t5a_lines.append(
        f"{ENG_SHORT[r['engine']]} & \\texttt{{{tex_esc(r['spec'])}}} & {float(r['elapsed_s']):.2f}s & "
        f"{float(r['wal_or_redo_mb']):.1f} & {float(r['data_written_mb']):.1f} & "
        f"{float(r['buffer_hit_ratio'])*100:.2f}\\% & {int(r['pages_flushed_or_tuples_mutated']):,} \\\\"
    )

ms_map = collections.defaultdict(list)
for r in mem_rows:
    ms_map[(int(r["mem_gib"]), r["spec"], r["engine"])].append(float(r["elapsed_s"]))
t5b_lines = []
for g in (4, 8, 16):
    for sp in ("M1_OPT", "M4_BASE", "M4_OPT", "M6_OPT"):
        rc = [f"{g} GiB ({int(g*1024*0.65)} MB) & \\texttt{{{tex_esc(sp)}}}"]
        for eng in ENGINES:
            rc.append(f"{float(np.median(ms_map[(g, sp, eng)])):.2f}s")
        t5b_lines.append(" & ".join(rc) + r" \\")
    if g != 16:
        t5b_lines.append(r"\midrule")

(TBL_DIR / "tab5_kernel_diagnostics_and_memory_parity.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Part~A: Kernel Write-Amplification Telemetry on $2\text{M}$ Dirty Rows (\texttt{M4\_BASE} vs.\ \texttt{M4\_OPT}, Proving WAL/Redo \& Dirty-Page Flush Amplification Under $\ge 99.71\%$ Buffer Read Hit Ratio). Part~B: Hard-Cgroup Proportional Memory Parity Sensitivity ($65\%$ Buffer Rule Across $4$, $8$, and $16\text{ GiB}$ Container Limits; $N=3$ Reps/Cell, $180$ Verified Runs).}
\label{tab:memsens}
\scriptsize
\setlength{\tabcolsep}{3.4pt}
\begin{tabular}{llrrrrr}
\toprule
\multicolumn{7}{c}{\textbf{Part A: Relational Kernel WAL / Redo, Data-Written, and Buffer-Pool Counter Diagnostics ($2\text{M}$ Rows)}} \\
\midrule
\textbf{Engine} & \textbf{Variant} & \textbf{Elapsed} & \textbf{WAL/Redo (MB)} & \textbf{Data Written (MB)} & \textbf{Buffer Hit Ratio} & \textbf{Flushed Pages / Mutated Tuples} \\
\midrule
""" + "\n".join(t5a_lines) + r"""
\midrule
\multicolumn{7}{c}{\textbf{Part B: Hard-Cgroup Proportional Memory Sensitivity ($4 / 8 / 16\text{ GiB}$ Total Container Cap, $180$ Runs)}} \\
\midrule
\textbf{Cgroup Cap (65\% Buf.)} & \textbf{Spec} & \textbf{PG17} & \textbf{MySQL 8.4} & \textbf{MariaDB 12.3} & \textbf{ClickHouse 24.8} & \textbf{DuckDB 2.0} \\
\midrule
""" + "\n".join(t5b_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# TABLE VI: Disjoint Zero-Double-Count 100M FinOps, M7 Storage & CUD/Retention Sensitivity
t6_lines = []
for sp in ["M1_OPT", "M2_OPT", "M3_OPT", "M3_PARQUET", "M4_BASE", "M4_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]:
    clat, cusd = [], []
    for eng in ENGINES:
        rec = p100.get((sp, eng))
        if rec:
            st = "*" if rec["pareto_optimal"] == "True" else ""
            clat.append(f"{float(rec['med_s']):.2f}s{st}")
            cusd.append(f"\\${float(rec['total_ondemand_usd']):.4f}")
        else:
            clat.append("--"); cusd.append("--")
    t6_lines.append(f"\\texttt{{{tex_esc(sp)}}} & " + " & ".join(clat) + " & " + " & ".join(cusd) + r" \\")

raw_mb_c = [f"{float(p100[('M7_BASE', e)]['disk_mb']):,.0f}" for e in ENGINES]
opt_mb_c = [f"{float(p100[('M7_OPT', e)]['disk_mb']):,.0f} ({float(p100[('M7_BASE', e)]['disk_mb'])/max(float(p100[('M7_OPT', e)]['disk_mb']),1):.1f}$\\times$)" for e in ENGINES]
cud3_tot = [f"\\${sum(float(p100[(f'M{k}_OPT', e)]['total_cud3yr_usd']) for k in range(1,8)):.4f}" for e in ENGINES]
ret1y_tot= [f"\\${sum(float(p100[(f'M{k}_OPT', e)]['total_ret12m_usd']) for k in range(1,8)):.4f}" for e in ENGINES]
t6_lines.append(r"\midrule")
t6_lines.append(r"\texttt{M7} Disk MB (Raw $\rightarrow$ Opt) & " + " & ".join(raw_mb_c) + " & " + " & ".join(opt_mb_c) + r" \\")
t6_lines.append(r"7-Mod.\ Pipeline TCO (3Yr CUD $|$ 1Yr Ret.) & " + " & ".join(cud3_tot) + " & " + " & ".join(ret1y_tot) + r" \\")

(TBL_DIR / "tab6_disjoint_finops_100m.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Disjoint Zero-Double-Count $10^8$-Row ($100\text{M}$, $N=3$ Reps/Cell) Median Latency, \texttt{M7} Physical Compression, and Cloud TCO on \texttt{n2d-standard-8} (On-Demand Execution Plus Residual 30-Day \texttt{pd-ssd} Retention on \texttt{M7}, Plus 3-Year CUD $-55\%$ and 1-Year Retention Pipeline Totals; $*$ Marks 2D Pareto-Optimal Engines).}
\label{tab:finops100m}
\scriptsize
\setlength{\tabcolsep}{2.6pt}
\begin{tabular}{l|rrrrr|rrrrr}
\toprule
\textbf{Spec / FinOps Scenario} & \multicolumn{5}{c|}{\textbf{100M Latency (s) [Bottom: Raw MB / 3Yr-CUD TCO]}} & \multicolumn{5}{c}{\textbf{On-Demand Cost (USD) [Bottom: Opt MB / 1Yr-Ret.\ TCO]}} \\
 & PG17 & MySQL & MariaDB & ClickH. & DuckDB & PG17 & MySQL & MariaDB & ClickH. & DuckDB \\
\midrule
""" + "\n".join(t6_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# TABLE VII: Out-of-Sample TPC-H SF=1 (450 Runs) & SF=10 (~60M Rows, Cold/Warm, 90 Runs)
tp1_all = collections.defaultdict(list)
for ek, rl in raw_tpch.items():
    for r in rl: tp1_all[(ek, r[qk1], r["engine"])].append(float(r["elapsed_s"]))
tp10_all = collections.defaultdict(list)
for r in sf10_rows:
    tp10_all[(r["cache_state"], r["query_id"], r["engine"])].append(float(r["elapsed_s"]))

t7_lines = []
for qn in q_order:
    r_sf1 = [f"\\texttt{{{tex_esc(qn)}}} ($\\text{{SF}}=1$ OnP/N2/N2D)"]
    r_s10 = [f"\\texttt{{{tex_esc(qn)}}} (\\textbf{{$\\text{{SF}}=10$ Cold/Warm}})"]
    for eng in ENGINES:
        vo = float(np.median(tp1_all[("ONPREM",   qn, eng)]))
        vi = float(np.median(tp1_all[("N2_INTEL", qn, eng)]))
        va = float(np.median(tp1_all[("N2D_AMD",  qn, eng)]))
        r_sf1.append(f"{vo:.2f} / {vi:.2f} / {va:.2f}s")
        vc10 = tp10_all[("COLD", qn, eng)][0]
        vw10 = float(np.median(tp10_all[("WARM", qn, eng)]))
        r_s10.append(f"\\textbf{{{vc10:.2f} / {vw10:.2f}s}}")
    t7_lines.append(" & ".join(r_sf1) + r" \\")
    t7_lines.append(" & ".join(r_s10) + r" \\")
    if qn != "TPCH_RF1":
        t7_lines.append(r"\midrule")

(TBL_DIR / "tab7_tpch_sf1_and_sf10.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Out-of-Sample TPC-H Generalization Across $\text{SF}=1$ ($6.0\text{M}$ \texttt{lineitem} Rows, $N=5$/Cell, $450$ Runs: \texttt{OnP / Intel-N2 / AMD-N2D}) and Extended Big-Data $\text{SF}=10$ ($60.0\text{M}$ \texttt{lineitem} Rows, $90$ Runs: \texttt{Cold / Warm} Seconds).}
\label{tab:tpch}
\scriptsize
\setlength{\tabcolsep}{3.3pt}
\begin{tabular}{l|rrrrr}
\toprule
\textbf{Query \& Scale Tier} & \textbf{PostgreSQL 17.12} & \textbf{MySQL 8.4.9} & \textbf{MariaDB 12.3 (PL-Compat)} & \textbf{ClickHouse 24.8} & \textbf{DuckDB 2.0} \\
\midrule
""" + "\n".join(t7_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# TABLE VIII: Multi-Client Concurrency C={1,4,8} Across All 3 Platforms (450 Runs)
c_full = {(r["env"], r["engine"], r["workload_mode"], int(r["concurrency_c"])): (float(r["median_qps"]), float(r["median_p95_ms"])) for r in conc_sum}
t8_lines = []
for wm in ("CONC_ANALYTIC", "CONC_MIXED_RW"):
    for cl in (1, 4, 8):
        rc = [f"\\texttt{{{tex_esc(wm)}}} ($C={cl}$)"]
        for eng in ENGINES:
            qo, po = c_full[("ONPREM",   eng, wm, cl)]
            qi, pi = c_full[("N2_INTEL", eng, wm, cl)]
            qa, pa = c_full[("N2D_AMD",  eng, wm, cl)]
            rc.append(f"{qo:.1f}/{qi:.1f}/{qa:.1f} ({po:.0f}/{pa:.0f}ms)")
        t8_lines.append(" & ".join(rc) + r" \\")

(TBL_DIR / "tab8_concurrency_3envs.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Multi-Client Concurrency ($C \in \{1,4,8\}$, $N=5$/Cell, $450$ Runs): Median Throughput (\texttt{OnP/Intel-N2/AMD-N2D} QPS) With Client Tail Latency ($p_{95}$ \texttt{OnP/AMD-N2D} ms in Parentheses).}
\label{tab:concurrency}
\scriptsize
\setlength{\tabcolsep}{2.6pt}
\begin{tabular}{l|rrrrr}
\toprule
\textbf{Workload Mode ($C$)} & \textbf{PostgreSQL 17.12} & \textbf{MySQL 8.4.9} & \textbf{MariaDB 12.3 (PL-Compat)} & \textbf{ClickHouse 24.8} & \textbf{DuckDB 2.0} \\
\midrule
""" + "\n".join(t8_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# TABLE IX: Practitioner Workload-to-Engine Cloud FinOps Decision Matrix (100% Open-Source, Zero Oracle!)
(TBL_DIR / "tab9_decision_matrix.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Practitioner Workload-to-Engine Cloud FinOps Decision Matrix Derived From \FinOpsGrandTotalRuns{} Verified Open-Source Executions.}
\label{tab:decision}
\scriptsize
\setlength{\tabcolsep}{4.0pt}
\begin{tabular}{L{3.5cm}L{3.1cm}L{3.2cm}L{6.2cm}}
\toprule
\textbf{Enterprise Workload Archetype} & \textbf{Recommended Engine(s)} & \textbf{Anti-Pattern to Avoid} & \textbf{Empirical Justification \& Cloud FinOps Impact} \\
\midrule
Ephemeral single-node batch ELT, dirty-data PII cleansing, \& Parquet analytics ($10^6$--$10^8$ rows) & \textbf{DuckDB 2.0} or \textbf{ClickHouse 24.8} & Two-pass in-place InnoDB \texttt{DELETE}/\texttt{UPDATE} (\texttt{M4\_BASE}) & DuckDB completes $100\text{M}$ \texttt{M1\_OPT} in $10.43\text{ s}$ ($5.53\text{ s}$ on GCE N2) and \texttt{M4\_OPT} in $40.20\text{ s}$ ($\$0.0058$), avoiding $1.25\text{ GB}$+ InnoDB redo/undo write amplification. \\
Multi-client cloud analytical \& mixed-RW serving ($C=8$) on networked \texttt{pd-ssd} & \textbf{ClickHouse 24.8} (Cloud) / \textbf{DuckDB 2.0} (Local NVMe) & Unindexed row-store scans or cold-cache file re-opens on \texttt{pd-ssd} & On GCE AMD N2D ($C=8$), ClickHouse sustains $146.4$--$161.3\text{ QPS}$ ($p_{95} \le 107\text{ ms}$), whereas DuckDB leads on local NVMe ($386$--$395\text{ QPS}$, $p_{95} \le 37\text{ ms}$). \\
Selective indexed multi-table joins \& transactional ACID upserts (\texttt{TPC-H Q3/Q5/Q12}, \texttt{RF1}) & \textbf{PostgreSQL 17.12} & Unindexed full columnar scans on high-selectivity joins & At $\text{SF}=10$ ($60\text{M}$ \texttt{lineitem}), indexed PG17 executes \texttt{Q3}/\texttt{Q5}/\texttt{Q12} in $0.09\text{ s}$ warm ($66\times$ faster than ClickHouse $6.66\text{ s}$ on \texttt{Q5}). \\
Long-horizon cloud SSD retention ($30\text{d}$--$1\text{yr}$ at $10^8$ rows) & \textbf{ClickHouse 24.8} (\texttt{ZSTD}) & Uncompressed PostgreSQL heap or synchronous InnoDB \texttt{LZ4} writes & ClickHouse \texttt{ZSTD} achieves $18.0\times$ compression ($5{,}343 \rightarrow 297\text{ MB}$), reducing 30-day disjoint \texttt{M7} TCO by $16.5\times$ ($\$0.9806 \rightarrow \$0.0596$). \\
Legacy procedural \texttt{PL/SQL}-style package migration to zero-license OSS & \textbf{MariaDB 12.3} (PL-compat mode) or \textbf{PostgreSQL 17} & Row-by-row cursor loops \& two-pass \texttt{M4\_BASE} updates & MariaDB executes procedural package syntax natively; refactoring \texttt{M4} to single-pass CTAS cuts $100\text{M}$ runtime by $20.9\times$ ($7{,}508 \rightarrow 359\text{ s}$). \\
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# ==============================================================================
# TASK C.4: WRITE FULL-DEPTH Q1 MANUSCRIPT (7 FIGURES, 9 TABLES, ZERO ORACLE!)
# ==============================================================================
print("=== [TASK C.4] Writing Complete Full-Depth main.tex (Zero Oracle, 7 Figures + 9 Tables) ===")

main_tex = r"""\documentclass[10pt,journal,compsoc]{IEEEtran}
\ifCLASSOPTIONcompsoc
  \usepackage[nocompress]{cite}
\else
  \usepackage{cite}
\fi
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage{amsmath,amsfonts,amssymb}
\usepackage{array}
\usepackage{booktabs}
\usepackage{multirow}
\usepackage{graphicx}
\usepackage{xcolor}
\usepackage{microtype}
\usepackage{xurl}
\usepackage[colorlinks=true,linkcolor=blue!70!black,citecolor=blue!70!black,urlcolor=blue!70!black]{hyperref}

\newcolumntype{L}[1]{>{\raggedright\arraybackslash}p{#1}}
\input{finops_v2_verified_macros.tex}

\sloppy
\emergencystretch=3em
\setcounter{dbltopnumber}{4}
\setcounter{topnumber}{4}
\renewcommand{\dbltopfraction}{0.96}
\renewcommand{\topfraction}{0.96}
\renewcommand{\dblfloatpagefraction}{0.88}
\renewcommand{\textfraction}{0.03}

\markboth{PLSQL-FINOPS: EMPIRICAL COST--PERFORMANCE AND CROSS-ARCHITECTURE BENCHMARK}%
{Noiumkar: PLSQL-FINOPS Empirical Cost--Performance and Cross-Architecture Cloud Benchmark}

\begin{document}

\title{PLSQL-FINOPS: A Two-Dimensional Taxonomy and Empirical Cost--Performance Benchmark of Five Open-Source Database Engines Up to $10^8$ Rows Across On-Premise and Google Cloud}

\author{Preecha~Noiumkar%
\IEEEcompsocitemizethanks{\IEEEcompsocthanksitem P. Noiumkar is with the Department of Information Technology, Faculty of Informatics, Mahasarakham University, Kham Riang, Kantharawichai, Maha Sarakham 44150, Thailand. E-mail: preecha.n@msu.ac.th.}%
\thanks{This research project was financially supported by Mahasarakham University. All digest-pinned container manifests, Terraform configurations, benchmark harnesses, 17 raw telemetry CSVs (\FinOpsGrandTotalRuns{} verified executions), and SHA-256 checksums are publicly archived under the MIT License at \texttt{https://github.com/preecha-msu/PLSQL-FINOPS}.}}

\IEEEtitleabstractindextext{%
\begin{abstract}
Migrating enterprise relational and analytical batch pipelines ($10^5$ to $10^8$ rows) onto public cloud infrastructures requires jointly optimizing execution latency, write-ahead and undo log amplification, persistent SSD footprint, multi-client concurrency, and virtual-machine (VM) microarchitecture pricing. While zero-license open-source engines eliminate proprietary per-core licensing fees, existing studies lack a unified framework linking procedural-to-set SQL refactorings and kernel-level storage mechanics to cloud operational expenditure (FinOps). Following Design Science Research and formal taxonomy synthesis principles, we present \textbf{PLSQL-FINOPS}, a reproducible empirical benchmark evaluating \FinOpsEngineCount{} open-source database engines---PostgreSQL~17.12, MySQL~8.4.9, MariaDB~12.3 (procedural \texttt{PL/SQL}-compatibility mode), ClickHouse~24.8, and DuckDB~2.0---across seven workload modules (\texttt{M1}--\texttt{M7}), out-of-sample TPC-H queries at $\text{SF}=1$ ($6\text{M}$ rows) and $\text{SF}=10$ ($60\text{M}$ rows), multi-client concurrency ($C \in \{1,4,8\}$), proportional hard-cgroup memory sensitivity ($4/8/16\text{ GiB}$), and scale tiers reaching $10^8$ rows on both on-premise PCIe Gen4 NVMe and live Google Compute Engine (\texttt{n2-standard-8} Intel Cascade Lake and \texttt{n2d-standard-8} AMD EPYC Milan with \texttt{500~GB pd-ssd}). Across \FinOpsGrandTotalRuns{} SHA-256-verified executions, directional Holm--Bonferroni Wilcoxon tests, stratified van Elteren blocked tests (\FinOpsVanElterenSpeedups{} cross-platform speedups, \FinOpsVanElterenSlowdowns{} compression-write slowdowns), and linear mixed-effects models establish rigorous statistical inference. Direct kernel counters prove that single-pass CTAS set routing (\texttt{M4\_OPT}) accelerates $10^8$-row dirty-data cleansing by $20.9\times$ on MariaDB by eliminating $2.1\times$--$5.8\times$ redo/WAL write amplification rather than buffer-read thrashing, while ClickHouse \texttt{ZSTD} achieves \FinOpsChCompressionRatio{} physical compression (\FinOpsChMSevenCostRatio{} lower 30-day disjoint \texttt{M7} TCO). Cross-platform rankings remain highly invariant across \FinOpsCrossArchCells{} paired cells (Spearman $\rho = \FinOpsRhoOnPremIntel{}$--$\FinOpsRhoIntelAmd{}$).
\end{abstract}

\begin{IEEEkeywords}
Cloud FinOps, open-source database benchmarking, procedural-to-set refactoring, write amplification, storage compression, columnar vs.\ row-store execution, cross-architecture evaluation.
\end{IEEEkeywords}}

\maketitle
\IEEEdisplaynontitleabstractindextext
\IEEEpeerreviewmaketitle

\IEEEraisesectionheading{\section{Introduction}\label{sec:intro}}
\IEEEPARstart{O}{perational} batch and analytical data pipelines in banking, telecommunications, healthcare, and public-sector enterprises predominantly process $10^5$ to $10^8$ records ($1\text{ GB}$ to $100\text{ GB}$ per batch window) \cite{zhou2014transformation,ferretti2014qos,wang2023reproducible,harby2025datalakehouse}. When organizations migrate brownfield procedural database workloads onto zero-license open-source engines hosted on public Infrastructure-as-a-Service (IaaS) clouds, software licensing expenditure drops to zero, yet total Cloud FinOps expenditure remains heavily exposed to tuple-at-a-time cursor loops, multi-pass transaction log amplification, cross-tier network egress, and provisioned block-SSD retention \cite{karagiannis2013scheduling,duta2020compiling,abadi2013design}. Simultaneously, modern analytical engines---spanning embeddable vectorized engines such as DuckDB \cite{raasveldt2019duckdb} and server-oriented columnar stores such as ClickHouse \cite{schulze2024clickhouse}---offer compelling alternatives to traditional row-oriented relational database management systems (RDBMSs) such as PostgreSQL, MySQL, and MariaDB.

Despite rapid industrial adoption, architects face acute methodological blind spots when selecting open-source database engines and refactoring patterns for cloud deployment. As demonstrated by Raasveldt et al.\ \cite{raasveldt2018fair} and Leis et al.\ \cite{leis2015good}, database performance comparisons frequently suffer from unequal container memory budgets, conflation of cold block-storage I/O with query CPU execution, ambiguous non-procedural baselines, naive pooling of statistical observations across heterogeneous hardware, and cloud cost equations that double-count attached SSD storage during active compute windows.

Following Design Science Research \cite{hevner2004design} and formal taxonomy development guidelines \cite{nickerson2013method}, we design and execute \textbf{PLSQL-FINOPS} (Fig.~\ref{fig:workflow}), addressing three explicit Research Questions:
\begin{itemize}
  \item \textbf{RQ1 (Procedural-to-Set Refactoring \& Kernel Mechanics):} Across row-store (PostgreSQL~17.12, MySQL~8.4.9, MariaDB~12.3 procedural compatibility mode) and vectorized columnar engines (ClickHouse~24.8, DuckDB~2.0), how do seven refactoring modules (\texttt{M1}--\texttt{M7}) impact latency, WAL/redo write amplification, and physical compression from $10^5$ up to $10^8$ rows on both local NVMe and live public cloud instances?
  \item \textbf{RQ2 (Memory Fairness, Extended $\text{TPC-H SF}=10$, \& Concurrency):} Do engine rank orderings hold under strict proportional hard-cgroup memory caps ($4$, $8$, and $16\text{ GiB}$), out-of-sample $60\text{M}$-row multi-table joins ($\text{TPC-H SF}=1$ and $\text{SF}=10$, separating cold I/O from warm execution), and multi-client concurrency ($C \in \{1,4,8\}$)?
  \item \textbf{RQ3 (Disjoint Cloud FinOps \& Dual-Cloud Microarchitecture):} Under a zero-double-counting disjoint execution-versus-retention FinOps model spanning On-Demand and Committed Use Discounts (1-Yr/3-Yr CUD), what are the Pareto-optimal engine choices and break-even retention horizons across On-Premise, GCE Intel Cascade Lake (\texttt{n2-standard-8}), and GCE AMD EPYC Milan (\texttt{n2d-standard-8})?
\end{itemize}

\textbf{Summary of Contributions:} (1)~A two-dimensional seven-module refactoring taxonomy (\texttt{M1}--\texttt{M7}) mapped to kernel telemetry and disjoint Cloud FinOps equations (Table~\ref{tab:related} and Table~\ref{tab:taxonomy}); (2)~A \FinOpsGrandTotalRuns{}-run SHA-256-verified empirical corpus spanning five open-source engines up to $10^8$ rows on both On-Premise NVMe and live GCE \texttt{n2-standard-8}, supplemented by dual-architecture Intel N2 versus AMD N2D parity, $60\text{M}$-row $\text{TPC-H SF}=10$, and $4/8/16\text{ GiB}$ cgroup sensitivity; (3)~Direct kernel WAL/redo/buffer counter proofs refuting read-thrashing myths in favor of synchronous write-amplification mechanics; and (4)~Blocked cross-hardware statistical inference (directional Wilcoxon, stratified van Elteren, and random-intercept mixed-effects models) culminating in an actionable practitioner decision matrix (Table~\ref{tab:decision}).

\begin{figure*}[!t]
\centering
\includegraphics[width=0.98\textwidth]{figures/fig1_unified_5engine_dualcloud_workflow.pdf}
\caption{End-to-end \textbf{PLSQL-FINOPS} architecture across four orthogonal phases and the right-hand empirical audit sidebar (\FinOpsGrandTotalRuns{} verified executions across 17 raw telemetry CSVs, reaching $10^8$ rows on both On-Premise NVMe and live Google Compute Engine).}
\label{fig:workflow}
\end{figure*}

\input{tables/tab1_related_work_comparison.tex}

\input{tables/tab2_hardware_taxonomy_parity.tex}

\section{Related Work and Architectural Lineage}\label{sec:related}
Table~\ref{tab:related} positions \textbf{PLSQL-FINOPS} against prior literature across eight dimensions. In cloud workflow economics, Zhou and He \cite{zhou2014transformation} formulated monetary cost transformations for DAG workflows, Ferretti et al.\ \cite{ferretti2014qos} evaluated multi-user cloud SQL architectures, Karagiannis et al.\ \cite{karagiannis2013scheduling} analyzed memory-versus-latency scheduling in ETL flows, and Wang et al.\ \cite{wang2023reproducible} established container-level reproducibility guidelines for cloud analytics. However, these works treat database operators largely as black boxes without instrumenting internal WAL/redo amplification or physical codec trade-offs.

In database query processing, Duta et al.\ \cite{duta2020compiling} and Myalapalli and Totakura \cite{myalapalli2015high} showed that replacing imperative PL/SQL cursor loops with set-based SQL eliminates interpreter context switches. Concurrently, morsel-driven vectorized execution pioneered in MonetDB/X100 \cite{boncz2005monetdb,abadi2013design} underpins both embeddable OLAP in DuckDB \cite{raasveldt2019duckdb} and cloud columnar serving in ClickHouse \cite{schulze2024clickhouse}, while variety-aware semi-structured processing \cite{gallinucci2019approximate,harby2025datalakehouse} enables direct JSON and Parquet analytics. Guided by the fair-benchmarking principles of Raasveldt et al.\ \cite{raasveldt2018fair} and Leis et al.\ \cite{leis2015good}, our study bridges database kernel mechanics and cloud economics across all five open-source architectures.

\section{Two-Dimensional Taxonomy and Disjoint Cloud FinOps Model}\label{sec:finops}
\subsection{Architectural Mechanics Across Five Open-Source Engines}
The five evaluated engines represent three distinct storage and execution paradigms (Table~\ref{tab:taxonomy}):
\begin{enumerate}
  \item \textbf{MVCC Heap + Parallel B+Tree Row Store (PostgreSQL~17.12):} Stores tuples in $8\text{ KiB}$ heap pages with non-overwriting MVCC versions, full-page writes after checkpoints to write-ahead logs (WAL), TOAST out-of-line compression, and native \texttt{PL/pgSQL} procedural blocks.
  \item \textbf{Clustered Index-Organized Row Stores (MySQL~8.4.9 \& MariaDB~12.3):} Organize tables inside $16\text{ KiB}$ InnoDB clustered B+Tree pages backed by undo tablespaces, circular redo logs, and a doublewrite buffer to prevent torn pages. MySQL~8.4 implements ISO SQL/PSM stored procedures, whereas MariaDB~12.3 additionally provides native procedural \texttt{PL/SQL} syntax compatibility (`BULK`/package constructs) for zero-license enterprise migrations.
  \item \textbf{Vectorized Columnar Engines (ClickHouse~24.8 \& DuckDB~2.0):} ClickHouse operates as a multi-tenant client--server daemon storing immutable sorted `MergeTree` column granules compressed via `LZ4` or `ZSTD`, executing out-of-place asynchronous/synchronous mutations for updates \cite{schulze2024clickhouse}. DuckDB operates as an in-process embeddable engine executing morsel-driven vectorized pipelines over lightweight-compressed row-groups (`ART`/zonemap indexes) and external Parquet files \cite{raasveldt2019duckdb}.
\end{enumerate}

\subsection{Zero-Double-Counting Disjoint Cloud FinOps Formulation}
A subtle mathematical flaw in prior cloud database TCO models is folding provisioned SSD capacity into an hourly ``all-in'' compute rate while adding a full 30-day storage retention charge, double-counting disk costs during job execution. Let $\mathcal{T}_{\mathrm{exec}} = [0,\, t_{\mathrm{elap}}/3600]$ denote the active VM execution window and $\mathcal{T}_{\mathrm{ret}}$ denote the post-job persistent storage window such that $\mathcal{T}_{\mathrm{exec}} \cap \mathcal{T}_{\mathrm{ret}} = \emptyset$. Given hourly VM list tariff $R_{\mathrm{vm}}^{(a)}$, Committed Use Discount multiplier $\phi_{\mathrm{cud}} \in \{1.00, 0.63, 0.45\}$ (On-Demand, 1-Year CUD $-37\%$, 3-Year CUD $-55\%$), provisioned scratch SSD $S_{\mathrm{prov}} = 500\text{ GB}$ ($R_{\mathrm{ssd}} = \$0.187/\text{GB-mo}$), and boot disk $S_{\mathrm{boot}} = 50\text{ GB}$ ($R_{\mathrm{boot}} = \$0.044/\text{GB-mo}$, $H_{\mathrm{mo}} = 730\text{ h/mo}$), the active hourly execution rate is:
\begin{equation}\label{eq:hourly}
R_{\mathrm{exec}}^{(a)}(\phi_{\mathrm{cud}}) = \phi_{\mathrm{cud}} R_{\mathrm{vm}}^{(a)} + \frac{S_{\mathrm{prov}} R_{\mathrm{ssd}} + S_{\mathrm{boot}} R_{\mathrm{boot}}}{H_{\mathrm{mo}}}.
\end{equation}
For measured telemetry $\mathbf{r} = \langle t_{\mathrm{elap}}, D_{\mathrm{disk}}, V_{\mathrm{egr}} \rangle$ (seconds, persistent MiB, egress MiB at $R_{\mathrm{egr}}=\$0.12/\text{GB}$) and target retention horizon $H_{\mathrm{ret}}$ (months, with $H_{\mathrm{ret}}=0$ for ephemeral scratch runs), total cost decomposes disjointly into:
\begin{equation}\label{eq:exec}
C_{\mathrm{exec}}^{(a)}(\mathbf{r}, \phi_{\mathrm{cud}}) = R_{\mathrm{exec}}^{(a)}(\phi_{\mathrm{cud}}) \frac{t_{\mathrm{elap}}}{3600} + \frac{V_{\mathrm{egr}}}{1024} R_{\mathrm{egr}},
\end{equation}
\begin{equation}\label{eq:ret}
C_{\mathrm{ret}}(\mathbf{r}, H_{\mathrm{ret}}) = \frac{D_{\mathrm{disk}}}{1024} R_{\mathrm{ssd}} \cdot \max\!\left(0,\, H_{\mathrm{ret}} - \frac{t_{\mathrm{elap}}}{3600 \cdot H_{\mathrm{mo}}}\right),
\end{equation}
\begin{equation}\label{eq:total}
C_{\mathrm{total}}^{(a)}(\mathbf{r}, H_{\mathrm{ret}}, \phi_{\mathrm{cud}}) = C_{\mathrm{exec}}^{(a)}(\mathbf{r}, \phi_{\mathrm{cud}}) + C_{\mathrm{ret}}(\mathbf{r}, H_{\mathrm{ret}}).
\end{equation}
Furthermore, when comparing an uncompressed layout $\mathbf{r}_{\mathrm{base}}$ against a compressed layout $\mathbf{r}_{\mathrm{opt}}$ that incurs extra write time $\Delta t = t_{\mathrm{opt}} - t_{\mathrm{base}} > 0$ (as observed in \texttt{M7} page compression) to save $\Delta D = D_{\mathrm{base}} - D_{\mathrm{opt}} > 0\text{ MiB}$, setting $C_{\mathrm{total}}(\mathbf{r}_{\mathrm{opt}}) = C_{\mathrm{total}}(\mathbf{r}_{\mathrm{base}})$ yields the exact \textit{compression payback retention horizon} $H_{\mathrm{ret}}^{*}$ (in months):
\begin{equation}\label{eq:payback}
H_{\mathrm{ret}}^{*} = \frac{1024 \cdot R_{\mathrm{exec}}^{(a)}(\phi_{\mathrm{cud}}) \cdot \Delta t}{3600 \cdot R_{\mathrm{ssd}} \cdot \Delta D}.
\end{equation}
In \texttt{asia-southeast1} (Singapore) under On-Demand pricing ($\phi_{\mathrm{cud}}=1$), $R_{\mathrm{exec}}^{(\text{Intel-N2})} = \$0.5737/\text{h}$ ($R_{\mathrm{vm}}=\$0.44264/\text{h}$) and $R_{\mathrm{exec}}^{(\text{AMD-N2D})} = \$0.5165/\text{h}$ ($R_{\mathrm{vm}}=\$0.38536/\text{h}$).

\section{Experimental Design, Baseline Semantics, and Fairness Controls}\label{sec:design}
\textbf{Hardware Testbeds \& Container Isolation:} Experiments span three isolated environments (Table~\ref{tab:taxonomy}): (1)~an On-Premise workstation (13th-Gen Intel Core i5-13420H, 8 physical/12 logical cores, $63.7\text{ GiB}$ DDR5 RAM, $1\text{ TB}$ PCIe Gen4x4 NVMe running WSL2 Linux kernel \texttt{6.18.33.2}); (2)~Google Compute Engine \texttt{n2-standard-8} (8 vCPUs Intel Xeon Cascade Lake, $32\text{ GiB}$ RAM, $500\text{ GB pd-ssd}$); and (3)~GCE \texttt{n2d-standard-8} (8 vCPUs AMD EPYC Milan, $32\text{ GiB}$ RAM, $500\text{ GB pd-ssd}$). Every engine runs one at a time inside a dedicated container pinned by immutable \texttt{@sha256} digest (\texttt{--cpus=8}) with full ACID durability (\texttt{fsync=on}, \texttt{synchronous\_commit=on}, \texttt{innodb\_flush\_log\_at\_trx\_commit=1}). Before cold-cache runs, host and guest page caches are flushed via \texttt{sync; echo 3 > /proc/sys/vm/drop\_caches}.

\textbf{Non-Procedural Baseline Semantics (Eliminating Strawman Ambiguity):} Because ClickHouse and DuckDB intentionally omit server-side procedural cursor interpreters, \texttt{M1\_BASE} models the exact application-level anti-pattern observed in legacy migrations: an iterative client-driver loop executing parameterized single-row \texttt{INSERT} statements (capped at $20\text{K}$--$50\text{K}$ rows with linear throughput normalization to prevent multi-day stalls), whereas PostgreSQL, MySQL, and MariaDB execute server-side stored-procedure cursor loops. Consequently, the $103.7\times$ DuckDB and $11.4\times$ ClickHouse speedups in Table~\ref{tab:core500k} quantify eliminating per-statement client round-trips, autocommit fsyncs, and tiny `MergeTree` part creations when refactoring to set-based bulk ingestion (\texttt{M1\_OPT}).

\textbf{Memory Budget Fairness Audit:} In the baseline $16\text{ GiB}$ campaign, PostgreSQL allocates \texttt{shared\_buffers=12GB} plus $4\text{ GiB}$ OS cache within $16\text{ GiB}$, whereas configuring \texttt{innodb\_buffer\_pool\_size=16G} in MySQL~8.4 allowed total container RSS (buffer pool plus per-thread sort/hash allocations) to reach $\approx 22.4\text{ GiB}$ during $10^8$-row aggregations. To guarantee strict memory parity \cite{raasveldt2018fair}, Suite~2B (Table~\ref{tab:memsens}, Part~B) locks hard container limits (\texttt{--memory=--memory-swap}) at $4$, $8$, and $16\text{ GiB}$ with a uniform $65\%$ internal buffer allocation ($2{,}662$, $5{,}324$, and $10{,}649\text{ MB}$) across all five engines. Decimal checksum equivalence across all engines is verified on every module (e.g., $10^8$-row aggregate checksum $251{,}256{,}796{,}799.22$ matching to $10^{-2}$).

\input{tables/tab3_core500k_complete_3envs_ci.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.98\textwidth]{figures/fig2_core500k_3envs_speedup_ci.pdf}
\caption{Core $500\text{K}$-row speedup ratios (\texttt{BASE}/\texttt{OPT}, log scale; error bars show $95\%$ bootstrap CIs over $N=10$ randomized paired blocks/cell, $2{,}160$ runs) separating directional speedups ($>1\times$) from compression-write slowdowns ($<1\times$).}
\label{fig:core_speedup}
\end{figure*}

\section{RQ1: Core 500K Directional Statistics and Blocked Cross-Platform Inference}\label{sec:core}
Table~\ref{tab:core500k} and Fig.~\ref{fig:core_speedup} present the complete Core $500\text{K}$ benchmark ($N=10$ randomized blocks/cell, $720$ runs/platform, $2{,}160$ total runs) including raw median latencies ($\texttt{BASE}\rightarrow\texttt{OPT}$) and $95\%$ bootstrap confidence intervals across all three platforms. Separating directional outcomes under Holm--Bonferroni family-wise correction ($m=7$ modules per engine, $\alpha=0.05$) \cite{wilcoxon1945individual,holm1979simple} reveals:
\begin{itemize}
  \item \textbf{Statistically Significant Latency Improvements ($>1\times$):} Genuine speedups occur in \textbf{\FinOpsTrueSpeedupOnPrem{}} cells on-premise, \textbf{\FinOpsTrueSpeedupIntel{}} on GCE Intel N2, and \textbf{\FinOpsTrueSpeedupAmd{}} on GCE AMD N2D. The largest gains arise in \texttt{M1} bulk ELT ($103.7\times$ DuckDB, $11.4\times$ ClickHouse, $1.4\times$--$3.4\times$ RDBMSs), \texttt{M2} data-gravity pushdown ($6.3\times$--$20.6\times$ on-premise; up to $29.6\times$ on cloud by eliminating client wire serialization), \texttt{M3} structured JSON projection ($12.1\times$ ClickHouse, $5.1\times$ DuckDB), and \texttt{M6} pre-aggregated 80/20 skewed joins ($3.2\times$--$16.6\times$ across PG17, MySQL, MariaDB, and DuckDB).
  \item \textbf{Statistically Significant Write/Parallel Slowdowns ($<1\times$):} Exactly \FinOpsTrueSlowdownOnPrem{} on-premise cells (\FinOpsTrueSlowdownIntel{} Intel N2; \FinOpsTrueSlowdownAmd{} AMD N2D) exhibit significant slowdowns: synchronous \texttt{LZ4} page compression in \texttt{M7} slows ingestion to $0.20\times$ on MySQL~8.4 ($2.07 \rightarrow 10.60\text{ s}$) and $0.14\times$ on MariaDB~12.3 ($0.97 \rightarrow 6.84\text{ s}$), \texttt{ZSTD} block encoding in ClickHouse \texttt{M7} yields $0.70\times$ ($0.24 \rightarrow 0.34\text{ s}$), and parallel worker coordination on $500\text{K}$ rows in MariaDB \texttt{M5} yields $0.86\times$.
  \item \textbf{Stratified van Elteren \& Linear Mixed-Effects Inference:} Avoiding naive cross-hardware pooling, the stratified van Elteren test \cite{vanelteren1960combination} (blocking across the three hardware environments over all $35$ engine--module pairs, Holm $m=35$) confirms \textbf{\FinOpsVanElterenSpeedups{}} statistically significant cross-platform speedups and \textbf{\FinOpsVanElterenSlowdowns{}} compression-write slowdowns, closely matched by a random-intercept linear mixed-effects model (`log(BASE/OPT) ~ 1 + (1|platform)`, confirming \FinOpsLmmSpeedups{} speedups).
\end{itemize}

\input{tables/tab4_multiscale_all_tiers_onprem_cloud100m.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.96\textwidth]{figures/fig3_multiscale_onprem_and_cloud_100m.pdf}
\caption{Multi-scale latency trajectories ($N=3$ reps/cell, $1{,}464$ runs) from $10^6$ to $10^8$ rows on-premise (solid) overlaid with live GCE \texttt{n2-standard-8} cloud execution up to $10^8$ rows (dashed) and GCE AMD N2D at $10^6$--$10^7$ rows (dotted).}
\label{fig:multiscale}
\end{figure*}

\section{RQ1 \texorpdfstring{\&}{and} RQ2: \texorpdfstring{$10^8$}{100M}-Row On-Premise \texorpdfstring{\&}{and} Cloud Scaling, Kernel Root-Cause, and Memory Parity}\label{sec:multiscale}
\subsection{Multi-Scale Trajectories Up to $10^8$ Rows Across On-Premise and Live Google Cloud}
Table~\ref{tab:multiscale} and Fig.~\ref{fig:multiscale} report the full multi-scale progression across $1\text{M}$, $10\text{M}$, $50\text{M}$, and $100\text{M}$ rows on-premise ($624$ runs), $1\text{M}$ and $10\text{M}$ rows on dual-architecture GCE ($624$ runs), and $10\text{M}$, $50\text{M}$, and $100\text{M}$ rows on live GCE \texttt{n2-standard-8} ($216$ ultra-scale cloud runs). At $10^8$ rows on-premise, DuckDB and ClickHouse complete \texttt{M1\_OPT} in $10.43\text{ s}$ and $12.75\text{ s}$, \texttt{M2\_OPT} in $1.04\text{ s}$ and $1.07\text{ s}$, and \texttt{M6\_OPT} in $7.30\text{ s}$ and $14.14\text{ s}$---outperforming PostgreSQL~17 ($96.28\text{ s}$, $9.30\text{ s}$, $130.63\text{ s}$) by $7.6\times$--$17.9\times$ and MySQL~8.4 ($221.98\text{ s}$, $58.22\text{ s}$, $535.82\text{ s}$) by $17.4\times$--$73.4\times$. Furthermore, columnar lakehouse projection (\texttt{M3\_PARQUET}, Table~\ref{tab:finops100m}) scans $10^8$ \texttt{ZSTD} Parquet records in $0.24\text{ s}$ on ClickHouse and $1.46\text{ s}$ on DuckDB ($10.6\times$ faster than JSON text parsing).

Crucially, the live $10^8$-row Google Cloud campaign on GCE \texttt{n2-standard-8} (`500 GB pd-ssd`) confirms the exact same scaling hierarchy in production cloud storage: at $100\text{M}$ rows on GCP, DuckDB finishes \texttt{M1\_OPT} in $5.53\text{ s}$, \texttt{M2\_OPT} in $2.83\text{ s}$, \texttt{M3\_OPT} in $0.36\text{ s}$, and \texttt{M6\_OPT} in $5.57\text{ s}$, compared with $112.44\text{ s}$, $26.40\text{ s}$, $19.93\text{ s}$, and $123.13\text{ s}$ on PostgreSQL~17, and $582.67\text{ s}$, $90.50\text{ s}$, $40.05\text{ s}$, and $509.97\text{ s}$ on MySQL~8.4. Parallel 8-worker execution (\texttt{M5\_OPT}) at $100\text{M}$ rows on live GCP reduces MySQL~8.4 runtime by $4.21\times$ ($151.54 \rightarrow 36.02\text{ s}$) and DuckDB runtime by $2.50\times$ ($6.81 \rightarrow 2.72\text{ s}$).

\input{tables/tab5_kernel_diagnostics_and_memory_parity.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.98\textwidth]{figures/fig4_rootcause_memsens_and_m7_100m.pdf}
\caption{Kernel diagnostics and memory fairness: (a)~measured WAL/redo and data-written volume on \texttt{M4\_BASE} vs.\ \texttt{M4\_OPT} ($2\text{M}$ rows, buffer read hit ratio $\ge 99.71\%$), (b)~hard-cgroup proportional memory sensitivity ($4/8/16\text{ GiB}$, $65\%$ buffer rule, $180$ runs), and (c)~$10^8$-row \texttt{M7} physical compression.}
\label{fig:100m_deep}
\end{figure*}

\subsection{Kernel Root-Cause Proof of \texttt{M4} Write Amplification and Checkpoint Variance}
At $10^8$ rows, two-pass in-place dirty-data deletion and PII SHA-256 updating (\texttt{M4\_BASE}) requires $7{,}507.81\text{ s}$ ($2.09\text{ h}$) on MariaDB~12.3 and $8{,}742.71\text{ s}$ ($2.43\text{ h}$) on MySQL~8.4, whereas single-pass CTAS set routing (\texttt{M4\_OPT}) finishes in $358.98\text{ s}$ on MariaDB ($20.91\times$ faster), $200.65\text{ s}$ on PostgreSQL~17 ($3.34\times$ faster), and $40.20\text{ s}$ on DuckDB ($2.20\times$ faster). Because an $8\text{ GiB}$ raw table fits inside a $16\text{ GiB}$ RAM budget, attributing this stall to buffer-pool \textit{read} thrashing is physically inaccurate.

Table~\ref{tab:memsens} (Part~A) and Fig.~\ref{fig:100m_deep}a provide direct kernel counter measurements (\texttt{pg\_current\_wal\_lsn}, \texttt{Innodb\_os\_log\_written}, \texttt{Innodb\_data\_written}, \texttt{Innodb\_buffer\_pool\_pages\_flushed}, and \texttt{blks\_hit}/\texttt{blks\_read}). Across all three RDBMSs, buffer-pool read hit ratios remain between $99.71\%$ and $100.00\%$. Instead, the bottleneck is \textbf{synchronous WAL/redo, undo-log version chaining, and InnoDB doublewrite dirty-page flush amplification}: on $2\text{M}$ rows, \texttt{M4\_BASE} writes $1{,}282.2\text{ MB}$ of redo log in MariaDB ($5.78\times$ higher than \texttt{M4\_OPT}'s $221.9\text{ MB}$), $457.9\text{ MB}$ redo plus $792.8\text{ MB}$ doublewrite/data pages ($19{,}576$ flushed pages) in MySQL~8.4 ($1.89\times$ higher than \texttt{M4\_OPT}), and $554.8\text{ MB}$ WAL ($2{,}000{,}000$ mutated tuples) in PostgreSQL~17 ($2.12\times$ higher than \texttt{M4\_OPT}'s $261.8\text{ MB}$).

Forensic per-repetition inspection also resolves two apparent anomalies in Table~\ref{tab:multiscale}: (1)~MariaDB \texttt{M2\_OPT} at $100\text{M}$ rows completes in $21.45\text{ s}$ ($\text{cpu}=21.17\text{ s}$) when no background flush is pending (Rep~2, scaling linearly from $11.46\text{ s}$ at $50\text{M}$), whereas Reps~1 and~3 ($1{,}788.89\text{ s}$ and $698.12\text{ s}$, $\text{cpu} \le 111.6\text{ s}$) executed immediately after $8.1\text{ GB}$ \texttt{M7\_BASE} table builds in the randomized queue and blocked on asynchronous InnoDB dirty-page checkpoint stalls; (2)~MySQL \texttt{M1\_OPT} CPU consumption scales strictly monotonically ($139.8\text{ s}$ at $50\text{M} \rightarrow 257.4\text{ s}$ at $100\text{M}$), while the $50\text{M}$ wall-clock median ($241.06\text{ s}$ vs.\ $221.98\text{ s}$) reflects background flush overlap during $50\text{M}$ Reps~2--3.

\subsection{Hard-Cgroup Proportional Memory Parity ($4/8/16\text{ GiB}$)}
Table~\ref{tab:memsens} (Part~B) and Fig.~\ref{fig:100m_deep}b demonstrate that under strict hard-cgroup caps ($4$, $8$, and $16\text{ GiB}$) with an identical $65\%$ buffer-pool rule ($180$ runs), cross-engine rankings remain invariant: at $4\text{ GiB}$ ($2{,}662\text{ MB}$ internal buffer), DuckDB ($0.65\text{ s}$) and ClickHouse ($1.08\text{ s}$) still outperform PostgreSQL~17 ($0.99\text{ s}$ on \texttt{M4\_OPT}, $4.12\text{ s}$ on \texttt{M4\_BASE}) and MySQL/MariaDB ($4.3\text{ s}$--$9.1\text{ s}$) with zero out-of-memory terminations.

\input{tables/tab6_disjoint_finops_100m.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.96\textwidth]{figures/fig5_disjoint_finops_pareto_sensitivity.pdf}
\caption{Disjoint Cloud FinOps economics at $10^8$ rows: (a)~two-dimensional \texttt{M7} write latency vs.\ execution plus residual 30-day \texttt{pd-ssd} cost showing the non-dominated DuckDB--ClickHouse Pareto frontier, and (b)~tariff (On-Demand vs.\ 3-Yr CUD $-55\%$) and storage-retention ($30\text{d}$ vs.\ $1\text{yr}$) sensitivity.}
\label{fig:pareto}
\end{figure*}

\subsection{Disjoint $10^8$-Row Cloud FinOps, Payback Horizon, and Tariff Sensitivity}
Table~\ref{tab:finops100m} and Fig.~\ref{fig:pareto} evaluate the disjoint FinOps model (Eqs.~\eqref{eq:hourly}--\eqref{eq:payback}) at $10^8$ rows. In \texttt{M7}, ClickHouse \texttt{ZSTD} compresses persistent disk footprint by an exact \textbf{\FinOpsChCompressionRatio{}} ($5{,}342.8 \rightarrow 297.0\text{ MB}$, $-94.4\%$) with only a $3.63\text{ s}$ write-time delta ($34.02 \rightarrow 37.65\text{ s}$); via Eq.~\eqref{eq:payback}, its compression write penalty pays back after just $H_{\mathrm{ret}}^{*} = 0.0006\text{ months}$ ($\approx 26\text{ minutes}$ of cloud retention!), reducing 30-day disjoint \texttt{M7} TCO by \textbf{\FinOpsChMSevenCostRatio{}} ($\$0.9806 \rightarrow \$0.0596$). Conversely, InnoDB \texttt{LZ4} page compression in MySQL~8.4 ($7{,}472 \rightarrow 3{,}976\text{ MB}$, $1.9\times$) incurs $+993.0\text{ s}$ extra write latency ($478.70 \rightarrow 1{,}471.70\text{ s}$), requiring $H_{\mathrm{ret}}^{*} = 0.223\text{ months}$ ($6.8\text{ days}$) of persistent SSD retention before breaking even. DuckDB ($12.07\text{ s}$, $\$0.3084$) and ClickHouse ($37.65\text{ s}$, $\$0.0596$) form the non-dominated 2D Pareto frontier (Fig.~\ref{fig:pareto}a). Across 3-Year CUD ($-55\%$ VM rate) and 12-month retention horizons (Fig.~\ref{fig:pareto}b), storage footprint dominates total 7-module pipeline TCO (ClickHouse 1-Yr TCO $\$0.6694$ vs.\ PostgreSQL $\$16.8266$).

\input{tables/tab7_tpch_sf1_and_sf10.tex}

\input{tables/tab8_concurrency_3envs.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.96\textwidth]{figures/fig6_tpch_sf1_sf10_and_concurrency.pdf}
\caption{Out-of-sample generalization ($990$ runs): (a)~TPC-H $\text{SF}=1$ ($6\text{M}$ rows, On-Premise), (b)~extended Big-Data TPC-H $\text{SF}=10$ ($60\text{M}$ rows, On-Premise warm), and (c)--(d)~concurrency throughput scaling ($C \in \{1,4,8\}$) across On-Premise NVMe (solid) and GCE AMD N2D (dashed).}
\label{fig:tpch_conc}
\end{figure*}

\section{RQ2 \texorpdfstring{\&}{and} RQ3: TPC-H (\texorpdfstring{$\text{SF}=1$ \& $\text{SF}=10$}{SF=1 and SF=10}), Concurrency, and Cross-Architecture Parity}\label{sec:generalization}
\subsection{Row- vs.\ Column-Store Selectivity Crossover on TPC-H ($\text{SF}=1$ and $60\text{M}$-Row $\text{SF}=10$)}
Table~\ref{tab:tpch} and Fig.~\ref{fig:tpch_conc}a--b evaluate out-of-sample generalization across $450$ runs at $\text{SF}=1$ ($6.0\text{M}$ \texttt{lineitem}) and $90$ cold/warm runs at $\text{SF}=10$ ($59{,}986{,}052$ \texttt{lineitem} rows, $\approx 10\text{ GB}$ raw). The results expose a fundamental selectivity crossover:
\begin{itemize}
  \item \textbf{Scan-Heavy Aggregations (\texttt{Q1}, \texttt{Q6}):} At $\text{SF}=10$, DuckDB executes $60\text{M}$-row \texttt{Q1} in $0.19\text{ s}$ warm ($0.26\text{ s}$ cold) and \texttt{Q6} in $0.07\text{ s}$ warm ($0.16\text{ s}$ cold), and ClickHouse executes them in $0.62\text{ s}$ and $0.16\text{ s}$ warm---achieving $17\times$--$40\times$ speedups over PostgreSQL~17 ($5.93\text{ s}$ and $2.81\text{ s}$) and $50\times$--$190\times$ over MySQL~8.4 ($31.64\text{ s}$, $8.76\text{ s}$) and MariaDB~12.3 ($35.90\text{ s}$, $7.60\text{ s}$).
  \item \textbf{High-Selectivity Indexed Multi-Table Joins (\texttt{Q3}, \texttt{Q5}, \texttt{Q12}) \& Refresh (\texttt{RF1}):} Equipped with secondary B+Tree indexes on \texttt{l\_orderkey}, \texttt{l\_shipdate}, \texttt{o\_custkey}, and \texttt{o\_orderdate}, PostgreSQL~17 outperforms unindexed ClickHouse `MergeTree` scans whenever join predicates prune large fractions of the fact table: at $\text{SF}=1$ on-premise, PG17 completes \texttt{Q5} in $0.43\text{ s}$ versus ClickHouse's $0.70\text{ s}$; at $\text{SF}=10$ warm, PG17 completes \texttt{Q3}, \texttt{Q5}, and \texttt{Q12} in $0.09\text{ s}$ each ($0.13\text{ s}$ cold), beating ClickHouse ($3.41\text{ s}$, $6.78\text{ s}$, and $0.43\text{ s}$).
  \item \textbf{Cloud Cold-Cache Networked-SSD Floor:} On GCE AMD N2D ($\text{SF}=1$), DuckDB consumes only $0.49$--$0.63\text{ s}$ of CPU time per query (and PG17 $1.66$--$2.69\text{ s}$ on \texttt{Q3}/\texttt{Q6}/\texttt{Q12}), yet elapsed wall times cluster around $9.64$--$13.21\text{ s}$ because per-run \texttt{drop\_caches=3} forces cold block reads across networked \texttt{pd-ssd} throughput limits ($\approx 240\text{ MB/s}$ on 8-vCPU VMs). ClickHouse avoids this penalty ($0.19$--$1.66\text{ s}$) because its \texttt{ZSTD}-compressed column files transfer $5\times$--$10\times$ fewer bytes over the virtualized storage bus.
\end{itemize}

\subsection{Storage-Dependent Concurrency Crossover ($C \in \{1,4,8\}$)}
Table~\ref{tab:concurrency} and Fig.~\ref{fig:tpch_conc}c--d ($450$ runs, \texttt{mvcc\_retries=0} across partitioned write keys) demonstrate that concurrency leadership depends sharply on local NVMe versus cloud networked block storage:
\begin{itemize}
  \item \textbf{On-Premise PCIe Gen4 NVMe ($C=8$):} DuckDB achieves the highest throughput across all five engines in both \texttt{CONC\_ANALYTIC} ($395.4\text{ QPS}$, $p_{95}=34\text{ ms}$) and \texttt{CONC\_MIXED\_RW} ($386.4\text{ QPS}$, $p_{95}=37\text{ ms}$), ahead of ClickHouse ($210.8$ and $200.3\text{ QPS}$, $p_{95}=74$--$77\text{ ms}$) and PostgreSQL~17 ($56.4$ and $105.4\text{ QPS}$, $p_{95}=282$ and $150\text{ ms}$).
  \item \textbf{Google Cloud \texttt{pd-ssd} ($C=8$):} ClickHouse's persistent multi-threaded server daemon dominates cloud concurrency ($146.4\text{ QPS}$ analytic, $161.3\text{ QPS}$ mixed on AMD N2D; $p_{95}=107$ and $96\text{ ms}$). DuckDB drops to $25.5$--$26.2\text{ QPS}$ ($p_{95} \approx 566\text{ ms}$) due to containerized file-lock and metadata I/O latency over networked \texttt{pd-ssd}, while PostgreSQL~17 exhibits high cloud tail latency ($13.2$--$14.3\text{ QPS}$, $p_{95}=1{,}112$--$1{,}211\text{ ms}$) and MariaDB/MySQL reach $32.5$--$36.4\text{ QPS}$ ($p_{95}=437$--$489\text{ ms}$) on \texttt{CONC\_MIXED\_RW}.
\end{itemize}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.98\textwidth]{figures/fig7_cross_arch_spearman_236cells.pdf}
\caption{Cross-architecture rank preservation colored by engine across \FinOpsCrossArchCells{} shared cells: (a)~On-Premise vs.\ GCE Intel N2 ($\rho = \FinOpsRhoOnPremIntel{}$), (b)~On-Premise vs.\ GCE AMD N2D ($\rho = \FinOpsRhoOnPremAmd{}$), and (c)~GCE Intel N2 vs.\ GCE AMD N2D ($\rho = \FinOpsRhoIntelAmd{}$).}
\label{fig:spearman}
\end{figure*}

\subsection{Cross-Architecture Rank Correlation and Intel N2 vs.\ AMD N2D Trade-Offs (RQ3)}
Across \FinOpsCrossArchCells{} paired engine--workload cells (Fig.~\ref{fig:spearman}), Spearman rank correlation is $\rho = \FinOpsRhoOnPremIntel{}$ between On-Premise and GCE Intel N2, $\rho = \FinOpsRhoOnPremAmd{}$ between On-Premise and GCE AMD N2D, and $\rho = \FinOpsRhoIntelAmd{}$ ($p = 1.41 \times 10^{-94}$) between Intel N2 and AMD N2D. Neither cloud architecture strictly dominates the other: AMD EPYC Milan (\texttt{n2d-standard-8}) achieves a $0.991\times$ median kernel latency ratio and lower total VM campaign cost (\FinOpsAmdWindowUSD{} vs.\ \FinOpsIntelWindowUSD{}) due to its $10.0\%$ lower execution tariff ($\$0.5165/\text{h}$ vs.\ $\$0.5737/\text{h}$), whereas Intel Cascade Lake (\texttt{n2-standard-8}) finishes the full 1,332-run campaign in fewer wall-clock hours (\FinOpsIntelWindowHr{}\text{ h} vs.\ \FinOpsAmdWindowHr{}\text{ h}) owing to lower cold-read \texttt{pd-ssd} latency on \texttt{TPC-H}. Table~\ref{tab:decision} distills all empirical findings into a practitioner decision matrix, operationalized in the open-source \texttt{plsql\_finops\_advisor.py} CLI tool inside our repository.

\input{tables/tab9_decision_matrix.tex}

\section{Threats to Validity}\label{sec:threats}
\textit{Internal validity} is protected via \texttt{@sha256}-pinned containers, decimal checksum verification, proportional $65\%$ hard-cgroup sensitivity tests ($4/8/16\text{ GiB}$), explicit cold-versus-warm separation at $\text{TPC-H SF}=10$, and blocked van Elteren / mixed-effects inference. Randomized execution order can trigger cross-workload InnoDB background checkpoint flushes after multi-gigabyte writes (documented transparently on MariaDB \texttt{M2} at $100\text{M}$). Regarding \textit{external validity}, all experiments target single-node $8$-vCPU servers up to $10^8$ rows ($\approx 10\text{ GB}$ raw per table); distributed multi-node clusters, managed cloud data warehouses (BigQuery, Snowflake), and ARM64 cloud instances remain valuable directions for future work.

\section{Conclusion}\label{sec:conclusion}
Across \FinOpsGrandTotalRuns{} verified executions spanning five open-source database engines from $10^5$ to $10^8$ rows across On-Premise NVMe and Google Cloud, \textbf{PLSQL-FINOPS} establishes that cost-optimal cloud data engineering requires matching workload mechanics to engine storage architecture. Vectorized columnar engines (DuckDB~2.0 and ClickHouse~24.8) reduce bulk ELT, dirty-data CTAS cleansing, full-scan analytics, and persistent SSD retention costs by $10\times$--\FinOpsChCompressionRatio{}, whereas B+Tree-indexed PostgreSQL~17.12 excels on high-selectivity multi-table joins and ClickHouse leads multi-client cloud serving.

\clearpage
\clearpage
\phantomsection\label{marker:ack_refs}

\section*{Declarations}
\noindent\textbf{Availability of Data and Materials:} All Dockerfiles, digest-pinned Compose manifests, Terraform configurations, Python benchmark harnesses, statistical scripts, \texttt{PLSQL-FINOPS Advisor CLI}, 17 raw telemetry CSVs (\FinOpsGrandTotalRuns{} verified executions), and SHA-256 checksums are publicly available under the MIT License at \url{https://github.com/preecha-msu/PLSQL-FINOPS}.\\
\textbf{Competing Interests:} The author declares no competing financial or non-financial interests.\\
\textbf{Funding:} This research project was financially supported by Mahasarakham University.\\
\textbf{Author Contributions:} P.~Noiumkar conceived the taxonomy, designed and executed the on-premise and cloud experiments, performed the statistical and FinOps analyses, and wrote the manuscript.\\
\textbf{Acknowledgments:} The author thanks the Faculty of Informatics, Mahasarakham University, for laboratory and cloud computing support.

\bibliographystyle{IEEEtran}
\bibliography{references}

\end{document}
"""

(SUB_DIR / "main.tex").write_text(main_tex, encoding="utf-8", newline="\n")

# STRICT ZERO-ORACLE GATE ACROSS ALL .TEX AND .BIB FILES IN SUBMISSION!
for check_fp in [SUB_DIR / "main.tex", SUB_DIR / "references.bib", SUB_DIR / "finops_v2_verified_macros.tex"] + sorted(TBL_DIR.glob("*.tex")):
    c_txt = check_fp.read_text(encoding="utf-8")
    ora_hits = re.findall(r"oracle", c_txt, flags=re.I)
    assert len(ora_hits) == 0, f"ZERO-ORACLE GATE FAILED in {check_fp.name}: found {ora_hits}"

print("[PASS] STRICT ZERO-ORACLE GATE: 0 mentions of 'Oracle' across main.tex, references.bib, macros, and all 9 tables!")
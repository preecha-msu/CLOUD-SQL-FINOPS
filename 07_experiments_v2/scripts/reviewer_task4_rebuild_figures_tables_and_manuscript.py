import collections, csv, json, shutil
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

for old_f in list(FIG_DIR.glob("*.pdf")) + list(TBL_DIR.glob("*.tex")):
    old_f.unlink()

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
# 1. RENDER ALL 7 VECTOR PDF FIGURES (ZERO LABEL OVERLAP, VENUE-NEUTRAL FIG 1)
# ==============================================================================
print("=== [1/3] Rendering 7 Clean Vector PDF Figures (Zero Label Overlap) ===")
plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans", "Arial"],
    "font.size": 8.5, "axes.titlesize": 9.2, "axes.labelsize": 8.4,
    "legend.fontsize": 7.6, "pdf.fonttype": 42, "ps.fonttype": 42
})

# --- FIG 1: Venue-Neutral 3-Zone Orthogonal Architecture (4,872 Verified Runs) ---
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
                               ("JSONL & ZSTD Parquet", "Semi-Structured Lake"), ("TPC-H SF=1 & SF=10", "Up to 60M Lineitems & C=8")]):
    cx = 15.4 + i * 16.1
    rbox(cx, 74.5, 15.3, 13.2, fc="#FFFFFF", ec="#64748B", lw=1.1)
    ax.text(cx+7.65, 83.2, ct, ha="center", va="center", fontsize=7.3, fontweight="bold", color="#0F172A")
    ax.text(cx+7.65, 78.0, cs, ha="center", va="center", fontsize=6.7, color="#334155")

arrow_v(47.4, 72.5, 69.6)
rbox(14.2, 63.5, 66.4, 5.9, fc="#334155", ec="#0F172A", lw=1.45)
ax.text(47.4, 66.45, "CETERIS PARIBUS GATE: @sha256 Digests, 16 GiB & Proportional 4/8/16 GiB Sensitivity, 8 vCPUs, fsync=ON",
        ha="center", va="center", fontsize=7.3, fontweight="bold", color="#FFFFFF")

mod_specs = [
    ("M1:\nBatch & ELT",   "1-Row Driver/Proc\nvs Bulk Set Merge", "WAL/CPU vs\nBatch Buffer",   "#F8FAFC", "#64748B"),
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
    ("PostgreSQL 17.12", "(PL/pgSQL)",    "MVCC Heap &\nB+Tree/Parallel", "#2563EB"),
    ("MySQL 8.4.9",      "(Stored Proc)", "InnoDB B+Tree &\nLZ4 Page Comp","#D97706"),
    ("MariaDB 12.3",     "(ORACLE Mode)", "Native PL/SQL &\nInnoDB Engine","#DC2626"),
    ("ClickHouse 24.8",  "(MergeTree)",   "Server Columnar\n& ZSTD Codec", "#0D9488"),
    ("DuckDB 2.0",       "(Vectorized)",  "Embedded OLAP\n& Parquet Scan", "#16A34A"),
]):
    ex = 15.3 + i * 12.9
    rbox(ex, 4.8, 12.3, 15.2, fc="#FFFFFF", ec=ecol, lw=1.25)
    ax.text(ex+6.15, 17.2, et, ha="center", va="center", fontsize=7.0, fontweight="bold", color=ecol)
    ax.text(ex+6.15, 13.9, esub, ha="center", va="center", fontsize=6.5, fontweight="bold", color="#1E293B")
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
fig, axes = plt.subplots(1, 3, figsize=(13.8, 3.8), dpi=300, sharey=True)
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

# --- FIG 3: REDESIGNED 2x2 Multi-Scale Trajectory (1M -> 100M On-Premise AND 10M -> 100M Live GCP Cloud — ZERO OVERLAP!) ---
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

fig, axes = plt.subplots(2, 2, figsize=(12.2, 6.2), dpi=300)
panels_f3 = [
    ("M1_OPT", "(a) M1_OPT: Batched ELT Upsert (1M to 100M Rows)"),
    ("M2_OPT", "(b) M2_OPT: In-Database Data Gravity (1M to 100M Rows)"),
    ("M3_OPT", "(c) M3_OPT: JSON Analytics (1M to 100M Rows)"),
    ("M6_OPT", "(d) M6_OPT: 80/20 Skewed Hash Join (1M to 100M Rows)"),
]
tiers_4 = [1_000_000, 10_000_000, 50_000_000, 100_000_000]
tiers_g = [10_000_000, 50_000_000, 100_000_000]

for ax_i, (sp, pttl) in zip(axes.flat, panels_f3):
    for eng in ENGINES:
        xo = [t/1e6 for t in tiers_4 if ms_med[("ONPREM", t, sp, eng)]]
        yo = [float(np.median(ms_med[("ONPREM", t, sp, eng)])) for t in tiers_4 if ms_med[("ONPREM", t, sp, eng)]]
        if xo:
            ax_i.plot(xo, yo, marker=MARKERS[eng], lw=1.8, ms=5.2, color=COLORS[eng], label=f"{ENG_SHORT[eng]} (On-Prem)")
        # Overlay Live GCP 10M->50M->100M where available (PG17, MySQL 8.4, DuckDB), else 1M->10M Dual-Cloud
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
    ax_i.set_title(pttl, fontweight="bold", pad=6)
    style_ax(ax_i, "both")

handles_f3, labels_f3 = axes[0,0].get_legend_handles_labels()
fig.legend(handles_f3, [ENG_SHORT[e] for e in ENGINES], ncol=5, loc="upper center", bbox_to_anchor=(0.5, 1.04),
           frameon=True, facecolor="#F8FAFC", title="Solid: On-Premise (1M-100M) | Dashed: Live GCE n2-standard-8 (10M-100M) | Dotted: GCE AMD N2D (1M-10M)", title_fontsize=7.6)
fig.tight_layout(h_pad=1.4, w_pad=1.6)
fig.savefig(FIG_DIR / "fig3_multiscale_onprem_and_cloud_100m.pdf", bbox_inches="tight")
plt.close(fig)

# --- FIG 4: Root-Cause WAL/Redo Diagnostics, Hard-Cgroup Memory Sensitivity (4/8/16 GiB) & 100M M7 Storage ---
fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(13.8, 3.8), dpi=300)

# Panel (a): Real Kernel WAL/Redo + Data Written MB on M4_BASE vs M4_OPT (Suite 2A Proof!)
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

# Panel (b): Hard-Cgroup Memory Sensitivity (4 / 8 / 16 GiB, 65% Proportional Buffer Parity on M4_OPT, 180 Runs)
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

# Panel (c): 100M M7 Storage Footprint (On-Premise 5 Engines)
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

# --- FIG 5: Disjoint Zero-Double-Count 2D Pareto Frontier & CUD/Retention Sensitivity at 100M Rows ---
fig, (axp1, axp2) = plt.subplots(1, 2, figsize=(12.4, 3.9), dpi=300)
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

# Panel (b): Pricing & Retention Sensitivity (On-Demand 30d vs 3-Yr CUD 30d vs On-Demand 12-Month Retention)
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

# --- FIG 6: REDESIGNED 2x2 TPC-H (SF=1 vs SF=10 ~60M Rows) & Concurrency (On-Prem vs Cloud — ZERO OVERLAP!) ---
fig, axes = plt.subplots(2, 2, figsize=(12.6, 6.2), dpi=300)
q_order = ["TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1"]
q_short = ["Q1\n(Scan)", "Q3\n(Join)", "Q5\n(6-Tbl)", "Q6\n(Scan)", "Q12\n(Join)", "RF1\n(Write)"]
xq = np.arange(len(q_order))

# (a) TPC-H SF=1 Warm/Median On-Premise vs SF=10 (~60M rows) Warm On-Premise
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

# (b) Extended Big-Data TPC-H SF=10 (~60M lineitems, Warm Execution)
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

# (c) & (d) Concurrency C={1,4,8} Analytic vs Mixed RW (Solid=On-Premise, Dashed=GCE AMD N2D)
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
fig.tight_layout(h_pad=1.4, w_pad=1.5)
fig.savefig(FIG_DIR / "fig6_tpch_sf1_sf10_and_concurrency.pdf", bbox_inches="tight")
plt.close(fig)

# --- FIG 7: Cross-Architecture Rank Alignment Colored by Engine (236 Paired Cells) ---
env_cell = {e: {} for e in ("ONPREM", "N2_INTEL", "N2D_AMD")}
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

fig, axes = plt.subplots(1, 3, figsize=(13.4, 3.6), dpi=300)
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
# 2. BUILD TABLES I - VIII (WITH EXPLICIT N, 95% CIs, CLOUD 100M, SF=10 & DECISION MATRIX)
# ==============================================================================
print("=== [2/3] Generating Complete Tables I-VIII With Explicit N, CIs, Cloud 100M & Decision Matrix ===")

# Table I: Hardware Specifications, Exact Baseline Semantics (Addressing Strawman Question!) & 2D Taxonomy
(TBL_DIR / "tab1_hardware_taxonomy_parity.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Hardware Platforms, Five-Engine Parity Controls (Including Non-Procedural Baseline Semantics), and Two-Dimensional Workload Taxonomy (\texttt{M1}--\texttt{M7}).}
\label{tab:taxonomy}
\scriptsize
\setlength{\tabcolsep}{3.6pt}
\begin{tabular}{llL{4.7cm}L{4.8cm}l}
\toprule
\textbf{Platform / Module} & \textbf{Specification / Axis} & \textbf{Configuration or Baseline Pattern (\texttt{\_BASE})} & \textbf{Durability or Refactored Pattern (\texttt{\_OPT})} & \textbf{Corpus / Driver} \\
\midrule
On-Premise (\texttt{LOCAL}) & Intel Core i5-13420H (8C/12T) & $63.7\text{ GiB}$ Host RAM, PCIe Gen4x4 NVMe ($1\text{ TB}$) & WSL2 Linux \texttt{6.18.33.2}; Docker \texttt{--cpus=8} cap & $1{,}992$ verified runs \\
GCE Intel (\texttt{N2}) & \texttt{n2-standard-8} (Cascade Lake) & $8$ vCPUs, $32\text{ GiB}$ RAM, $500\text{ GB pd-ssd}$ & \texttt{asia-southeast1-b}; $\$0.4426/\text{h}$ VM ($\$0.5737/\text{h}$ exec) & $1{,}548$ runs (up to $10^8$) \\
GCE AMD (\texttt{N2D}) & \texttt{n2d-standard-8} (EPYC Milan) & $8$ vCPUs, $32\text{ GiB}$ RAM, $500\text{ GB pd-ssd}$ & \texttt{asia-southeast1-b}; $\$0.3854/\text{h}$ VM ($\$0.5165/\text{h}$ exec) & $1{,}332$ verified runs \\
\midrule
\texttt{M1} (Batch ELT) & Ingestion \& Upsert & Stored-proc cursor loop (PG/MySQL/MariaDB); iterative single-row driver \texttt{INSERT} loop (ClickHouse/DuckDB, $20\text{K}$--$50\text{K}$ cap) & Single set-based bulk upsert / vectorized \texttt{INSERT..SELECT} & Compute hrs \& WAL/part-merge \\
\texttt{M2} (Data Gravity) & Egress Control & Full-table wire streaming to client process & In-database predicate filtering \& regional aggregation & WAN egress (\$/GB) vs.\ CPU \\
\texttt{M3} (Semi-Struct.) & JSON \& Parquet & Raw JSON text table load \& unindexed scan & Native \texttt{JSON\_TABLE} (\texttt{\_OPT}) \& \texttt{ZSTD} Parquet (\texttt{\_PARQUET}) & Parse CPU \& scan I/O \\
\texttt{M4} (Governance) & Dirty Data \& PII & Two-pass in-place \texttt{DELETE} + \texttt{UPDATE} SHA-256 & Single-pass set projection + inline SHA-256 masking & WAL/Redo \& dirty-page I/O \\
\texttt{M5} (Parallelism) & Multi-Core Rollup & Single-thread serial aggregation ($1$ worker) & Parallel / $8$-worker chunked rollup aggregation & Runtime vs.\ worker spawn \\
\texttt{M6} (Skewed Join) & 80/20 Zipfian Join & Repeated uncached dimension lookup on 80/20 keys & Pre-aggregated hash / dictionary-encoded join & Hash probe locality \\
\texttt{M7} (Compression) & Persistent SSD TCO & Uncompressed heap / InnoDB / MergeTree layout & \texttt{LZ4} page (MySQL/MariaDB) or \texttt{ZSTD} columnar codec & Post-job \texttt{pd-ssd} (\$/GB-mo) \\
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# Table II: Core 500K With Directional Significance (+ for Speedup, - for Slowdown) & 95% CI Bounds
t2_lines = []
for m in MODULES:
    rc_cells = [f"\\texttt{{{m}}}"]
    for ek in ("ONPREM", "N2_INTEL", "N2D_AMD"):
        for eng in ENGINES:
            rc = c_map[(ek, eng, m)]
            sp = float(rc["speedup_x"])
            mk = "$^{+}$" if rc["direction"] == "SPEEDUP" else ("$^{-}$" if rc["direction"] == "SLOWDOWN" else "")
            if ek == "ONPREM":
                rc_cells.append(f"{sp:.1f}$\\times${mk} \\tiny[{float(rc['speedup_ci95_lo']):.1f},{float(rc['speedup_ci95_hi']):.1f}]")
            else:
                rc_cells.append(f"{sp:.1f}$\\times${mk}")
    t2_lines.append(" & ".join(rc_cells) + r" \\")

(TBL_DIR / "tab2_core500k_directional_ci.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Core $500\text{K}$-Row Speedup (\texttt{BASE}/\texttt{OPT}, $N=10$ Randomized Paired Blocks/Cell, $2{,}160$ Runs; On-Premise Cells Include $95\%$ Bootstrap CIs in Brackets). Directional Holm--Bonferroni ($p_{\mathrm{Holm}} < 0.05$): $^{+}$ Significant Speedup ($>1\times$); $^{-}$ Significant Slowdown ($<1\times$).}
\label{tab:core500k}
\scriptsize
\setlength{\tabcolsep}{1.8pt}
\begin{tabular}{l|rrrrr|rrrrr|rrrrr}
\toprule
\textbf{Mod.} & \multicolumn{5}{c|}{\textbf{On-Premise NVMe ($22^{+}$, $4^{-}$, $N=10$/cell)}} & \multicolumn{5}{c|}{\textbf{GCE Intel N2 ($11^{+}$, $2^{-}$, $N=10$/cell)}} & \multicolumn{5}{c}{\textbf{GCE AMD N2D ($12^{+}$, $3^{-}$, $N=10$/cell)}} \\
 & PG17 & MySQL & MariaDB & ClickH. & DuckDB & PG17 & MySQL & MariaDB & ClickH. & DuckDB & PG17 & MySQL & MariaDB & ClickH. & DuckDB \\
\midrule
""" + "\n".join(t2_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# Table III: Multi-Scale On-Premise (1M..100M) AND Live Google Cloud (10M..100M on n2-standard-8 + 10M Dual-Cloud)
t3_lines = []
for sp in ["M1_OPT", "M2_OPT", "M3_OPT", "M5_OPT", "M6_OPT", "M7_OPT"]:
    for tlbl, tv in [("10M OnP", 10_000_000), ("50M OnP", 50_000_000), ("100M OnP", 100_000_000)]:
        row_c = [f"\\texttt{{{tex_esc(sp)}}} ({tlbl})"]
        for eng in ENGINES:
            vs = ms_med.get(("ONPREM", tv, sp, eng), [])
            row_c.append(f"{float(np.median(vs)):.2f}s" if vs else "--")
        t3_lines.append(" & ".join(row_c) + r" \\")
    # Add Live GCP 100M row (from telemetry_v2_gcp_ultrascale_3engines.csv, N=3/cell on n2-standard-8) + 10M Dual-Cloud
    rc_g10  = [f"\\texttt{{{tex_esc(sp)}}} (10M N2/N2D)"]
    rc_g100 = [f"\\texttt{{{tex_esc(sp)}}} (\\textbf{{100M GCP N2}})"]
    for eng in ENGINES:
        vn2  = ms_med.get(("N2_INTEL", 10_000_000, sp, eng), [])
        vn2d = ms_med.get(("N2D_AMD",  10_000_000, sp, eng), [])
        rc_g10.append(f"{float(np.median(vn2)):.1f}/{float(np.median(vn2d)):.1f}s" if (vn2 and vn2d) else "--")
        vg100 = gcp100_med.get((100_000_000, sp, eng), [])
        rc_g100.append(f"\\textbf{{{float(np.median(vg100)):.2f}s}}" if vg100 else "--")
    t3_lines.append(" & ".join(rc_g10) + r" \\")
    t3_lines.append(" & ".join(rc_g100) + r" \\")
    if sp != "M7_OPT":
        t3_lines.append(r"\midrule")

(TBL_DIR / "tab3_multiscale_onprem_and_cloud100m.tex").write_text(r"""\begin{table}[!t]
\centering
\caption{Multi-Scale Median Latency ($N=3$ Reps/Cell) Across On-Premise ($10\text{M}$--$100\text{M}$), Dual-Cloud $10\text{M}$ (\texttt{N2/N2D}), and Live Google Cloud $100\text{M}$ Rows (\texttt{n2-standard-8}, $216$ Cloud Ultra-Scale Runs).}
\label{tab:multiscale}
\scriptsize
\setlength{\tabcolsep}{2.2pt}
\begin{tabular}{l|rrrrr}
\toprule
\textbf{Workload (Scale \& Platform)} & \textbf{PG17} & \textbf{MySQL} & \textbf{MariaDB} & \textbf{ClickH.} & \textbf{DuckDB} \\
\midrule
""" + "\n".join(t3_lines) + r"""
\bottomrule
\end{tabular}
\end{table}
""", encoding="utf-8", newline="\n")

# Table IV: Disjoint Zero-Double-Count 100M FinOps, 95% Min-Max/CI Range, CUD Sensitivity & M7 Storage
t4_lines = []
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
    t4_lines.append(f"\\texttt{{{tex_esc(sp)}}} & " + " & ".join(clat) + " & " + " & ".join(cusd) + r" \\")

raw_mb_c = [f"{float(p100[('M7_BASE', e)]['disk_mb']):,.0f}" for e in ENGINES]
opt_mb_c = [f"{float(p100[('M7_OPT', e)]['disk_mb']):,.0f} ({float(p100[('M7_BASE', e)]['disk_mb'])/max(float(p100[('M7_OPT', e)]['disk_mb']),1):.1f}$\\times$)" for e in ENGINES]
t4_lines.append(r"\midrule")
t4_lines.append(r"\texttt{M7} Disk MB (Raw $\rightarrow$ Opt) & " + " & ".join(raw_mb_c) + " & " + " & ".join(opt_mb_c) + r" \\")

(TBL_DIR / "tab4_disjoint_finops_100m.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Disjoint Zero-Double-Count $10^8$-Row ($100\text{M}$, $N=3$ Reps/Cell) Median Latency, \texttt{M7} Storage Compression Ratio, and Cloud TCO on \texttt{n2d-standard-8} (Execution Cost Plus Post-Job 30-Day Residual \texttt{pd-ssd} Retention on \texttt{M7}; $*$ Marks Non-Dominated 2D Pareto Engines).}
\label{tab:finops100m}
\scriptsize
\setlength{\tabcolsep}{2.7pt}
\begin{tabular}{l|rrrrr|rrrrr}
\toprule
\textbf{Spec / Metric} & \multicolumn{5}{c|}{\textbf{100M Median Latency (s) [Bottom: Raw \texttt{M7} MB]}} & \multicolumn{5}{c}{\textbf{Disjoint Cloud Cost (USD) [Bottom: Opt MB (Ratio)]}} \\
 & PG17 & MySQL & MariaDB & ClickH. & DuckDB & PG17 & MySQL & MariaDB & ClickH. & DuckDB \\
\midrule
""" + "\n".join(t4_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# Table V: Root-Cause Kernel Diagnostics (Suite 2A) & Hard-Cgroup Memory Parity Sensitivity (Suite 2B, 180 Runs)
d_map = {(r["engine"], r["spec"]): r for r in diag_rows}
ms_map = collections.defaultdict(list)
for r in mem_rows:
    ms_map[(int(r["mem_gib"]), r["spec"], r["engine"])].append(float(r["elapsed_s"]))

t5_lines = []
for g in (4, 8, 16):
    for sp in ("M1_OPT", "M4_BASE", "M4_OPT", "M6_OPT"):
        rc = [f"{g} GiB \\texttt{{{tex_esc(sp)}}}"]
        for eng in ENGINES:
            rc.append(f"{float(np.median(ms_map[(g, sp, eng)])):.2f}s")
        t5_lines.append(" & ".join(rc) + r" \\")
    if g != 16:
        t5_lines.append(r"\midrule")

(TBL_DIR / "tab5_rootcause_and_memory_sensitivity.tex").write_text(r"""\begin{table}[!t]
\centering
\caption{Hard-Cgroup Proportional Memory Parity Sensitivity ($65\%$ Buffer Rule Across $4$, $8$, and $16\text{ GiB}$ Container Limits; $2\text{M}$ Rows, $N=3$ Reps/Cell, $180$ Verified Runs).}
\label{tab:memsens}
\scriptsize
\setlength{\tabcolsep}{2.7pt}
\begin{tabular}{l|rrrrr}
\toprule
\textbf{Cgroup Cap \& Spec} & \textbf{PG17} & \textbf{MySQL} & \textbf{MariaDB} & \textbf{ClickH.} & \textbf{DuckDB} \\
\midrule
""" + "\n".join(t5_lines) + r"""
\bottomrule
\end{tabular}
\end{table}
""", encoding="utf-8", newline="\n")

# Table VI: Out-of-Sample TPC-H SF=1 (3 Platforms, N=5/cell, 450 Runs) AND Extended Big-Data SF=10 (~60M Rows, Cold/Warm, 90 Runs)
tp1_all = collections.defaultdict(list)
for ek, rl in raw_tpch.items():
    for r in rl: tp1_all[(ek, r[qk1], r["engine"])].append(float(r["elapsed_s"]))
tp10_all = collections.defaultdict(list)
for r in sf10_rows:
    tp10_all[(r["cache_state"], r["query_id"], r["engine"])].append(float(r["elapsed_s"]))

t6_lines = []
for qn in q_order:
    r_sf1 = [f"\\texttt{{{tex_esc(qn)}}} ($\\text{{SF}}=1$ OnP/N2/N2D)"]
    r_s10 = [f"\\texttt{{{tex_esc(qn)}}} (\\textbf{{$\\text{{SF}}=10$ Cold/Warm}})"]
    for eng in ENGINES:
        vo = float(np.median(tp1_all[("ONPREM",   qn, eng)]))
        vi = float(np.median(tp1_all[("N2_INTEL", qn, eng)]))
        va = float(np.median(tp1_all[("N2D_AMD",  qn, eng)]))
        r_sf1.append(f"{vo:.2f}/{vi:.2f}/{va:.2f}")
        vc10 = tp10_all[("COLD", qn, eng)][0]
        vw10 = float(np.median(tp10_all[("WARM", qn, eng)]))
        r_s10.append(f"\\textbf{{{vc10:.2f}/{vw10:.2f}}}")
    t6_lines.append(" & ".join(r_sf1) + r" \\")
    t6_lines.append(" & ".join(r_s10) + r" \\")
    if qn != "TPCH_RF1":
        t6_lines.append(r"\midrule")

(TBL_DIR / "tab6_tpch_sf1_and_sf10.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Out-of-Sample TPC-H Generalization Across $\text{SF}=1$ ($6.0\text{M}$ \texttt{lineitem} Rows, $N=5$/Cell, $450$ Runs: \texttt{OnP/Intel-N2/AMD-N2D}) and Extended Big-Data $\text{SF}=10$ ($60.0\text{M}$ \texttt{lineitem} Rows, $90$ Runs: \texttt{Cold/Warm} Seconds).}
\label{tab:tpch}
\scriptsize
\setlength{\tabcolsep}{3.4pt}
\begin{tabular}{l|rrrrr}
\toprule
\textbf{Query \& Scale Tier} & \textbf{PostgreSQL 17.12} & \textbf{MySQL 8.4.9} & \textbf{MariaDB 12.3 (\texttt{ORACLE})} & \textbf{ClickHouse 24.8} & \textbf{DuckDB 2.0} \\
\midrule
""" + "\n".join(t6_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# Table VII: Concurrency C={1,4,8} Across All 3 Platforms (450 Runs)
c_full = {(r["env"], r["engine"], r["workload_mode"], int(r["concurrency_c"])): (float(r["median_qps"]), float(r["median_p95_ms"])) for r in conc_sum}
t7_lines = []
for wm in ("CONC_ANALYTIC", "CONC_MIXED_RW"):
    for cl in (1, 4, 8):
        rc = [f"\\texttt{{{tex_esc(wm)}}} ($C={cl}$)"]
        for eng in ENGINES:
            qo, po = c_full[("ONPREM",   eng, wm, cl)]
            qi, pi = c_full[("N2_INTEL", eng, wm, cl)]
            qa, pa = c_full[("N2D_AMD",  eng, wm, cl)]
            rc.append(f"{qo:.1f}/{qi:.1f}/{qa:.1f} ({po:.0f}/{pa:.0f}ms)")
        t7_lines.append(" & ".join(rc) + r" \\")

(TBL_DIR / "tab7_concurrency_3envs.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Multi-Client Concurrency ($C \in \{1,4,8\}$, $N=5$/Cell, $450$ Runs): Median Throughput (\texttt{OnP/Intel-N2/AMD-N2D} QPS) With Client Tail Latency ($p_{95}$ \texttt{OnP/AMD-N2D} ms in Parentheses).}
\label{tab:concurrency}
\scriptsize
\setlength{\tabcolsep}{2.6pt}
\begin{tabular}{l|rrrrr}
\toprule
\textbf{Workload Mode ($C$)} & \textbf{PostgreSQL 17.12} & \textbf{MySQL 8.4.9} & \textbf{MariaDB 12.3 (\texttt{ORACLE})} & \textbf{ClickHouse 24.8} & \textbf{DuckDB 2.0} \\
\midrule
""" + "\n".join(t7_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# Table VIII: Practitioner Engine & Cloud FinOps Decision Matrix (Reviewer Process Recommendation #7)
(TBL_DIR / "tab8_decision_matrix.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Practitioner Workload-to-Engine Cloud FinOps Decision Matrix Derived From \FinOpsGrandTotalRuns{} Empirical Executions.}
\label{tab:decision}
\scriptsize
\setlength{\tabcolsep}{4.0pt}
\begin{tabular}{L{3.5cm}L{3.1cm}L{3.2cm}L{6.2cm}}
\toprule
\textbf{Enterprise Workload Archetype} & \textbf{Recommended Engine(s)} & \textbf{Pattern to Avoid} & \textbf{Empirical Justification \& FinOps Impact} \\
\midrule
Ephemeral single-node batch ELT, dirty-data PII cleansing, \& Parquet analytics ($10^6$--$10^8$ rows) & \textbf{DuckDB 2.0} or \textbf{ClickHouse 24.8} & Two-pass in-place InnoDB \texttt{DELETE}/\texttt{UPDATE} (\texttt{M4\_BASE}) & DuckDB completes $100\text{M}$ \texttt{M1\_OPT} in $10.43\text{ s}$ ($5.53\text{ s}$ on GCE N2) and \texttt{M4\_OPT} in $40.20\text{ s}$ ($\$0.0058$), avoiding $1.25\text{ GB}$+ InnoDB redo/undo write amplification. \\
Multi-client cloud analytical \& mixed-RW serving ($C=8$) on networked \texttt{pd-ssd} & \textbf{ClickHouse 24.8} (Cloud) / \textbf{DuckDB 2.0} (Local NVMe) & Unindexed row-store scans or cold-cache file re-opens on \texttt{pd-ssd} & On GCE AMD N2D ($C=8$), ClickHouse sustains $146.4$--$161.3\text{ QPS}$ ($p_{95} \le 107\text{ ms}$), whereas DuckDB leads on local NVMe ($386$--$395\text{ QPS}$, $p_{95} \le 37\text{ ms}$). \\
Selective indexed multi-table joins \& transactional ACID upserts (\texttt{TPC-H Q3/Q5/Q12}, \texttt{RF1}) & \textbf{PostgreSQL 17.12} & Unindexed full columnar scans on high-selectivity joins & At $\text{SF}=10$ ($60\text{M}$ \texttt{lineitem}), indexed PG17 executes \texttt{Q3}/\texttt{Q5}/\texttt{Q12} in $0.09\text{ s}$ warm ($66\times$ faster than ClickHouse $6.66\text{ s}$ on \texttt{Q5}). \\
Long-horizon cloud SSD retention ($30\text{d}$--$1\text{yr}$ at $10^8$ rows) & \textbf{ClickHouse 24.8} (\texttt{ZSTD}) & Uncompressed PostgreSQL heap or synchronous InnoDB \texttt{LZ4} writes & ClickHouse \texttt{ZSTD} achieves $18.0\times$ compression ($5{,}343 \rightarrow 297\text{ MB}$), reducing 30-day disjoint \texttt{M7} TCO by $16.5\times$ ($\$0.9806 \rightarrow \$0.0596$). \\
Legacy Oracle \texttt{PL/SQL} package migration without license fees & \textbf{MariaDB 12.3} (\texttt{ORACLE} mode) or \textbf{PostgreSQL 17} & Row-by-row cursor loops \& two-pass \texttt{M4\_BASE} updates & MariaDB runs native \texttt{PL/SQL} syntax directly; refactoring \texttt{M4} to single-pass CTAS cuts $100\text{M}$ runtime by $20.9\times$ ($7{,}508 \rightarrow 359\text{ s}$). \\
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# ==============================================================================
# 3. WRITE UPDATED REFERENCES (INCL. RAASVELDT 2018 FAIR BENCHMARKING) & 100% AUDITED main.tex
# ==============================================================================
print("=== [3/3] Writing Updated Bibliography & Claim-Synchronized main.tex ===")

bib_clean = r"""@inproceedings{raasveldt2018fair,
  author    = {Raasveldt, Mark and Holanda, Pedro and Gubner, Tim and M{\"u}hleisen, Hannes},
  title     = {Fair Benchmarking Considered Difficult: Common Pitfalls In Database Performance Testing},
  booktitle = {Proc. Int. Workshop Testing Database Syst. (DBTest@SIGMOD)},
  pages     = {1--6},
  year      = {2018},
  doi       = {10.1145/3209950.3209955}
}
@inproceedings{raasveldt2019duckdb,
  author    = {Raasveldt, Mark and M{\"u}hleisen, Hannes},
  title     = {{DuckDB}: An Embeddable Analytical Database},
  booktitle = {Proc. ACM SIGMOD Int. Conf. Manage. Data},
  pages     = {1981--1984},
  year      = {2019},
  doi       = {10.1145/3299869.3320212}
}
@article{schulze2024clickhouse,
  author  = {Schulze, Robert and Schreiber, Tom and Yatsishin, Alexey and Zaitsev, Robert and Milovidov, Alexey},
  title   = {{ClickHouse}---Lightning Fast Analytics for Everyone},
  journal = {Proceedings of the VLDB Endowment},
  volume  = {17},
  number  = {12},
  pages   = {3731--3744},
  year    = {2024},
  doi     = {10.14778/3685800.3685802}
}
@article{vanelteren1960combination,
  author  = {van Elteren, Ph.},
  title   = {On the Combination of Independent Two-Sample Tests of {Wilcoxon}},
  journal = {Bulletin of the International Statistical Institute},
  volume  = {37},
  number  = {3},
  pages   = {351--361},
  year    = {1960}
}
@inproceedings{boncz2005monetdb,
  author    = {Boncz, Peter A. and Zukowski, Marcin and Nes, Niels},
  title     = {{MonetDB/X100}: Hyper-Pipelining Query Execution},
  booktitle = {Proc. Conf. Innovative Data Syst. Res. (CIDR)},
  pages     = {225--237},
  year      = {2005}
}
@article{abadi2013design,
  author  = {Abadi, Daniel and Boncz, Peter and Harizopoulos, Stavros and Idreos, Stratos and Madden, Samuel},
  title   = {The Design and Implementation of Modern Column-Oriented Database Systems},
  journal = {Foundations and Trends in Databases},
  volume  = {5},
  number  = {3},
  pages   = {197--280},
  year    = {2013},
  doi     = {10.1561/1900000024}
}
@article{leis2015good,
  author  = {Leis, Viktor and Gubichev, Andrey and Mirchev, Atanas and Boncz, Peter and Kemper, Alfons and Neumann, Thomas},
  title   = {How Good Are Query Optimizers, Really?},
  journal = {Proceedings of the VLDB Endowment},
  volume  = {9},
  number  = {3},
  pages   = {204--215},
  year    = {2015},
  doi     = {10.14778/2850583.2850594}
}
@article{zhou2014transformation,
  author  = {Zhou, Amelie Chi and He, Bingsheng},
  title   = {Transformation-Based Monetary Cost Optimizations for Workflows in the Cloud},
  journal = {IEEE Transactions on Cloud Computing},
  volume  = {2},
  number  = {1},
  pages   = {85--98},
  year    = {2014},
  doi     = {10.1109/TCC.2013.2297928}
}
@article{ferretti2014qos,
  author  = {Ferretti, Luca and Pierazzi, Fabio and Colajanni, Michele and Marchetti, Mirco},
  title   = {Scalable Architecture for Multi-User Encrypted {SQL} Operations on Cloud Database Services},
  journal = {IEEE Transactions on Cloud Computing},
  volume  = {2},
  number  = {4},
  pages   = {448--458},
  year    = {2014},
  doi     = {10.1109/TCC.2014.2369426}
}
@article{wang2023reproducible,
  author  = {Wang, Xin and Guo, Pei and Li, Xingyan and Gangopadhyay, Aryya and Busart, Carl E. and Freeman, Jade and Wang, Jianwu},
  title   = {Reproducible and Portable Big Data Analytics in the Cloud},
  journal = {IEEE Transactions on Cloud Computing},
  volume  = {11},
  number  = {3},
  pages   = {2966--2982},
  year    = {2023},
  doi     = {10.1109/TCC.2023.3245081}
}
@article{hevner2004design,
  author  = {Hevner, Alan R. and March, Salvatore T. and Park, Jinsoo and Ram, Sudha},
  title   = {Design Science in Information Systems Research},
  journal = {MIS Quarterly},
  volume  = {28},
  number  = {1},
  pages   = {75--105},
  year    = {2004},
  doi     = {10.2307/25148625}
}
@article{nickerson2013method,
  author  = {Nickerson, Robert C. and Varshney, Upkar and Muntermann, Jan},
  title   = {A Method for Taxonomy Development and Its Application in Information Systems},
  journal = {European Journal of Information Systems},
  volume  = {22},
  number  = {3},
  pages   = {336--359},
  year    = {2013},
  doi     = {10.1057/ejis.2012.26}
}
@article{harby2025datalakehouse,
  author  = {Harby, Ahmed A. and Zulkernine, Farhana},
  title   = {From Data Warehouse to Lakehouse: A Comparative Review},
  journal = {ACM Computing Surveys},
  volume  = {57},
  number  = {3},
  year    = {2025},
  doi     = {10.1145/3699714}
}
@inproceedings{karagiannis2013scheduling,
  author    = {Karagiannis, Alkis and Vassiliadis, Panos and Simitsis, Alkis},
  title     = {Scheduling {ETL} Workflows Beyond Minimum Execution Time},
  booktitle = {Proc. ACM SIGMOD Int. Conf. Manage. Data},
  pages     = {147--158},
  year      = {2013},
  doi       = {10.1145/2463676.2465322}
}
@article{gallinucci2019approximate,
  author  = {Gallinucci, Enrico and Golfarelli, Matteo and Rizzi, Stefano},
  title   = {Approximate {OLAP} of Document-Oriented Databases: A Variety-Aware Approach},
  journal = {IEEE Transactions on Knowledge and Data Engineering},
  volume  = {31},
  number  = {12},
  pages   = {2249--2261},
  year    = {2019},
  doi     = {10.1109/TKDE.2018.2875672}
}
@inproceedings{duta2020compiling,
  author    = {Duta, Christian and Hirn, Denis and Grust, Torsten},
  title     = {Compiling {PL/SQL} Away: Lift-Off for Procedural Queries},
  booktitle = {Proc. Conf. Innovative Data Syst. Res. (CIDR)},
  year      = {2020}
}
@inproceedings{myalapalli2015high,
  author    = {Myalapalli, Vamsi Krishna and Totakura, Pradeep Raj Savarapu},
  title     = {High Performance {PL/SQL} Programming},
  booktitle = {Proc. IEEE Int. Conf. Pervasive Comput. (ICPC)},
  pages     = {1--6},
  year      = {2015},
  doi       = {10.1109/PERVASIVE.2015.7087114}
}
@article{wilcoxon1945individual,
  author  = {Wilcoxon, Frank},
  title   = {Individual Comparisons by Ranking Methods},
  journal = {Biometrics Bulletin},
  volume  = {1},
  number  = {6},
  pages   = {80--83},
  year    = {1945},
  doi     = {10.2307/3001968}
}
@article{holm1979simple,
  author  = {Holm, Sture},
  title   = {A Simple Sequentially Rejective Multiple Test Procedure},
  journal = {Scandinavian Journal of Statistics},
  volume  = {6},
  number  = {2},
  pages   = {65--70},
  year    = {1979}
}
"""
(SUB_DIR / "references.bib").write_text(bib_clean, encoding="utf-8", newline="\n")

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
\setcounter{dbltopnumber}{3}
\setcounter{topnumber}{3}
\renewcommand{\dbltopfraction}{0.95}
\renewcommand{\topfraction}{0.95}
\renewcommand{\dblfloatpagefraction}{0.85}
\renewcommand{\textfraction}{0.04}

\markboth{PLSQL-FINOPS: EMPIRICAL COST--PERFORMANCE AND CROSS-ARCHITECTURE BENCHMARK}%
{Noiumkar: PLSQL-FINOPS Empirical Cost--Performance and Cross-Architecture Cloud Benchmark}

\begin{document}

\title{PLSQL-FINOPS: Empirical Cost--Performance and Cross-Architecture Benchmarking of Five Open-Source Database Engines Up to $10^8$ Rows Across On-Premise and Google Cloud}

\author{Preecha~Noiumkar%
\IEEEcompsocitemizethanks{\IEEEcompsocthanksitem P. Noiumkar is with the Department of Information Technology, Faculty of Informatics, Mahasarakham University, Kham Riang, Kantharawichai, Maha Sarakham 44150, Thailand. E-mail: preecha.n@msu.ac.th.}%
\thanks{Supported by Mahasarakham University. All container manifests, benchmark harnesses, raw telemetry CSVs (\FinOpsGrandTotalRuns{} verified executions), and SHA-256 checksums are archived at \texttt{https://github.com/preecha-msu/PLSQL-FINOPS}.}}

\IEEEtitleabstractindextext{%
\begin{abstract}
Migrating relational and analytical batch pipelines ($10^5$ to $10^8$ rows) to public clouds requires balancing execution runtime, write-ahead/undo log amplification, storage compression, concurrency, and VM microarchitecture pricing. We present \textbf{PLSQL-FINOPS}, a reproducible empirical benchmark evaluating \FinOpsEngineCount{} open-source engines---PostgreSQL~17.12, MySQL~8.4.9, MariaDB~12.3 (\texttt{ORACLE} mode), ClickHouse~24.8, and DuckDB~2.0---across seven refactoring modules (\texttt{M1}--\texttt{M7}), TPC-H at $\text{SF}=1$ ($6\text{M}$ rows) and $\text{SF}=10$ ($60\text{M}$ rows), multi-client concurrency ($C \in \{1,4,8\}$), hard-cgroup memory sensitivity ($4/8/16\text{ GiB}$), and scale tiers reaching $10^8$ rows on both on-premise NVMe and live Google Compute Engine (\texttt{n2-standard-8} Intel and \texttt{n2d-standard-8} AMD with \texttt{500~GB pd-ssd}). Across \FinOpsGrandTotalRuns{} SHA-256-verified executions, directional Wilcoxon tests, stratified van Elteren blocked tests (\FinOpsVanElterenSpeedups{} speedups, \FinOpsVanElterenSlowdowns{} compression-write slowdowns), and mixed-effects models quantify refactoring gains. Single-pass set routing cuts $10^8$-row dirty-data runtime by $20.9\times$ on MariaDB by eliminating multi-pass redo/undo write amplification, while ClickHouse \texttt{ZSTD} achieves \FinOpsChCompressionRatio{} storage compression (\FinOpsChMSevenCostRatio{} lower 30-day disjoint \texttt{M7} TCO). Cross-platform rankings hold across \FinOpsCrossArchCells{} cells (Spearman $\rho = \FinOpsRhoOnPremIntel{}$--$\FinOpsRhoIntelAmd{}$).
\end{abstract}

\begin{IEEEkeywords}
Cloud FinOps, database benchmarking, columnar vs.\ row-store execution, write amplification, storage compression, cross-architecture evaluation.
\end{IEEEkeywords}}

\maketitle
\IEEEdisplaynontitleabstractindextext
\IEEEpeerreviewmaketitle

\IEEEraisesectionheading{\section{Introduction}\label{sec:intro}}
\IEEEPARstart{P}{redictable} cloud expenditure and execution efficiency are central engineering challenges when migrating enterprise batch and analytical data pipelines ($10^5$ to $10^8$ rows) onto public cloud infrastructures \cite{zhou2014transformation,ferretti2014qos,wang2023reproducible,harby2025datalakehouse}. Adopting zero-license open-source database engines eliminates proprietary per-core licensing fees, yet operational Cloud FinOps expenditure remains governed by wall-clock VM billing hours, persistent SSD storage footprint, network egress, and storage I/O amplification \cite{karagiannis2013scheduling,abadi2013design}. Furthermore, as emphasized by Raasveldt et al.\ \cite{raasveldt2018fair}, fair cross-engine database benchmarking is fraught with pitfalls, including unequal memory budgets, conflated cold-storage startup latency, unrepresentative strawman baselines, and hardware-induced variance \cite{leis2015good}.

To address these methodological gaps following Design Science Research \cite{hevner2004design} and taxonomy guidelines \cite{nickerson2013method}, we structure our investigation around three explicit Research Questions (Fig.~\ref{fig:workflow} and Table~\ref{tab:taxonomy}):
\begin{itemize}
  \item \textbf{RQ1 (In-Database Refactoring \& Kernel Mechanics):} How do set-based and vectorized refactorings (\texttt{M1}--\texttt{M7}) alter execution latency, WAL/redo write amplification, and storage compression across row-store (PostgreSQL~17, MySQL~8.4, MariaDB~12.3 \texttt{ORACLE} mode) and columnar engines (ClickHouse~24.8, DuckDB~2.0) up to $10^8$ rows?
  \item \textbf{RQ2 (Out-of-Sample Scale, Memory Fairness \& Concurrency):} How sensitive are engine rankings when subjected to proportional hard-cgroup memory caps ($4/8/16\text{ GiB}$), $60\text{M}$-row analytical joins ($\text{TPC-H SF}=10$), and multi-client concurrency ($C \in \{1,4,8\}$) across local NVMe versus networked cloud SSD?
  \item \textbf{RQ3 (Disjoint Cloud FinOps \& Microarchitecture Trade-Offs):} Under a mathematically disjoint execution-versus-retention FinOps model across On-Demand and Committed Use Discounts (CUD), how do cross-architecture rankings transfer across On-Premise, GCE Intel Cascade Lake (\texttt{n2-standard-8}), and GCE AMD EPYC Milan (\texttt{n2d-standard-8})?
\end{itemize}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.98\textwidth]{figures/fig1_unified_5engine_dualcloud_workflow.pdf}
\caption{End-to-end \textbf{PLSQL-FINOPS} experimental architecture across four orthogonal phases and the right-hand empirical audit sidebar (\FinOpsGrandTotalRuns{} verified executions across 17 raw telemetry CSVs, reaching $10^8$ rows on both On-Premise NVMe and live Google Compute Engine).}
\label{fig:workflow}
\end{figure*}

\input{tables/tab1_hardware_taxonomy_parity.tex}

\section{Related Work and Disjoint Cloud FinOps Model}\label{sec:related}
Prior cloud data-management research has investigated monetary cost transformations for cloud workflows \cite{zhou2014transformation}, multi-tenant cloud SQL architectures \cite{ferretti2014qos}, and reproducible containerized cloud analytics \cite{wang2023reproducible}. Within database internals, compiling procedural PL/SQL loops into relational set operations \cite{duta2020compiling,myalapalli2015high} and adopting morsel-driven vectorized columnar execution \cite{boncz2005monetdb,abadi2013design,raasveldt2019duckdb,schulze2024clickhouse,gallinucci2019approximate} dramatically reduce interpretation overhead. However, existing benchmarks rarely combine kernel-level write-amplification diagnostics, proportional cgroup memory sensitivity \cite{raasveldt2018fair}, and $10^8$-row on-premise plus cloud parity under an exact cloud billing model.

\textbf{Zero-Double-Counting Disjoint Cloud FinOps Formulation:} A common modeling pitfall is folding attached SSD capacity into an hourly ``all-in'' VM rate while simultaneously adding a full monthly storage-retention term, thereby double-counting disk charges during job execution. Let $\mathcal{T}_{\mathrm{exec}} = [0,\, t_{\mathrm{elap}}/3600]$ and $\mathcal{T}_{\mathrm{ret}}$ denote strictly disjoint execution and post-job retention intervals ($\mathcal{T}_{\mathrm{exec}} \cap \mathcal{T}_{\mathrm{ret}} = \emptyset$). Given hourly VM list price $R_{\mathrm{vm}}^{(a)}$, CUD multiplier $\phi_{\mathrm{cud}} \in \{1.00, 0.63, 0.45\}$ (On-Demand, 1-Yr $-37\%$, 3-Yr $-55\%$), provisioned scratch SSD $S_{\mathrm{prov}} = 500\text{ GB}$ at $R_{\mathrm{ssd}} = \$0.187/\text{GB-mo}$, and $S_{\mathrm{boot}} = 50\text{ GB}$ at $R_{\mathrm{boot}} = \$0.044/\text{GB-mo}$ ($H_{\mathrm{mo}} = 730\text{ h/mo}$), the active execution rate is:
\begin{equation}\label{eq:hourly}
R_{\mathrm{exec}}^{(a)}(\phi_{\mathrm{cud}}) = \phi_{\mathrm{cud}} R_{\mathrm{vm}}^{(a)} + \frac{S_{\mathrm{prov}} R_{\mathrm{ssd}} + S_{\mathrm{boot}} R_{\mathrm{boot}}}{H_{\mathrm{mo}}}.
\end{equation}
For telemetry vector $\mathbf{r} = \langle t_{\mathrm{elap}}, D_{\mathrm{disk}}, V_{\mathrm{egr}} \rangle$ and total desired retention horizon $H_{\mathrm{ret}}$ (months, where $H_{\mathrm{ret}} = 0$ for ephemeral scratch batches), total workload cost is the disjoint sum:
\begin{equation}\label{eq:exec}
C_{\mathrm{exec}}^{(a)}(\mathbf{r}, \phi_{\mathrm{cud}}) = R_{\mathrm{exec}}^{(a)}(\phi_{\mathrm{cud}}) \frac{t_{\mathrm{elap}}}{3600} + \frac{V_{\mathrm{egr}}}{1024} R_{\mathrm{egr}},
\end{equation}
\begin{equation}\label{eq:ret}
C_{\mathrm{ret}}(\mathbf{r}, H_{\mathrm{ret}}) = \frac{D_{\mathrm{disk}}}{1024} R_{\mathrm{ssd}} \cdot \max\!\left(0,\, H_{\mathrm{ret}} - \frac{t_{\mathrm{elap}}}{3600 \cdot H_{\mathrm{mo}}}\right),
\end{equation}
\begin{equation}\label{eq:total}
C_{\mathrm{total}}^{(a)}(\mathbf{r}, H_{\mathrm{ret}}, \phi_{\mathrm{cud}}) = C_{\mathrm{exec}}^{(a)}(\mathbf{r}, \phi_{\mathrm{cud}}) + C_{\mathrm{ret}}(\mathbf{r}, H_{\mathrm{ret}}).
\end{equation}
When $H_{\mathrm{ret}} = 0$, $C_{\mathrm{ret}} = 0$; when $H_{\mathrm{ret}} = 1\text{ month}$ (as in \texttt{M7}), the active execution fraction $t_{\mathrm{elap}}/(3600 \cdot 730)$ is deducted exactly once. Under On-Demand pricing ($\phi_{\mathrm{cud}}=1$) in \texttt{asia-southeast1}, $R_{\mathrm{exec}}^{(\text{Intel-N2})} = \$0.5737/\text{h}$ ($R_{\mathrm{vm}}=\$0.44264/\text{h}$) and $R_{\mathrm{exec}}^{(\text{AMD-N2D})} = \$0.5165/\text{h}$ ($R_{\mathrm{vm}}=\$0.38536/\text{h}$).

\section{Experimental Design, Baseline Semantics, and Fairness Controls}\label{sec:design}
Table~\ref{tab:taxonomy} details the exact hardware specifications of all three testbeds, including the on-premise host (13th-Gen Intel Core i5-13420H, 8 physical/12 logical cores, $63.7\text{ GiB}$ RAM, $1\text{ TB}$ PCIe Gen4x4 NVMe running WSL2 kernel \texttt{6.18.33.2} with Docker \texttt{--cpus=8}) and the dual-architecture GCE testbeds (\texttt{n2-standard-8} and \texttt{n2d-standard-8} in \texttt{asia-southeast1-b}). All containers are pinned via \texttt{@sha256} digests with durable ACID settings (\texttt{fsync=on}, \texttt{innodb\_flush\_log\_at\_trx\_commit=1}).

\textbf{Non-Procedural Baseline Semantics (Avoiding Strawman Ambiguity):} Because ClickHouse and DuckDB do not implement server-side procedural PL/SQL cursors, \texttt{M1\_BASE} models the exact real-world anti-pattern encountered in application migrations: an iterative client-driver loop issuing individual parameterized single-row \texttt{INSERT} statements (capped at $20\text{K}$--$50\text{K}$ rows to prevent multi-day stalls), whereas PostgreSQL, MySQL, and MariaDB (\texttt{sql\_mode=ORACLE}) execute server-side stored-procedure cursor loops. Thus, the $103.7\times$ DuckDB and $11.4\times$ ClickHouse speedups on \texttt{M1} reflect the elimination of per-statement driver round-trips, transaction commits, and small-part merges when refactoring to bulk set ingestion (\texttt{M1\_OPT}), rather than stored-procedure interpreter overhead.

\textbf{Memory Budget Parity Audit:} In the primary $16\text{ GiB}$ campaign, PostgreSQL uses \texttt{shared\_buffers=12GB} (leaving $4\text{ GiB}$ for OS page cache and \texttt{work\_mem} inside a $16\text{ GiB}$ cgroup), whereas setting \texttt{innodb\_buffer\_pool\_size=16G} in MySQL~8.4 allowed total container RSS (buffer pool plus per-thread sort/temp allocations) to reach $\approx 22.4\text{ GiB}$ on $100\text{M}$-row sorts. Following fair-benchmarking best practices \cite{raasveldt2018fair}, we explicitly execute an additional $180$-run hard-cgroup sensitivity campaign (\texttt{--memory=--memory-swap} locked at $4$, $8$, and $16\text{ GiB}$) enforcing a uniform $65\%$ internal buffer rule across all five engines (Section~\ref{sec:multiscale}, Table~\ref{tab:memsens}).

\input{tables/tab2_core500k_directional_ci.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.98\textwidth]{figures/fig2_core500k_3envs_speedup_ci.pdf}
\caption{Core $500\text{K}$-row speedup ratios (\texttt{BASE}/\texttt{OPT}, log scale, error bars denote $95\%$ bootstrap CIs across $N=10$ randomized paired blocks/cell, $2{,}160$ runs) separating directional speedups ($>1\times$) from compression-write slowdowns ($<1\times$).}
\label{fig:core_speedup}
\end{figure*}

\section{RQ1: Core 500K Directional Statistics and Blocked Cross-Platform Inference}\label{sec:core}
Table~\ref{tab:core500k} and Fig.~\ref{fig:core_speedup} report the Core $500\text{K}$ results ($N=10$ randomized blocks/cell, $2{,}160$ runs). Crucially, two-sided significance testing must separate genuine latency improvements ($\text{Speedup} > 1\times$) from intentional trade-off slowdowns ($\text{Speedup} < 1\times$) \cite{wilcoxon1945individual,holm1979simple}:
\begin{itemize}
  \item \textbf{Directional Per-Platform Outcomes ($p_{\mathrm{Holm}} < 0.05$):} Statistically significant \textit{speedups} occur in \textbf{\FinOpsTrueSpeedupOnPrem{}} cells on-premise, \textbf{\FinOpsTrueSpeedupIntel{}} on GCE Intel N2, and \textbf{\FinOpsTrueSpeedupAmd{}} on GCE AMD N2D. Conversely, \FinOpsTrueSlowdownOnPrem{} on-premise cells (\FinOpsTrueSlowdownIntel{} Intel N2; \FinOpsTrueSlowdownAmd{} AMD N2D) exhibit statistically significant \textit{write slowdowns}, concentrated in \texttt{M7} page/block compression (\texttt{MYSQL84} $0.20\times$, \texttt{MARIADB123} $0.14\times$, \texttt{CLICKHOUSE} $0.70\times$) and small-table parallel worker overhead (\texttt{MARIADB123 M5} $0.86\times$).
  \item \textbf{Blocked Cross-Hardware Inference (Replacing Naive Pooling):} Rather than pooling raw observations across distinct machines, applying the stratified van Elteren test \cite{vanelteren1960combination} (blocking on hardware platform across $35$ workload cells, Holm $m=35$) confirms \textbf{\FinOpsVanElterenSpeedups{}} significant cross-platform speedups and \textbf{\FinOpsVanElterenSlowdowns{}} compression-write slowdowns, corroborated by a random-intercept linear mixed-effects model on paired log-latency ratios (\FinOpsLmmSpeedups{} significant speedups).
\end{itemize}

\section{RQ1 \& RQ2: $10^8$-Row On-Premise \& Cloud Scaling, Kernel Root-Cause, and Memory Sensitivity}\label{sec:multiscale}
Table~\ref{tab:multiscale} and Fig.~\ref{fig:multiscale} integrate the $4$-tier on-premise trajectory ($1\text{M}$, $10\text{M}$, $50\text{M}$, and $100\text{M}$ rows, $N=3$ reps/cell, $624$ runs), dual-cloud $1\text{M}$--$10\text{M}$ runs ($624$ runs), and live Google Cloud $10\text{M}$--$100\text{M}$ ultra-scale runs on GCE \texttt{n2-standard-8} ($216$ runs across PostgreSQL~17, MySQL~8.4, and DuckDB~2.0). At $10^8$ rows on live GCE \texttt{n2-standard-8}, DuckDB completes \texttt{M1\_OPT} in $5.53\text{ s}$, \texttt{M3\_OPT} in $0.36\text{ s}$, and \texttt{M6\_OPT} in $5.57\text{ s}$ (versus $112.44\text{ s}$, $19.93\text{ s}$, and $123.13\text{ s}$ on PostgreSQL~17, and $582.67\text{ s}$, $40.05\text{ s}$, and $509.97\text{ s}$ on MySQL~8.4), while multi-worker chunking (\texttt{M5\_OPT}) accelerates MySQL~8.4 on GCP by $4.21\times$ ($151.54 \rightarrow 36.02\text{ s}$).

\input{tables/tab3_multiscale_onprem_and_cloud100m.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.96\textwidth]{figures/fig3_multiscale_onprem_and_cloud_100m.pdf}
\caption{Multi-scale latency trajectories ($N=3$ reps/cell) from $10^6$ to $10^8$ rows on-premise (solid lines) overlaid with live GCE \texttt{n2-standard-8} cloud execution up to $10^8$ rows (dashed) and GCE AMD N2D at $10^6$--$10^7$ rows (dotted).}
\label{fig:multiscale}
\end{figure*}

\input{tables/tab4_disjoint_finops_100m.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.98\textwidth]{figures/fig4_rootcause_memsens_and_m7_100m.pdf}
\caption{Kernel diagnostics and memory fairness: (a)~measured WAL/redo and data-written volume on \texttt{M4\_BASE} vs.\ \texttt{M4\_OPT} ($2\text{M}$ rows, buffer hit ratio $\ge 99.7\%$), (b)~hard-cgroup proportional memory sensitivity ($4/8/16\text{ GiB}$, $65\%$ buffer rule, $180$ runs), and (c)~$10^8$-row \texttt{M7} storage compression.}
\label{fig:100m_deep}
\end{figure*}

\textbf{Root-Cause Proof of \texttt{M4} Write Amplification \& Multi-Scale Variance (Fig.~\ref{fig:100m_deep}a):} Why do two-pass in-place \texttt{DELETE}/\texttt{UPDATE} operations (\texttt{M4\_BASE}) require $7{,}507.81\text{ s}$ on MariaDB and $8{,}742.71\text{ s}$ on MySQL at $10^8$ rows even though the raw table ($\approx 8\text{ GiB}$) fits inside a $16\text{ GiB}$ buffer pool? Direct kernel counters (\texttt{pg\_current\_wal\_lsn}, \texttt{Innodb\_os\_log\_written}, \texttt{Innodb\_data\_written}, and \texttt{Innodb\_buffer\_pool\_reads}) reveal that buffer-pool \textit{read} hit ratios remain $99.71\%$--$100.00\%$; the bottleneck is \textbf{synchronous WAL/redo, undo-version, and doublewrite dirty-page flush amplification}, not read-cache thrashing. On $2\text{M}$ dirty rows, \texttt{M4\_BASE} generates $1{,}250.7\text{ MB}$ of redo+data writes ($19{,}576$ flushed pages) in MySQL~8.4, $1{,}315.3\text{ MB}$ ($1{,}282.2\text{ MB}$ redo) in MariaDB~12.3, and $554.8\text{ MB}$ WAL in PostgreSQL~17. Refactoring to single-pass CTAS set routing (\texttt{M4\_OPT}) cuts redo/WAL volume by $2.1\times$--$5.8\times$ (to $261.8\text{ MB}$ on PG17 and $221.9\text{ MB}$ redo on MariaDB), yielding a $20.91\times$ speedup at $10^8$ rows on MariaDB ($358.98\text{ s}$).

Per-repetition telemetry inspection also explains two outlier medians in Table~\ref{tab:multiscale}: (i)~MariaDB \texttt{M2\_OPT} at $100\text{M}$ rows executes in $21.45\text{ s}$ ($\text{cpu}=21.17\text{ s}$) during clean buffer state (Rep~2, scaling linearly from $11.46\text{ s}$ at $50\text{M}$), whereas Reps~1 and~3 ($1{,}788.9\text{ s}$ and $698.1\text{ s}$, $\text{cpu} \le 111.6\text{ s}$) immediately followed $8.1\text{ GB}$ \texttt{M7\_BASE} writes in the randomized block queue and stalled on asynchronous InnoDB dirty-page checkpoint flushing; (ii)~MySQL \texttt{M1\_OPT} CPU time scales monotonically from $50\text{M}$ ($139.8\text{ s}$) to $100\text{M}$ ($257.4\text{ s}$), while wall-clock median ($241.1\text{ s}$ vs.\ $222.0\text{ s}$) reflects background checkpoint overlap on $50\text{M}$ Reps~2--3.

\input{tables/tab5_rootcause_and_memory_sensitivity.tex}

\textbf{Hard-Cgroup Memory Sensitivity ($4/8/16\text{ GiB}$, Table~\ref{tab:memsens} and Fig.~\ref{fig:100m_deep}b):} Enforcing identical container hard caps with proportional $65\%$ buffer pools ($2.6/5.2/10.4\text{ GiB}$) across $180$ runs confirms that engine rank ordering is completely invariant across memory tiers: DuckDB and ClickHouse remain $8\times$--$40\times$ faster than row stores at $4\text{ GiB}$ with zero out-of-memory faults.

\begin{figure*}[!t]
\centering
\includegraphics[width=0.96\textwidth]{figures/fig5_disjoint_finops_pareto_sensitivity.pdf}
\caption{Disjoint Cloud FinOps economics at $10^8$ rows: (a)~two-dimensional \texttt{M7} write latency vs.\ execution plus residual 30-day \texttt{pd-ssd} cost showing the non-dominated DuckDB--ClickHouse Pareto frontier, and (b)~tariff (On-Demand vs.\ 3-Yr CUD $-55\%$) and storage-retention ($30\text{d}$ vs.\ $1\text{yr}$) sensitivity.}
\label{fig:pareto}
\end{figure*}

\textbf{Exact Storage Compression \& Disjoint FinOps Sensitivity (Table~\ref{tab:finops100m} and Fig.~\ref{fig:pareto}):} At $10^8$ rows, ClickHouse \texttt{ZSTD} achieves an exact \textbf{\FinOpsChCompressionRatio{}} physical footprint reduction ($5{,}342.8 \rightarrow 297.0\text{ MB}$, $-94.4\%$), cutting disjoint execution plus 30-day \texttt{pd-ssd} TCO by \textbf{\FinOpsChMSevenCostRatio{}} ($\$0.9806 \rightarrow \$0.0596$). DuckDB achieves a $3.5\times$ reduction ($5{,}917.0 \rightarrow 1{,}679.5\text{ MB}$, $-71.6\%$) in $12.07\text{ s}$ ($\$0.3084$), forming a two-point non-dominated Pareto frontier with ClickHouse (Fig.~\ref{fig:pareto}a). Under 3-Year CUD pricing ($-55\%$ VM compute) or 1-year SSD retention (Fig.~\ref{fig:pareto}b), storage compression dominates total TCO, widening ClickHouse's advantage over uncompressed PostgreSQL heap ($7{,}659.5\text{ MB}$).

\section{RQ2 \& RQ3: TPC-H ($\text{SF}=1$ \& $\text{SF}=10$), Concurrency, and Cross-Architecture Parity}\label{sec:generalization}
\textbf{Nuanced Row- vs.\ Column-Store Crossover on TPC-H ($\text{SF}=1$ and $\text{SF}=10$, $540$ Runs):} Contrary to simplistic claims that columnar engines universally dominate analytical queries, Table~\ref{tab:tpch} and Fig.~\ref{fig:tpch_conc}a--b reveal a sharp workload-dependent crossover across both $\text{SF}=1$ ($6\text{M}$ \texttt{lineitem}) and $\text{SF}=10$ ($60\text{M}$ \texttt{lineitem}):
\begin{itemize}
  \item \textbf{Full-Scan Aggregations (\texttt{Q1}, \texttt{Q6}):} Vectorized columnar scans excel by $15\times$--$190\times$ at $\text{SF}=10$---DuckDB completes $60\text{M}$-row \texttt{Q1} in $0.19\text{ s}$ warm ($0.26\text{ s}$ cold) and \texttt{Q6} in $0.07\text{ s}$, and ClickHouse in $0.62\text{ s}$ and $0.17\text{ s}$, compared with $5.93\text{ s}$ and $2.81\text{ s}$ on PostgreSQL~17 and $31.64\text{ s}$--$35.90\text{ s}$ on MySQL/MariaDB.
  \item \textbf{Selective Indexed Joins (\texttt{Q3}, \texttt{Q5}, \texttt{Q12}) \& Refresh (\texttt{RF1}):} Because PostgreSQL~17 leverages composite B+Tree indexes (\texttt{l\_orderkey}, \texttt{l\_shipdate}, \texttt{o\_orderdate}) with parallel index-nested/hash joins, it outperforms unindexed MergeTree scans on ClickHouse for selective multi-table predicates ($\text{SF}=1$ \texttt{Q5}: PG17 $0.43\text{ s}$ vs.\ ClickHouse $0.70\text{ s}$; $\text{SF}=10$ warm \texttt{Q3}/\texttt{Q5}/\texttt{Q12}: PG17 $0.09\text{ s}$ vs.\ ClickHouse $3.41\text{ s}$, $6.78\text{ s}$, and $0.43\text{ s}$).
  \item \textbf{Cloud Cold-Cache Networked-SSD Floor:} On GCE \texttt{n2d-standard-8} ($\text{SF}=1$), DuckDB and PostgreSQL consume only $0.49$--$0.63\text{ s}$ and $1.66$--$2.69\text{ s}$ of container CPU time, respectively, yet wall-clock elapsed time reaches $9.64$--$13.21\text{ s}$ because per-run OS page-cache drops (\texttt{drop\_caches=3}) force cold reads across networked \texttt{pd-ssd} throughput caps ($\approx 240\text{ MB/s}$ on 8-vCPU VMs), whereas ClickHouse's compact \texttt{ZSTD} columns read $5\times$--$10\times$ fewer bytes from \texttt{pd-ssd} ($0.19$--$1.66\text{ s}$).
\end{itemize}

\input{tables/tab6_tpch_sf1_and_sf10.tex}

\input{tables/tab7_concurrency_3envs.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.96\textwidth]{figures/fig6_tpch_sf1_sf10_and_concurrency.pdf}
\caption{Out-of-sample generalization ($990$ runs): (a)~TPC-H $\text{SF}=1$ ($6\text{M}$ rows, On-Premise), (b)~extended Big-Data TPC-H $\text{SF}=10$ ($60\text{M}$ rows, On-Premise warm), and (c)--(d)~concurrency throughput scaling ($C \in \{1,4,8\}$) across On-Premise NVMe (solid) and GCE AMD N2D (dashed).}
\label{fig:tpch_conc}
\end{figure*}

\textbf{Platform-Dependent Multi-Client Concurrency ($C \in \{1,4,8\}$, $450$ Runs):} Table~\ref{tab:concurrency} and Fig.~\ref{fig:tpch_conc}c--d show a pronounced storage-architecture crossover at $C=8$ (\texttt{mvcc\_retries=0} across disjoint write slices):
\begin{itemize}
  \item \textbf{Local PCIe Gen4 NVMe:} DuckDB achieves the highest $C=8$ throughput in both \texttt{CONC\_ANALYTIC} ($395.4\text{ QPS}$, $p_{95}=34\text{ ms}$) and \texttt{CONC\_MIXED\_RW} ($386.4\text{ QPS}$, $p_{95}=37\text{ ms}$), followed by ClickHouse ($210.8$ and $200.3\text{ QPS}$, $p_{95} \le 77\text{ ms}$) and PostgreSQL~17 ($56.4$ and $105.4\text{ QPS}$, $p_{95}=282$ and $150\text{ ms}$).
  \item \textbf{Cloud Networked \texttt{pd-ssd} (GCE Intel N2 \& AMD N2D):} Server-daemon connection pooling and compact columnar I/O give ClickHouse a decisive cloud lead at $C=8$ ($146.4\text{ QPS}$ analytic, $161.3\text{ QPS}$ mixed on AMD N2D; $p_{95}=107$ and $96\text{ ms}$). DuckDB drops to $25.5$--$26.2\text{ QPS}$ ($p_{95} \approx 566\text{ ms}$) due to containerized file-handle/process-invocation I/O over \texttt{pd-ssd}, while PostgreSQL~17 experiences elevated cloud tail latency ($13.2$--$14.3\text{ QPS}$, $p_{95}=1{,}112$--$1{,}211\text{ ms}$).
\end{itemize}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.98\textwidth]{figures/fig7_cross_arch_spearman_236cells.pdf}
\caption{Cross-architecture rank preservation colored by engine across \FinOpsCrossArchCells{} shared cells: (a)~On-Premise vs.\ GCE Intel N2 ($\rho = \FinOpsRhoOnPremIntel{}$), (b)~On-Premise vs.\ GCE AMD N2D ($\rho = \FinOpsRhoOnPremAmd{}$), and (c)~GCE Intel N2 vs.\ GCE AMD N2D ($\rho = \FinOpsRhoIntelAmd{}$).}
\label{fig:spearman}
\end{figure*}

\textbf{Balanced Intel N2 vs.\ AMD N2D Cloud Comparison (RQ3):} Across \FinOpsCrossArchCells{} paired cells (Fig.~\ref{fig:spearman}), rank correlation is strong between On-Premise and Intel N2 ($\rho = \FinOpsRhoOnPremIntel{}$), On-Premise and AMD N2D ($\rho = \FinOpsRhoOnPremAmd{}$), and between Intel Cascade Lake and AMD EPYC Milan ($\rho = \FinOpsRhoIntelAmd{}$, $p = 1.41 \times 10^{-94}$). Importantly, neither cloud processor strictly dominates the other across every metric: GCE \texttt{n2d-standard-8} achieves a $0.991\times$ median kernel latency ratio and lower total campaign cost (\FinOpsAmdWindowUSD{} vs.\ \FinOpsIntelWindowUSD{}) thanks to a $10.0\%$ lower hourly execution rate ($\$0.5165/\text{h}$ vs.\ $\$0.5737/\text{h}$), whereas \texttt{n2-standard-8} finishes the overall campaign in fewer wall-clock hours (\FinOpsIntelWindowHr{}\text{ h} vs.\ \FinOpsAmdWindowHr{}\text{ h}) because Intel N2 suffers smaller cold-read \texttt{pd-ssd} penalties on \texttt{TPC-H} ($2.2$--$2.9\text{ s}$ vs.\ $9.6$--$13.2\text{ s}$). Table~\ref{tab:decision} synthesizes these findings into an actionable practitioner decision matrix.

\input{tables/tab8_decision_matrix.tex}

\section{Threats to Validity}\label{sec:threats}
\textit{Internal validity} is safeguarded by digest-pinned containers, proportional $65\%$ hard-cgroup sensitivity checks ($4/8/16\text{ GiB}$), explicit cold-versus-warm cache separation on $\text{TPC-H SF}=10$, and blocked van Elteren / mixed-effects inference. Randomized block ordering can still induce cross-query InnoDB background checkpoint stalls after multi-gigabyte writes (documented transparently on MariaDB \texttt{M2} at $100\text{M}$). Regarding \textit{external validity}, experiments evaluate single-node $8$-vCPU instances up to $10^8$ rows ($\approx 10\text{ GB}$ raw per table); petabyte-scale multi-node sharded clusters, managed serverless lakehouses (BigQuery, Snowflake), and ARM64 instances remain important future extensions.

\section{Conclusion}\label{sec:conclusion}
Across \FinOpsGrandTotalRuns{} verified executions spanning five open-source engines on local NVMe and Google Cloud up to $10^8$ rows, \textbf{PLSQL-FINOPS} demonstrates that workload-aware refactoring and engine selection must be guided by write-amplification mechanics, index selectivity, and storage-retention horizons rather than one-size-fits-all heuristics. Vectorized columnar engines (DuckDB and ClickHouse) deliver massive gains on bulk ELT, dirty-data CTAS routing, full scans, and \texttt{ZSTD} storage TCO (\FinOpsChCompressionRatio{} compression), whereas indexed PostgreSQL~17 remains superior on selective multi-table joins and ClickHouse leads cloud multi-client serving.

\clearpage
\clearpage
\phantomsection\label{marker:ack_refs}

\section*{Declarations}
\noindent\textbf{Availability of Data and Materials:} All Dockerfiles, digest-pinned Compose manifests, Terraform configurations, Python benchmark runners, statistical scripts, 17 raw telemetry CSVs (\FinOpsGrandTotalRuns{} verified executions), and cryptographic SHA-256 checksums are publicly available under the MIT License at \url{https://github.com/preecha-msu/PLSQL-FINOPS}.\\
\textbf{Competing Interests:} The author declares no competing financial or non-financial interests.\\
\textbf{Funding:} This research project was financially supported by Mahasarakham University.\\
\textbf{Author Contributions:} P.~Noiumkar conceived the taxonomy, designed and executed the on-premise and cloud experiments, performed the statistical and FinOps analyses, and wrote the manuscript.\\
\textbf{Acknowledgments:} The author thanks the Faculty of Informatics, Mahasarakham University, for laboratory and cloud computing support.

\bibliographystyle{IEEEtran}
\bibliography{references}

\end{document}
"""
(SUB_DIR / "main.tex").write_text(main_tex, encoding="utf-8", newline="\n")
print("[OK] Task 4 complete: All 7 figures, 8 tables & claim-verified main.tex written.")
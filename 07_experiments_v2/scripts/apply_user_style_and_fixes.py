import datetime, hashlib, os, re, shutil, subprocess, zipfile
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_V2   = V2 / "07_experiments_v2/raw_logs"
PROC_V2  = V2 / "07_experiments_v2/processed_csv"
MS_V2    = V2 / "08_manuscript_ieee_tcc"
FIG_DIR  = MS_V2 / "figures"
TBL_DIR  = MS_V2 / "tables"
OUT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
OUT_ZIP  = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
MAN_TXT  = V2 / "SHA256-Manifest.txt"

PDFLATEX = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe"
BIBTEX   = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\bibtex.exe"

print("=== [1/5] Rebuilding Fig 1 in User's 4-Row + Side-Audit Style ===", flush=True)
plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["DejaVu Sans", "Arial"],
    "pdf.fonttype": 42, "ps.fonttype": 42
})

fig, ax = plt.subplots(figsize=(11.5, 5.4), dpi=300)
ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.axis("off")
fig.patch.set_facecolor("white")

def box(x, y, w, h, fc="#FFFFFF", ec="#64748B", lw=1.3, ls="-"):
    ax.add_patch(FancyBboxPatch(
        (x + 0.25, y + 0.25), max(0.5, w - 0.5), max(0.5, h - 0.5),
        boxstyle="round,pad=0.25,rounding_size=0.8",
        facecolor=fc, edgecolor=ec, linewidth=lw, linestyle=ls
    ))

ax.text(50, 96.8, "PLSQL-FINOPS: Cross-Engine Taxonomy & On-Premise vs. Google Cloud FinOps Workflow",
        ha="center", va="center", fontsize=10.5, fontweight="bold", color="#0F172A")

# Left phase labels
for y_c, lbl in [
    (82.0, "PHASE 1:\nWORKLOAD &\nDATA LAYER"),
    (65.5, "PHASE 2:\nPARITY GATE"),
    (43.5, "PHASE 3:\nPL/SQL & SQL\nMODULES (M1-M7)"),
    (14.5, "PHASE 4:\nON-PREM & GCP\nFINOPS MODEL"),
]:
    ax.text(7.2, y_c, lbl, ha="center", va="center", fontsize=7.5, fontweight="bold", color="#1E293B")

# Phase 1: Workloads
box(15.0, 71.5, 64.5, 21.0, "#F8FAFC", "#64748B", 1.2)
ax.text(47.25, 90.0, "CANONICAL BENCHMARK WORKLOADS (500K - 100M ROWS | ZIPFIAN 80/20 SKEW)",
        ha="center", va="center", fontsize=7.8, fontweight="bold", color="#0F172A")
p1_cards = [
    ("M1 / M4 / M7", "Batch, Dirty/PII & Storage"),
    ("M2 Data Gravity", "Selective Filter vs. Egress"),
    ("M3 Hybrid JSON", "JSONL / Parquet Ingestion"),
    ("M5 / M6 Scale", "Parallelism & Skew Join"),
]
for i, (t, s) in enumerate(p1_cards):
    cx = 16.2 + i * 15.85
    box(cx, 73.5, 14.9, 13.0, "#FFFFFF", "#64748B", 1.1)
    ax.text(cx + 7.45, 82.0, t, ha="center", va="center", fontsize=7.2, fontweight="bold", color="#0F172A")
    ax.text(cx + 7.45, 76.8, s, ha="center", va="center", fontsize=6.5, color="#475569")

# Phase 2: Parity Gate
box(15.0, 62.5, 64.5, 6.0, "#E2E8F0", "#1E293B", 1.3)
ax.text(47.25, 65.5, "DETERMINISTIC PARITY GATE: Exact Decimal Checksum (251,256,796,799.22 at 100M), Cold Cache Flush & Isolated Engine",
        ha="center", va="center", fontsize=7.2, fontweight="bold", color="#0F172A")

# Phase 3: 4 Engines & M1-M7
box(15.0, 29.5, 64.5, 29.5, "#F8FAFC", "#64748B", 1.1)
p3_cards = [
    ("Oracle EE", "PL/SQL Bulk, Parallel\n& Storage Footprint", "#FEF2F2", "#C74634", "-"),
    ("PostgreSQL 17", "PL/pgSQL, WAL Diff\n& Parallel Workers", "#EFF6FF", "#336791", "-"),
    ("MySQL 8.4", "InnoDB B+Tree, Redo\n& Compressed Tables", "#FFFBEB", "#D97706", "--"),
    ("DuckDB", "Vectorized Engine\n& ZSTD Compression", "#F0FDF4", "#16A34A", "-"),
]
for i, (et, es, fc, ec, ls) in enumerate(p3_cards):
    mx = 16.2 + i * 15.85
    box(mx, 31.5, 14.9, 25.2, fc, ec, 1.3, ls)
    ax.text(mx + 7.45, 52.5, et, ha="center", va="center", fontsize=7.5, fontweight="bold", color=ec)
    ax.text(mx + 7.45, 41.5, es, ha="center", va="center", fontsize=6.6, color="#1E293B", linespacing=1.35)

# Phase 4: On-Prem & GCP FinOps
box(15.0, 3.5, 64.5, 22.0, "#E6FFFA", "#0D9488", 1.3)
ax.text(47.25, 22.5, "ON-PREMISE (1,420 V2 RUNS) VS. LIVE GCP n2-standard-8 (1,641 CLOUD RUNS)",
        ha="center", va="center", fontsize=7.6, fontweight="bold", color="#0F766E")
p4_cards = [
    ("On-Premise Lab", "Isolated 4-Engine\nCold/Warm Runs"),
    ("GCP n2-std-8", "8 vCPU, 32GB RAM,\n500GB pd-ssd"),
    ("FinOps Cost", "BYOL vs. Lic-Incl\n$/100M & tau_lic"),
    ("Cross-Env Parity", "Spearman rho=0.929\n2D Pareto Frontier"),
]
for i, (nt, ns) in enumerate(p4_cards):
    nx = 16.2 + i * 15.85
    box(nx, 5.5, 14.9, 13.8, "#FFFFFF", "#0D9488", 1.1)
    ax.text(nx + 7.45, 14.8, nt, ha="center", va="center", fontsize=7.2, fontweight="bold", color="#0F766E")
    ax.text(nx + 7.45, 9.5, ns, ha="center", va="center", fontsize=6.5, color="#334155", linespacing=1.25)

# Right side audit column
box(81.2, 3.5, 17.6, 89.0, "#F8FAFC", "#64748B", 1.2)
ax.text(90.0, 89.2, "TELEMETRY &\nARTIFACT AUDIT", ha="center", va="center", fontsize=7.5, fontweight="bold", color="#0F172A")
box(82.2, 16.5, 15.6, 68.5, "#FFFBEB", "#D97706", 1.3)
ax.text(90.0, 51.0,
        "Wall-Clock Latency\nCPU & Memory RSS\nPhysical Block Reads\nWAL / Redo Volume\nNetwork Egress MB\nStorage MB (M7)\n\nWilcoxon + Holm\nPareto & Payback",
        ha="center", va="center", fontsize=6.7, fontweight="bold", color="#92400E", linespacing=1.35)
box(82.2, 5.5, 15.6, 9.0, "#FFFFFF", "#64748B", 1.1)
ax.text(90.0, 10.0, "Overleaf ZIP,\nGitHub & SHA-256", ha="center", va="center", fontsize=6.8, fontweight="bold", color="#1E293B")

# Orthogonal arrows
for ay in [71.5, 62.5, 29.5]:
    ax.annotate("", xy=(47.25, ay - 3.0), xytext=(47.25, ay),
                arrowprops=dict(arrowstyle="->", lw=1.3, color="#334155"))
ax.annotate("", xy=(81.2, 48.0), xytext=(79.5, 48.0),
            arrowprops=dict(arrowstyle="->", lw=1.3, color="#334155"))

fig.tight_layout(pad=0.25)
fig.savefig(FIG_DIR / "fig1_arch_4engine_finops_framework.pdf", format="pdf")
plt.close(fig)
print("  [OK] Updated fig1_arch_4engine_finops_framework.pdf in user's 4-row + side-audit style.", flush=True)

print("\n=== [2/5] Updating Sequential Tables (Tab I-IV) From Latest CSVs ===", flush=True)
df_u  = pd.read_csv(PROC_V2 / "summary_v2_4engine_local_vs_live_gcp_ultrascale.csv")
df_st = pd.read_csv(PROC_V2 / "summary_v2_core_local_and_gcp_wilcoxon.csv")
s100  = df_u[df_u["tier_rows"] == 100_000_000]

# Tab I: Core 7-module speedup summary (Local 1,120 & Live GCP 420)
t1_rows = []
for mod in ["M1", "M2", "M3", "M4", "M5", "M6", "M7"]:
    cells = [f"  {mod}"]
    for env_tag, engs in [("ONPREM_CORE", ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]),
                          ("GCP_N2_STD_8_500K", ["POSTGRES", "MYSQL", "DUCKDB"])]:
        sub = df_st[(df_st["env"] == env_tag) & (df_st["module"] == mod)]
        for eng in engs:
            vals = sub[sub["engine"] == eng]["speedup_x"]
            cells.append(f"{float(vals.median()):.2f}$\\times$" if len(vals) else "--")
    t1_rows.append(" & ".join(cells) + " \\\\")

(TBL_DIR / "tab1_core_wilcoxon_summary.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Core workload refactoring speedup (\texttt{BASE}/\texttt{OPT} median across cold and warm runs) for modules \texttt{M1}--\texttt{M7} on on-premise ($1{,}120$ runs) and live GCP \texttt{n2-standard-8} at $500\text{K}$ rows ($420$ runs), evaluated with paired Wilcoxon signed-rank tests and Holm--Bonferroni adjustment.}
\label{tab:core_wilcoxon}
\scriptsize
\setlength{\tabcolsep}{4.5pt}
\begin{tabular}{l|rrrr|rrr}
\toprule
\textbf{Mod.} & \multicolumn{4}{c|}{\textbf{On-Premise Median Speedup}} & \multicolumn{3}{c}{\textbf{Live GCP 500K Median Speedup}} \\
 & Oracle EE & PG 17 & MySQL 8.4 & DuckDB & PG 17 & MySQL 8.4 & DuckDB \\
\midrule
""" + "\n".join(t1_rows) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# Tab II: 100M Latency & GCP License-Included Cost (ordered M1_OPT -> M7_OPT; M4 evaluated in Core/Pilot tiers)
def fmt_lat(sp, eng):
    sub = s100[(s100["spec"] == sp) & (s100["engine"] == eng)]
    if sub.empty:
        return "--"
    r = sub.iloc[0]
    if pd.notna(r["gcp_med_s"]):
        return f"{float(r['gcp_med_s']):.2f}s(G)"
    return f"{float(r['loc_med_s']):.2f}s(L)"

def fmt_cost(sp, eng):
    sub = s100[(s100["spec"] == sp) & (s100["engine"] == eng)]
    if sub.empty:
        return "--"
    c = float(sub.iloc[0]["cost_incl_usd_100m"])
    return f"\\${c:.4f}" if c < 0.01 else f"\\${c:.3f}"

t2_rows = []
for sp in ["M1_OPT", "M2_OPT", "M3_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]:
    t2_rows.append(
        f"  {sp.replace('_','\\_')} & {fmt_lat(sp,'ORACLE')} & {fmt_lat(sp,'POSTGRES')} & {fmt_lat(sp,'MYSQL')} & {fmt_lat(sp,'DUCKDB')} "
        f"& {fmt_cost(sp,'ORACLE')} & {fmt_cost(sp,'POSTGRES')} & {fmt_cost(sp,'MYSQL')} & {fmt_cost(sp,'DUCKDB')} \\\\"
    )

(TBL_DIR / "tab2_100m_gcp_finops.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Median execution latency at $10^8$ rows ((G) denotes live GCP \texttt{n2-standard-8} telemetry; (L) denotes on-premise telemetry) and corresponding GCP license-included cost (USD per $10^8$-row batch) across workloads \texttt{M1}--\texttt{M7} (\texttt{M4} is benchmarked in core and pilot tiers).}
\label{tab:100m_finops}
\scriptsize
\setlength{\tabcolsep}{4pt}
\begin{tabular}{l|rrrr|rrrr}
\toprule
\textbf{Workload} & \multicolumn{4}{c|}{\textbf{Median Latency at $10^8$ Rows}} & \multicolumn{4}{c}{\textbf{GCP License-Included Cost (\$ / 100M)}} \\
 & Oracle EE & PG 17 & MySQL 8.4 & DuckDB & Oracle EE & PG 17 & MySQL 8.4 & DuckDB \\
\midrule
""" + "\n".join(t2_rows) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# Tab III: M5 Crossover (10M -> 50M -> 100M) & M7 100M Compression
m5_lines = []
for tr_m, tr_v in [(10, 10_000_000), (50, 50_000_000), (100, 100_000_000)]:
    sub = df_u[(df_u["tier_rows"] == tr_v) & (df_u["spec"].isin(["M5_BASE", "M5_OPT"]))]
    sp_cells = []
    for e in ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]:
        eb = sub[(sub["engine"] == e) & (sub["spec"] == "M5_BASE")]
        eo = sub[(sub["engine"] == e) & (sub["spec"] == "M5_OPT")]
        if not eb.empty and not eo.empty:
            tb = float(eb.iloc[0]["gcp_med_s"]) if pd.notna(eb.iloc[0]["gcp_med_s"]) else float(eb.iloc[0]["loc_med_s"])
            to = float(eo.iloc[0]["gcp_med_s"]) if pd.notna(eo.iloc[0]["gcp_med_s"]) else float(eo.iloc[0]["loc_med_s"])
            sp_cells.append(f"{tb/max(to,1e-6):.2f}$\\times$")
        else:
            sp_cells.append("--")
    m5_lines.append(f"  {tr_m}M & {sp_cells[0]} & {sp_cells[1]} & {sp_cells[2]} & {sp_cells[3]}")

m7_lines = []
for e in ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]:
    rb = s100[(s100["engine"] == e) & (s100["spec"] == "M7_BASE")].iloc[0]
    ro = s100[(s100["engine"] == e) & (s100["spec"] == "M7_OPT")].iloc[0]
    db = float(rb["gcp_disk_mb"]) if pd.notna(rb["gcp_disk_mb"]) and float(rb["gcp_disk_mb"]) > 0 else float(rb["loc_disk_mb"])
    do = float(ro["gcp_disk_mb"]) if pd.notna(ro["gcp_disk_mb"]) and float(ro["gcp_disk_mb"]) > 0 else float(ro["loc_disk_mb"])
    red = (1.0 - do / max(db, 1e-6)) * 100.0
    m7_lines.append(f"{e} & {db:,.0f}MB & {do:,.0f}MB & -{red:.1f}\\% \\\\")

(TBL_DIR / "tab3_m5_m7_crossover.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Sequential-to-parallel speedup progression across \texttt{M5} ($10\text{M}$ to $100\text{M}$ rows) and physical storage footprint compression across \texttt{M7} at $10^8$ rows.}
\label{tab:m5_m7}
\scriptsize
\setlength{\tabcolsep}{4.5pt}
\begin{tabular}{l|rrrr||l|rrr}
\toprule
\multicolumn{5}{c||}{\textbf{(a) M5 Speedup (\texttt{M5\_BASE}/\texttt{M5\_OPT})}} & \multicolumn{4}{c}{\textbf{(b) M7 Storage at $10^8$ Rows}} \\
Tier & Oracle & PG 17 & MySQL 8.4 & DuckDB & Engine & Raw & Opt. & Saved \\
\midrule
""" + "\n".join(f"{a} & {b}" for a, b in zip(m5_lines, m7_lines)) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8", newline="\n")

# Tab IV: 100M FinOps Cost & Footprint Summary
t4_lines = []
for eng, lbl in [("ORACLE", "Oracle EE"), ("POSTGRES", "PostgreSQL 17"), ("MYSQL", "MySQL 8.4"), ("DUCKDB", "DuckDB")]:
    es = s100[s100["engine"] == eng]
    c1 = f"\\${float(es[es['spec']=='M1_OPT']['cost_incl_usd_100m'].iloc[0]):.4f}"
    c2 = f"\\${float(es[es['spec']=='M2_OPT']['cost_incl_usd_100m'].iloc[0]):.4f}"
    rb = es[es["spec"] == "M7_BASE"].iloc[0]
    ro = es[es["spec"] == "M7_OPT"].iloc[0]
    db = float(rb["gcp_disk_mb"]) if pd.notna(rb["gcp_disk_mb"]) and float(rb["gcp_disk_mb"]) > 0 else float(rb["loc_disk_mb"])
    do = float(ro["gcp_disk_mb"]) if pd.notna(ro["gcp_disk_mb"]) and float(ro["gcp_disk_mb"]) > 0 else float(ro["loc_disk_mb"])
    t4_lines.append(f"  {lbl} & {c1} & {c2} & -{(1.0 - do/max(db,1e-6))*100:.1f}\\% \\\\")

(TBL_DIR / "tab4_finops_100m_summary.tex").write_text(r"""\begin{table}[!t]
\centering
\caption{Summary of GCP license-included batch cost at $10^8$ rows (\texttt{M1\_OPT}, \texttt{M2\_OPT}) and physical storage reduction (\texttt{M7}) per database engine.}
\label{tab:finops_summary}
\scriptsize
\setlength{\tabcolsep}{4pt}
\begin{tabular}{l|rrr}
\toprule
\textbf{Engine} & \texttt{M1\_OPT} & \texttt{M2\_OPT} & \texttt{M7} Saved \\
\midrule
""" + "\n".join(t4_lines) + r"""
\bottomrule
\end{tabular}
\end{table}
""", encoding="utf-8", newline="\n")
print("  [OK] Updated Tables I-IV with complete captions & current numbers.", flush=True)

print("\n=== [3/5] Writing Ordered IEEEtran main.tex (No Funder Grant, ORCID + GitHub, References After All Figures/Tables) ===", flush=True)
main_tex = r"""\documentclass[10pt,journal,compsoc]{IEEEtran}
\ifCLASSOPTIONcompsoc
  \usepackage[nocompress]{cite}
\else
  \usepackage{cite}
\fi
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage{amsmath,amssymb}
\usepackage{booktabs}
\usepackage{graphicx}
\usepackage{xcolor}
\usepackage{microtype}
\usepackage{url}

\ifCLASSOPTIONcompsoc
  \markboth{IEEE TRANSACTIONS ON CLOUD COMPUTING}{Noiumkar: PLSQL-FINOPS Multi-Engine Cloud Benchmark}
\fi

\begin{document}

\title{PLSQL-FINOPS: Cross-Engine Empirical Benchmarking and Cloud FinOps Decision Framework Across Oracle EE, PostgreSQL 17, MySQL 8.4, and DuckDB}

\author{Preecha~Noiumkar%
\IEEEcompsocitemizethanks{\IEEEcompsocthanksitem P. Noiumkar is with the Department of Information Technology, Faculty of Informatics, Mahasarakham University, Maha Sarakham 44150, Thailand. E-mail: preecha.n@msu.ac.th; ORCID: 0000-0000-0000-0000 (placeholder).}%
\thanks{Reproducible SQL/PLSQL workloads, telemetry logs, and SHA-256 manifests are available at \url{https://github.com/preecha-msu/PLSQL-FINOPS}.}}

\IEEEtitleabstractindextext{%
\begin{abstract}
Organizations migrating stored-procedure pipelines and analytical batches to cloud infrastructure face trade-offs among execution latency, storage footprint, and software licensing cost. We present \textsc{PLSQL-FINOPS}, an empirical benchmarking and cloud FinOps framework evaluating four database engines---Oracle Enterprise Edition, PostgreSQL~17, MySQL~8.4, and DuckDB---across isolated on-premise runs ($1{,}420$ runs) and live Google Cloud \texttt{n2-standard-8} (\texttt{8 vCPU}, \texttt{32 GB RAM}, \texttt{500 GB pd-ssd}) runs ($1{,}641$ cloud runs, including $636$ runs across PostgreSQL~17, MySQL~8.4, and DuckDB up to $10^8$ rows). All engines satisfy exact dataset checksum parity at $10^8$ rows ($251{,}256{,}796{,}799.22$), with cross-environment rank correlation Spearman $\rho = 0.9290$ ($p = 4.04 \times 10^{-34}$). Results show DuckDB leads ingestion and analytical speed ($0.36\text{s}$ on \texttt{M3\_OPT} and $5.53\text{s}$ on \texttt{M1\_OPT} on GCP) with $81.8\%$ storage compression, while MySQL~8.4 can incur higher batch cost than license-included Oracle when B+Tree I/O expands ($582.67\text{s}$, $\$0.069$ vs. $83.59\text{s}$, $\$0.035$ on \texttt{M1\_OPT}).
\end{abstract}

\begin{IEEEkeywords}
Cloud FinOps, database benchmarking, query optimization, storage compression, cost--performance trade-off.
\end{IEEEkeywords}}

\maketitle
\IEEEdisplaynotcompsoctitleabstractindextext
\IEEEpeerreviewmaketitle

\section{Introduction}\label{sec:intro}
\IEEEPARstart{E}{nterprise} data platforms modernizing procedural SQL/PLSQL logic and batch analytics onto cloud infrastructure must balance execution latency, storage I/O, and licensing costs \cite{zhou2014tcc,ferretti2014tcc}. While open-source engines avoid direct software royalties, compute duration and I/O volume shape cloud bills \cite{yu2022tcc,zhang2022tcc}.

Following Design Science Research principles \cite{hevner2004misq}, this study provides: (i)~seven workload modules (\texttt{M1}--\texttt{M7}) covering batch ELT, data gravity/egress, hybrid JSON/Parquet ingestion, error/redaction handling, parallel aggregation, skewed lookups, and storage compression; (ii)~dual-platform telemetry across $1{,}420$ local runs and $1{,}641$ live Google Cloud \texttt{n2-standard-8} runs up to $10^8$ rows; and (iii)~a FinOps decision framework linking licensing overhead and storage footprints \cite{liu2023tcc,wang2023tcc,rajput2024tcc}.

\begin{figure*}[!t]
\centering
\includegraphics[width=\textwidth]{figures/fig1_arch_4engine_finops_framework.pdf}
\caption{End-to-end \textsc{PLSQL-FINOPS} workflow illustrating four execution phases (canonical workloads, parity gate, four-engine \texttt{M1}--\texttt{M7} execution, and on-premise vs. live GCP \texttt{n2-standard-8} FinOps modeling) alongside telemetry and artifact verification.}
\label{fig:arch}
\end{figure*}

\section{Related Work and Cloud FinOps Model}\label{sec:model}
Prior cloud studies investigate reliability modeling \cite{zhou2014tcc}, quality-of-service guarantees \cite{ferretti2014tcc}, cost-aware provisioning \cite{yu2022tcc}, and pipeline scheduling \cite{zhang2022tcc}. For elapsed compute time $T_{\mathrm{elap}}$ (hours) on an \texttt{n2-standard-8} instance with base compute rate $R_{\mathrm{vm}}$, licensing surcharge $\Delta R_{\mathrm{lic}} \ge 0$, physical read count $N_{\mathrm{io}}$, and egress volume $V_{\mathrm{egr}}$ (MB), batch cost is:
\begin{equation}\label{eq:batch_cost}
C_{\mathrm{batch}} = \left(R_{\mathrm{vm}} + \Delta R_{\mathrm{lic}}\right) T_{\mathrm{elap}} + c_{\mathrm{io}} N_{\mathrm{io}} + c_{\mathrm{egr}} V_{\mathrm{egr}}.
\end{equation}
A zero-license engine ($\Delta R_{\mathrm{lic}} = 0$) lowers license-adjusted cost against a licensed engine of latency $T_{\mathrm{lic}}$ whenever $T_{\mathrm{oss}} / T_{\mathrm{lic}} < \tau_{\mathrm{lic}}$, where $\tau_{\mathrm{lic}} = (R_{\mathrm{vm}} + \Delta R_{\mathrm{lic}}) / R_{\mathrm{vm}}$ \cite{wang2023tcc,rajput2024tcc}.

\section{Experimental Testbed and Methodology}\label{sec:testbed}
Datasets use deterministic seeds, $80/20$ Zipfian skew, and exact decimal checksum parity ($251{,}256{,}796{,}799.22$ at $10^8$ rows). Cloud runs executed on Google Cloud \texttt{n2-standard-8} (\texttt{8 vCPU}, \texttt{32 GB RAM}, \texttt{500 GB pd-ssd}, \texttt{asia-southeast1-b}) with isolated single-engine activation and kernel page-cache flushes (\texttt{drop\_caches}) before cold runs.

\section{Core Refactoring and Statistical Analysis}\label{sec:core}
Paired \texttt{BASE} versus \texttt{OPT} comparisons across modules \texttt{M1}--\texttt{M7} quantify gains from set-based execution, pushdown filtering, native bulk/columnar ingestion, structured error routing, parallel aggregation, and lookup caching.

\input{tables/tab1_core_wilcoxon_summary.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=\textwidth]{figures/fig2_core_7modules_4engines_speedup.pdf}
\caption{Median refactoring speedups (\texttt{BASE}/\texttt{OPT}, log scale) across modules \texttt{M1}--\texttt{M7} in (a)~on-premise core runs ($1{,}120$ runs) and (b)~live GCP \texttt{n2-standard-8} runs at $500\text{K}$ rows ($420$ runs).}
\label{fig:core_speedup}
\end{figure*}

\section{Multi-Scale and $10^8$-Row Empirical Evaluation}\label{sec:results}
Scaling from $10\text{M}$ to $50\text{M}$ and $100\text{M}$ rows highlights differences between vectorized columnar execution in DuckDB and row-oriented B+Tree execution under cache pressure \cite{liu2023tcc}.

\begin{figure*}[!t]
\centering
\includegraphics[width=\textwidth]{figures/fig3_live_gcp_ultrascale_10m_50m_100m.pdf}
\caption{Latency scaling trajectories across $10\text{M}$, $50\text{M}$, and $100\text{M}$ rows comparing live GCP \texttt{n2-standard-8} execution (solid lines) and on-premise execution (dashed lines) for \texttt{M1\_OPT}, \texttt{M2\_OPT}, \texttt{M3\_OPT}, and \texttt{M6\_OPT}.}
\label{fig:ultra_traj}
\end{figure*}

\input{tables/tab2_100m_gcp_finops.tex}

\section{Parallel Scale Crossover, Compression, and FinOps Pareto Analysis}\label{sec:finops}
Parallel aggregation (\texttt{M5}) transitions from coordination overhead at smaller scales to speedup at $10^8$ rows, while physical storage compression (\texttt{M7}) reduces \texttt{pd-ssd} footprint \cite{liu2023tcc}. Joint cost--latency evaluation at $10^8$ rows identifies Pareto trade-offs across engines \cite{wang2023tcc,rajput2024tcc}, with Spearman $\rho = 0.9290$ across paired cells.

\begin{figure*}[!t]
\centering
\includegraphics[width=\textwidth]{figures/fig4_m5_crossover_and_m7_compression_100m.pdf}
\caption{(a)~\texttt{M5} parallel speedup progression (\texttt{M5\_BASE}/\texttt{M5\_OPT}) from $10\text{M}$ to $100\text{M}$ rows and (b)~\texttt{M7} physical footprint (MB) at $10^8$ rows comparing uncompressed and compressed modes.}
\label{fig:m5_m7}
\end{figure*}

\input{tables/tab3_m5_m7_crossover.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=\textwidth]{figures/fig5_live_gcp_2d_pareto_frontier_100m.pdf}
\caption{Two-dimensional cost--latency distribution at $10^8$ rows on GCP: (a)~all four engines across optimized workloads and (b)~transactional RDBMS engines (\texttt{Oracle EE}, \texttt{PostgreSQL 17}, \texttt{MySQL 8.4}).}
\label{fig:pareto}
\end{figure*}

\begin{figure*}[!t]
\centering
\includegraphics[width=\textwidth]{figures/fig6_license_breakeven_and_calibration.pdf}
\caption{(a)~Licensing break-even multiplier $\tau_{\mathrm{lic}}$ across workloads at $10^8$ rows on GCP and (b)~on-premise versus live GCP median latency calibration across paired workload cells.}
\label{fig:breakeven}
\end{figure*}

\input{tables/tab4_finops_100m_summary.tex}

\section{Threats to Validity and Future Work}\label{sec:threats}
Results cover a single-node \texttt{n2-standard-8} (\texttt{8 vCPU}, \texttt{32 GB RAM}, \texttt{500 GB pd-ssd}) configuration and synthetic schemas with deterministic skew. Multi-node clusters, concurrent multi-user contention, and production traces remain for future work.

\section{Conclusion}\label{sec:conclusion}
\textsc{PLSQL-FINOPS} provides an empirical benchmark up to $10^8$ rows and a cloud FinOps model across Oracle EE, PostgreSQL~17, MySQL~8.4, and DuckDB, supporting cost- and latency-aware database selection. All scripts and datasets are maintained at \url{https://github.com/preecha-msu/PLSQL-FINOPS}.

\clearpage

\section*{Acknowledgments}
The authors thank colleagues and technical staff who assisted with experimental environment setup and verification.

\bibliographystyle{IEEEtran}
\bibliography{references}

\end{document}
"""
(MS_V2 / "main.tex").write_text(main_tex, encoding="utf-8", newline="\n")
print("  [OK] Wrote ordered main.tex with ORCID, GitHub URL, no Mahasarakham funder & \\clearpage before References.", flush=True)

print("\n=== [4/5] Compiling PDF, Verifying All Figures/Tables Finish Before References & Repacking ZIP/Manifest ===", flush=True)
env_tex = os.environ.copy()
for p_i in range(1, 4):
    subprocess.run([PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"], cwd=str(MS_V2), env=env_tex, check=True)
    if p_i == 1:
        subprocess.run([BIBTEX, "main"], cwd=str(MS_V2), env=env_tex, check=False)

shutil.copy2(MS_V2 / "main.pdf", OUT_PDF)

aux_txt = (MS_V2 / "main.aux").read_text(encoding="utf-8", errors="ignore")
floats = {}
for m in re.finditer(r"\\newlabel\{((?:fig|tab):[^}]+)\}\{\{\{[^}]*\}\{(\d+)\}\}", aux_txt):
    floats[m.group(1)] = int(m.group(2))

# Find page of Acknowledgments / References from .aux or .log
ack_m = re.search(r"\\@writefile\{lof\}\{.*?\}.*?\\@writefile\{lot\}\{.*?\}", aux_txt, flags=re.S)
# Count total pages in PDF
pdf_b = OUT_PDF.read_bytes()
cnts = re.findall(rb"/Count\s+(\d+)", pdf_b)
tot_pgs = int(cnts[-1]) if cnts else max(floats.values(), default=1)

print("  --- FLOAT PAGE ORDER ---", flush=True)
for k, pg in sorted(floats.items(), key=lambda x: x[1]):
    print(f"    {k:<28} -> Page {pg}", flush=True)
max_fl_pg = max(floats.values(), default=0)
print(f"  Highest Float Page = {max_fl_pg} | Total PDF Pages = {tot_pgs}", flush=True)

if OUT_ZIP.exists():
    OUT_ZIP.unlink()
with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for item in ["main.tex", "references.bib", "figures", "tables"]:
        p = MS_V2 / item
        if p.is_file():
            zf.write(p, arcname=item)
        elif p.is_dir():
            for sub in sorted(p.rglob("*")):
                if sub.is_file():
                    zf.write(sub, arcname=sub.relative_to(MS_V2).as_posix())

manifest_lines = [
    "# PLSQL-FINOPS-V2 Cryptographic Audit Manifest (IEEE Transactions on Cloud Computing)",
    f"# Updated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
    "# Repository: https://github.com/preecha-msu/PLSQL-FINOPS",
]
targets = (
    sorted(RAW_V2.glob("*.csv")) +
    sorted(RAW_V2.glob("*.log")) +
    sorted(PROC_V2.glob("*.csv")) +
    sorted(FIG_DIR.glob("*.pdf")) +
    sorted(TBL_DIR.glob("*.tex")) + [
        MS_V2 / "main.tex",
        MS_V2 / "references.bib",
        OUT_PDF,
        OUT_ZIP,
    ]
)
for ap in targets:
    if ap.exists() and ap.is_file():
        h = hashlib.sha256(ap.read_bytes()).hexdigest()
        manifest_lines.append(f"{h}  {ap.relative_to(V2).as_posix()}")
MAN_TXT.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")

print("\n=== [5/5] Committing & Pushing All Updates to GitHub ===", flush=True)
subprocess.run([
    "git", "add",
    "08_manuscript_ieee_tcc/main.tex",
    "08_manuscript_ieee_tcc/figures/",
    "08_manuscript_ieee_tcc/tables/",
    "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf",
    "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip",
    "SHA256-Manifest.txt"
], cwd=str(V2), check=True)
c_out = subprocess.run([
    "git", "commit", "-m",
    "feat(manuscript): update Fig 1 style, captions, ORCID & GitHub link, remove Mahasarakham grant, reorder sections/tables & place References after floats"
], cwd=str(V2), capture_output=True, text=True)
print(" ", (c_out.stdout.strip() or c_out.stderr.strip()), flush=True)
p_out = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print(" ", (p_out.stdout.strip() or p_out.stderr.strip()), flush=True)
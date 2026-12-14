import datetime, hashlib, os, re, shutil, subprocess, zipfile
from pathlib import Path
from PIL import Image

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
V1       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS")
RAW_V2   = V2 / "07_experiments_v2/raw_logs"
PROC_V2  = V2 / "07_experiments_v2/processed_csv"
MS_V2    = V2 / "08_manuscript_ieee_tcc"
FIG_DIR  = MS_V2 / "figures"
TBL_DIR  = MS_V2 / "tables"

OUT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
ALT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript_v2_complete.pdf"
OUT_ZIP  = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
MAN_TXT  = V2 / "SHA256-Manifest.txt"

PDFLATEX = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe"
BIBTEX   = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\bibtex.exe"

print("=== [1/4] Updating Figure 1 From Most Recent Image in Downloads ===", flush=True)
dl_dir = Path(os.environ.get("USERPROFILE", "")) / "Downloads"
imgs = sorted(
    [p for p in dl_dir.iterdir() if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")],
    key=lambda x: x.stat().st_mtime,
    reverse=True,
)
assert imgs, "No image found in Downloads! Save the newly generated Figure 1 image into Downloads first."
src_img = imgs[0]
print(f"  Using latest image: {src_img} ({src_img.stat().st_size:,} bytes, mtime={datetime.datetime.fromtimestamp(src_img.stat().st_mtime)})", flush=True)

im = Image.open(src_img).convert("RGB")
fig1_png_name = "fig1_workflow_latest.png"
fig1_png_path = FIG_DIR / fig1_png_name
im.save(fig1_png_path, "PNG", optimize=True)
im.save(FIG_DIR / "fig1_arch_4engine_finops_framework.pdf", "PDF", resolution=300.0)

print("\n=== [2/4] Expanding Detailed Tables (Tab I-IV) & Comprehensive IEEEtran main.tex ===", flush=True)
df_u  = pd.read_csv(PROC_V2 / "summary_v2_4engine_local_vs_live_gcp_ultrascale.csv") if False else __import__("pandas").read_csv(PROC_V2 / "summary_v2_4engine_local_vs_live_gcp_ultrascale.csv")
df_st = __import__("pandas").read_csv(PROC_V2 / "summary_v2_core_local_and_gcp_wilcoxon.csv")
s100  = df_u[df_u["tier_rows"] == 100_000_000]

# Tab I: Core 7-module refactoring speedup across engines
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
\caption{Median refactoring speedup (\texttt{BASE}/\texttt{OPT}) across modules \texttt{M1}--\texttt{M7} on on-premise ($1{,}120$ runs) and live GCP \texttt{n2-standard-8} at $500\text{K}$ rows ($420$ runs), evaluated via paired Wilcoxon signed-rank tests with Holm--Bonferroni correction.}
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

# Tab II: 100M Latency & GCP License-Included Cost
def fmt_lat(sp, eng):
    sub = s100[(s100["spec"] == sp) & (s100["engine"] == eng)]
    if sub.empty:
        return "--"
    r = sub.iloc[0]
    val = float(r["gcp_med_s"]) if __import__("pandas").notna(r["gcp_med_s"]) else float(r["loc_med_s"])
    tag = "G" if __import__("pandas").notna(r["gcp_med_s"]) else "L"
    return f"{val:.2f}s({tag})"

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
\caption{Median execution latency at $10^8$ rows ((G) = live GCP \texttt{n2-standard-8}; (L) = on-premise) and GCP license-included batch cost (USD per $10^8$ rows) across workloads (\texttt{M4} evaluated in core and pilot tiers).}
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
            tb = float(eb.iloc[0]["gcp_med_s"]) if __import__("pandas").notna(eb.iloc[0]["gcp_med_s"]) else float(eb.iloc[0]["loc_med_s"])
            to = float(eo.iloc[0]["gcp_med_s"]) if __import__("pandas").notna(eo.iloc[0]["gcp_med_s"]) else float(eo.iloc[0]["loc_med_s"])
            sp_cells.append(f"{tb/max(to,1e-6):.2f}$\\times$")
        else:
            sp_cells.append("--")
    m5_lines.append(f"  {tr_m}M & {sp_cells[0]} & {sp_cells[1]} & {sp_cells[2]} & {sp_cells[3]}")

m7_lines = []
for e in ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]:
    rb = s100[(s100["engine"] == e) & (s100["spec"] == "M7_BASE")].iloc[0]
    ro = s100[(s100["engine"] == e) & (s100["spec"] == "M7_OPT")].iloc[0]
    db = float(rb["gcp_disk_mb"]) if __import__("pandas").notna(rb["gcp_disk_mb"]) and float(rb["gcp_disk_mb"]) > 0 else float(rb["loc_disk_mb"])
    do = float(ro["gcp_disk_mb"]) if __import__("pandas").notna(ro["gcp_disk_mb"]) and float(ro["gcp_disk_mb"]) > 0 else float(ro["loc_disk_mb"])
    red = (1.0 - do / max(db, 1e-6)) * 100.0
    m7_lines.append(f"{e} & {db:,.0f}MB & {do:,.0f}MB & -{red:.1f}\\% \\\\")

(TBL_DIR / "tab3_m5_m7_crossover.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Parallel scale progression in \texttt{M5} ($10\text{M}$--$100\text{M}$ rows) and physical storage compression in \texttt{M7} at $10^8$ rows.}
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

# Tab IV: 100M FinOps Cost, BYOL vs Lic-Incl & Footprint Summary
t4_lines = []
for eng, lbl in [("ORACLE", "Oracle EE"), ("POSTGRES", "PostgreSQL 17"), ("MYSQL", "MySQL 8.4"), ("DUCKDB", "DuckDB")]:
    es = s100[s100["engine"] == eng]
    c1 = f"\\${float(es[es['spec']=='M1_OPT']['cost_incl_usd_100m'].iloc[0]):.4f}"
    c2 = f"\\${float(es[es['spec']=='M2_OPT']['cost_incl_usd_100m'].iloc[0]):.4f}"
    rb = es[es["spec"] == "M7_BASE"].iloc[0]
    ro = es[es["spec"] == "M7_OPT"].iloc[0]
    db = float(rb["gcp_disk_mb"]) if __import__("pandas").notna(rb["gcp_disk_mb"]) and float(rb["gcp_disk_mb"]) > 0 else float(rb["loc_disk_mb"])
    do = float(ro["gcp_disk_mb"]) if __import__("pandas").notna(ro["gcp_disk_mb"]) and float(ro["gcp_disk_mb"]) > 0 else float(ro["loc_disk_mb"])
    t4_lines.append(f"  {lbl} & {c1} & {c2} & -{(1.0 - do/max(db,1e-6))*100:.1f}\\% \\\\")

(TBL_DIR / "tab4_finops_100m_summary.tex").write_text(r"""\begin{table}[!t]
\centering
\caption{GCP license-included batch cost at $10^8$ rows (\texttt{M1\_OPT}, \texttt{M2\_OPT}) and \texttt{M7} storage savings by engine.}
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

\ifCLASSOPTIONcompsoc
  \markboth{IEEE TRANSACTIONS ON CLOUD COMPUTING}{Noiumkar: PLSQL-FINOPS Multi-Engine Cloud Benchmark}
\fi

\begin{document}

\title{PLSQL-FINOPS: Cross-Engine Empirical Benchmarking and Cloud FinOps Decision Framework Across Oracle EE, PostgreSQL 17, MySQL 8.4, and DuckDB}

\author{Preecha~Noiumkar%
\IEEEcompsocitemizethanks{\IEEEcompsocthanksitem P. Noiumkar is with the Department of Information Technology, Faculty of Informatics, Mahasarakham University, Maha Sarakham 44150, Thailand. E-mail: preecha.n@msu.ac.th; ORCID: 0000-0000-0000-0000 (placeholder).}%
\thanks{This research project was financially supported by Mahasarakham University. Reproducible SQL/PLSQL workloads, telemetry logs, and SHA-256 manifests are available at \texttt{https://github.com/preecha-msu/PLSQL-FINOPS}.}}

\IEEEtitleabstractindextext{%
\begin{abstract}
Enterprise data platforms migrating procedural database pipelines and analytical batches to public clouds face trade-offs among wall-clock latency, I/O amplification, storage footprint, and software licensing cost. We present \textsc{PLSQL-FINOPS}, an empirical benchmarking and cloud FinOps framework evaluating four database engines---Oracle Enterprise Edition, PostgreSQL~17, MySQL~8.4, and DuckDB---across isolated on-premise execution ($1{,}420$ V2 runs plus $1{,}375$ V1 baseline runs) and live Google Cloud \texttt{n2-standard-8} (\texttt{8 vCPU}, \texttt{32 GB RAM}, \texttt{500 GB pd-ssd}) execution ($1{,}641$ verified cloud runs, including $636$ V2 runs across PostgreSQL~17, MySQL~8.4, and DuckDB up to $10^8$ rows and $1{,}005$ V1 Oracle cloud runs, totaling $4{,}436$ project runs). All engines maintain exact decimal checksum parity at $10^8$ rows ($251{,}256{,}796{,}799.22$), with cross-environment rank correlation Spearman $\rho = 0.9290$ ($p = 4.04 \times 10^{-34}$). Empirical results show DuckDB leads ingestion and analytical latency ($0.36\text{s}$ on \texttt{M3\_OPT} and $5.53\text{s}$ on \texttt{M1\_OPT} on GCP) with $81.8\%$ storage compression, while MySQL~8.4 can incur higher batch cost than license-included Oracle when B+Tree I/O expands ($582.67\text{s}$, $\$0.069$ vs. $83.59\text{s}$, $\$0.035$ on \texttt{M1\_OPT}).
\end{abstract}

\begin{IEEEkeywords}
Cloud FinOps, database benchmarking, query optimization, storage compression, cost--performance trade-off.
\end{IEEEkeywords}}

\maketitle
\IEEEdisplaynotcompsoctitleabstractindextext
\IEEEpeerreviewmaketitle

\section{Introduction}\label{sec:intro}
\IEEEPARstart{E}{nterprise} data platforms modernizing legacy stored-procedure pipelines and analytical batch jobs onto cloud infrastructure must balance execution latency, I/O volume, storage footprint, and licensing costs \cite{zhou2014tcc,ferretti2014tcc}. While open-source database engines eliminate direct licensing royalties, compute runtime and storage I/O govern cloud expenditure \cite{yu2022tcc,zhang2022tcc}.

Following Design Science Research principles \cite{hevner2004misq}, this paper contributes: (i)~seven workload modules (\texttt{M1}--\texttt{M7}) capturing row-by-row/procedural loops vs. set-based batching, data gravity and network egress, semi-structured JSON/Parquet ingestion, error routing and PII redaction, sequential vs. parallel aggregation, skewed lookups, and physical compression; (ii)~dual-platform empirical telemetry across $1{,}420$ V2 on-premise runs and $1{,}641$ live Google Cloud \texttt{n2-standard-8} runs up to $10^8$ rows (alongside $1{,}375$ V1 local runs, totaling $4{,}436$ runs); and (iii)~a three-regime FinOps decision model capturing BYOL versus license-included pricing, break-even thresholds, and payback horizons \cite{liu2023tcc,wang2023tcc,rajput2024tcc}.

\begin{figure*}[!t]
\centering
\includegraphics[width=\textwidth]{figures/fig1_workflow_latest.png}
\caption{End-to-end \textsc{PLSQL-FINOPS} architecture illustrating four phases (workload and data layer, parity and control gate, cross-engine \texttt{M1}--\texttt{M7} execution across Oracle EE, PostgreSQL~17, MySQL~8.4, and DuckDB, and on-premise vs. live GCP \texttt{n2-standard-8} FinOps evaluation) alongside telemetry and artifact audit.}
\label{fig:arch}
\end{figure*}

\section{Related Work and Three-Regime FinOps Model}\label{sec:model}
Prior cloud database research investigates service reliability \cite{zhou2014tcc}, quality-of-service guarantees \cite{ferretti2014tcc}, cost-effective provisioning \cite{yu2022tcc}, and pipeline scheduling \cite{zhang2022tcc}. For elapsed compute time $T_{\mathrm{elap}}$ (hours) on an \texttt{n2-standard-8} instance with base compute rate $R_{\mathrm{vm}}$, licensing surcharge $\Delta R_{\mathrm{lic}} \ge 0$, physical read count $N_{\mathrm{io}}$, and egress volume $V_{\mathrm{egr}}$ (MB), batch cost is:
\begin{equation}\label{eq:batch_cost}
C_{\mathrm{batch}} = \left(R_{\mathrm{vm}} + \Delta R_{\mathrm{lic}}\right) T_{\mathrm{elap}} + c_{\mathrm{io}} N_{\mathrm{io}} + c_{\mathrm{egr}} V_{\mathrm{egr}}.
\end{equation}
A zero-license engine ($\Delta R_{\mathrm{lic}} = 0$) reduces license-adjusted cost relative to a licensed engine of latency $T_{\mathrm{lic}}$ whenever $T_{\mathrm{oss}} / T_{\mathrm{lic}} < \tau_{\mathrm{lic}}$, where $\tau_{\mathrm{lic}} = (R_{\mathrm{vm}} + \Delta R_{\mathrm{lic}}) / R_{\mathrm{vm}}$ \cite{wang2023tcc,rajput2024tcc}. We organize FinOps decisions across three regimes: (1)~compute- and license-dominated batches where runtime speedups offset licensing surcharges; (2)~I/O- and storage-dominated batches where buffer-pool misses and compression dictate cost; and (3)~migration payback regimes weighing refactoring and migration effort against recurring cloud savings.

\section{Experimental Testbed and Workload Taxonomy}\label{sec:testbed}
Canonical datasets use fixed seeds, $80/20$ Zipfian account skew, and exact decimal checksum parity ($251{,}256{,}796{,}799.22$ at $10^8$ rows). Cloud benchmarks ran on Google Cloud \texttt{n2-standard-8} (\texttt{8 vCPU}, \texttt{32 GB RAM}, \texttt{500 GB pd-ssd}, \texttt{asia-southeast1-b}) with strict single-engine activation and kernel page-cache flushes (\texttt{drop\_caches}) prior to cold runs. Across engines, \texttt{M1} contrasts procedural loops against set-based SQL/bulk operations; \texttt{M2} contrasts row-level streaming/egress against in-database aggregation; \texttt{M3} contrasts JSON parsing against native bulk/columnar ingestion; \texttt{M4} contrasts error-prone/unstructured handling against structured error capture and masking; \texttt{M5} contrasts single-threaded/serial aggregation against multi-worker parallel execution; \texttt{M6} contrasts uncached row lookups against pre-materialized/cached lookup joins; and \texttt{M7} contrasts uncompressed storage against compressed table/block layouts.

\section{Core Refactoring and Statistical Analysis}\label{sec:core}
Paired \texttt{BASE} versus \texttt{OPT} runs across \texttt{M1}--\texttt{M7} evaluate refactoring impact across both on-premise ($1{,}120$ runs) and live GCP \texttt{n2-standard-8} at $500\text{K}$ rows ($420$ runs), tested via paired Wilcoxon signed-rank tests with Holm--Bonferroni family-wise error control.

\input{tables/tab1_core_wilcoxon_summary.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=\textwidth]{figures/fig2_core_7modules_4engines_speedup.pdf}
\caption{Median refactoring speedups (\texttt{BASE}/\texttt{OPT}, log scale) across modules \texttt{M1}--\texttt{M7} in (a)~on-premise core runs ($1{,}120$ runs) and (b)~live GCP \texttt{n2-standard-8} runs at $500\text{K}$ rows ($420$ runs).}
\label{fig:core_speedup}
\end{figure*}

\section{Multi-Scale and $10^8$-Row Empirical Evaluation}\label{sec:results}
Scaling across $10\text{M}$, $50\text{M}$, and $100\text{M}$ rows exposes engine behavior as working sets exceed in-memory caches \cite{liu2023tcc}. Vectorized columnar execution in DuckDB achieves sub-second to low-second latency on ingestion and analytical scans, whereas row-oriented B+Tree engines incur higher I/O and wall-clock overhead at $10^8$ rows.

\begin{figure*}[!t]
\centering
\includegraphics[width=\textwidth]{figures/fig3_live_gcp_ultrascale_10m_50m_100m.pdf}
\caption{Latency scaling trajectories across $10\text{M}$, $50\text{M}$, and $100\text{M}$ rows comparing live GCP \texttt{n2-standard-8} execution (solid lines) and on-premise execution (dashed lines) for \texttt{M1\_OPT}, \texttt{M2\_OPT}, \texttt{M3\_OPT}, and \texttt{M6\_OPT}.}
\label{fig:ultra_traj}
\end{figure*}

\input{tables/tab2_100m_gcp_finops.tex}

\section{Parallel Scale Crossover, Compression, and FinOps Pareto Analysis}\label{sec:finops}
In \texttt{M5}, parallel coordination overhead at smaller scales gives way to clear speedups at $10^8$ rows, while \texttt{M7} compression reduces \texttt{pd-ssd} storage footprints \cite{liu2023tcc}. Joint cost--latency evaluation at $10^8$ rows highlights Pareto trade-offs across engines \cite{wang2023tcc,rajput2024tcc}, with cross-environment rank correlation Spearman $\rho = 0.9290$ across paired cells.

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
Experiments evaluate single-node \texttt{n2-standard-8} (\texttt{8 vCPU}, \texttt{32 GB RAM}, \texttt{500 GB pd-ssd}) execution on synthetic canonical schemas with deterministic skew. Multi-node clusters, high-concurrency workloads, and production enterprise traces remain for future work.

\section{Conclusion}\label{sec:conclusion}
\textsc{PLSQL-FINOPS} provides an empirical benchmark up to $10^8$ rows and a three-regime cloud FinOps framework across Oracle EE, PostgreSQL~17, MySQL~8.4, and DuckDB, supporting cost- and latency-aware cloud architecture decisions. All scripts and datasets are maintained at \texttt{https://github.com/preecha-msu/PLSQL-FINOPS}.

\clearpage

\section*{Acknowledgments}
This research project was financially supported by Mahasarakham University. The authors also thank technical staff who assisted with experimental environment verification.

\bibliographystyle{IEEEtran}
\bibliography{references}

\end{document}
"""
(MS_V2 / "main.tex").write_text(main_tex, encoding="utf-8", newline="\n")
print("  [OK] Wrote expanded main.tex embedding fig1_workflow_latest.png & all 4 tables.", flush=True)

print("\n=== [3/4] Compiling PDF via pdflatex + bibtex & Repacking Overleaf ZIP + Manifest ===", flush=True)
env_tex = os.environ.copy()
for p_i in range(1, 4):
    subprocess.run([PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"], cwd=str(MS_V2), env=env_tex, check=True)
    if p_i == 1:
        subprocess.run([BIBTEX, "main"], cwd=str(MS_V2), env=env_tex, check=False)

compiled_pdf = MS_V2 / "main.pdf"
final_pdf = OUT_PDF
try:
    shutil.copyfile(str(compiled_pdf), str(OUT_PDF))
    print(f"  [OK] Updated {OUT_PDF.name} ({OUT_PDF.stat().st_size:,} bytes)", flush=True)
except PermissionError:
    shutil.copyfile(str(compiled_pdf), str(ALT_PDF))
    final_pdf = ALT_PDF
    print(f"  [WARN] {OUT_PDF.name} locked; wrote fresh PDF to {ALT_PDF.name} ({ALT_PDF.stat().st_size:,} bytes)", flush=True)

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
print(f"  [OK] Repacked {OUT_ZIP.name} ({OUT_ZIP.stat().st_size:,} bytes)", flush=True)

manifest_lines = [
    "# PLSQL-FINOPS-V2 Cryptographic Audit Manifest (IEEE Transactions on Cloud Computing)",
    f"# Updated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
    "# Repository: https://github.com/preecha-msu/PLSQL-FINOPS",
]
targets = (
    sorted(RAW_V2.glob("*.csv")) + sorted(RAW_V2.glob("*.log")) + sorted(PROC_V2.glob("*.csv")) +
    sorted(FIG_DIR.glob("*.*")) + sorted(TBL_DIR.glob("*.tex")) +
    [MS_V2 / "main.tex", MS_V2 / "references.bib", final_pdf, OUT_ZIP]
)
for ap in targets:
    if ap.exists() and ap.is_file():
        manifest_lines.append(f"{hashlib.sha256(ap.read_bytes()).hexdigest()}  {ap.relative_to(V2).as_posix()}")
MAN_TXT.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")

print("\n=== [4/4] Committing & Pushing Updated Assets to GitHub ===", flush=True)
subprocess.run([
    "git", "add",
    "08_manuscript_ieee_tcc/main.tex",
    "08_manuscript_ieee_tcc/figures/",
    "08_manuscript_ieee_tcc/tables/",
    final_pdf.name,
    OUT_ZIP.name,
    "SHA256-Manifest.txt",
], cwd=str(V2), check=True)
c_res = subprocess.run([
    "git", "commit", "-m",
    "feat(manuscript-v2): embed new Figure 1, expand 3-regime FinOps & module details, update PDF/ZIP/manifest"
], cwd=str(V2), capture_output=True, text=True)
print(" ", (c_res.stdout.strip() or c_res.stderr.strip()), flush=True)
p_res = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print(" ", (p_res.stdout.strip() or p_res.stderr.strip()), flush=True)
print("=== [ALL DONE!] ===", flush=True)
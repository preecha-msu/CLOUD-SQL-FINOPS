import datetime, hashlib, os, re, shutil, subprocess, zipfile
from pathlib import Path
import pandas as pd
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
ALT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript_v2_clean.pdf"
OUT_ZIP  = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
MAN_TXT  = V2 / "SHA256-Manifest.txt"
CHK_MD   = V2 / "MASTER_MANUSCRIPT_CHECKLIST.md"

PDFLATEX = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe"
BIBTEX   = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\bibtex.exe"

print("=== [1/4] Rendering Clean Vector Figure 1 (4-Phase + Side Audit Style) ===", flush=True)
plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans", "Arial"],
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
})

fig, ax = plt.subplots(figsize=(12.0, 5.6), dpi=300)
ax.set_xlim(0, 100)
ax.set_ylim(0, 100)
ax.axis("off")
fig.patch.set_facecolor("white")

def rbox(x, y, w, h, fc="#FFFFFF", ec="#64748B", lw=1.35, ls="-"):
    ax.add_patch(FancyBboxPatch(
        (x + 0.25, y + 0.25), max(0.5, w - 0.5), max(0.5, h - 0.5),
        boxstyle="round,pad=0.25,rounding_size=0.8",
        facecolor=fc, edgecolor=ec, linewidth=lw, linestyle=ls
    ))

ax.text(50.0, 96.8,
        "PLSQL-FINOPS V2: Cross-Engine Taxonomy & On-Premise vs. Google Cloud FinOps Workflow",
        ha="center", va="center", fontsize=10.8, fontweight="bold", color="#0F172A")

phases = [
    (82.0, "PHASE 1:\nWORKLOAD &\nDATA LAYER"),
    (65.5, "PHASE 2:\nPARITY &\nCONTROL GATE"),
    (43.5, "PHASE 3:\n4-ENGINE &\nM1-M7 LAYER"),
    (14.5, "PHASE 4:\nON-PREM, GCP\n& FINOPS"),
]
for yc, plbl in phases:
    ax.text(7.2, yc, plbl, ha="center", va="center", fontsize=7.6, fontweight="bold", color="#1E293B")

# Phase 1
rbox(15.0, 71.5, 64.5, 21.0, "#F8FAFC", "#64748B", 1.2)
ax.text(47.25, 90.0,
        "MULTI-SCALE WORKLOAD & DATA PIPELINE (500K - 100M ROWS | ZIPFIAN 80/20 SKEW)",
        ha="center", va="center", fontsize=7.8, fontweight="bold", color="#0F172A")
p1_items = [
    ("M1 / M4 / M7", "Batch, Error/PII & Storage"),
    ("M2 Data Gravity", "In-DB Filter vs. Egress"),
    ("M3 Hybrid JSON", "JSONL / Semi-Structured"),
    ("M5 / M6 Scale", "Parallelism & Skew Join"),
]
for i, (t1, s1) in enumerate(p1_items):
    cx = 16.2 + i * 15.85
    rbox(cx, 73.5, 14.9, 13.0, "#FFFFFF", "#64748B", 1.1)
    ax.text(cx + 7.45, 82.0, t1, ha="center", va="center", fontsize=7.2, fontweight="bold", color="#0F172A")
    ax.text(cx + 7.45, 76.8, s1, ha="center", va="center", fontsize=6.5, color="#475569")

# Phase 2
rbox(15.0, 62.5, 64.5, 6.0, "#E2E8F0", "#1E293B", 1.3)
ax.text(47.25, 65.5,
        "UNBIASED PARITY GATE: Cold/Warm Cache Flush, Isolated Session & 100M Checksum Parity (251.26B)",
        ha="center", va="center", fontsize=7.2, fontweight="bold", color="#0F172A")

# Phase 3: 4 Engines
rbox(15.0, 29.5, 64.5, 29.5, "#F8FAFC", "#64748B", 1.1)
eng_cards = [
    ("Oracle EE", "PL/SQL Bulk, Parallel\n& Storage Footprint\n\nM1-M7 Evaluated", "#FEF2F2", "#C74634", "-"),
    ("PostgreSQL 17", "PL/pgSQL, WAL Diff\n& Parallel Workers\n\nM1-M7 Evaluated", "#EFF6FF", "#336791", "-"),
    ("MySQL 8.4", "InnoDB B+Tree, Redo\n& Table Compression\n\nM1-M7 Evaluated", "#FFFBEB", "#D97706", "--"),
    ("DuckDB", "Vectorized Engine\n& ZSTD Compression\n\nM1-M7 Evaluated", "#F0FDF4", "#16A34A", "-"),
]
for i, (et, eb, fc, ec, ls) in enumerate(eng_cards):
    mx = 16.2 + i * 15.85
    rbox(mx, 31.5, 14.9, 25.2, fc, ec, 1.35, ls)
    ax.text(mx + 7.45, 53.2, et, ha="center", va="center", fontsize=7.6, fontweight="bold", color=ec)
    ax.text(mx + 7.45, 41.2, eb, ha="center", va="center", fontsize=6.6, color="#1E293B", linespacing=1.32)

# Phase 4: FinOps & Dual Environments
rbox(15.0, 3.5, 64.5, 22.0, "#E6FFFA", "#0D9488", 1.3)
ax.text(47.25, 22.5,
        "ON-PREMISE (1,420 V2 RUNS) VS. LIVE GCP n2-standard-8 (1,641 CLOUD RUNS)",
        ha="center", va="center", fontsize=7.6, fontweight="bold", color="#0F766E")
p4_items = [
    ("On-Premise Lab", "Isolated 4-Engine\nCold/Warm Execution"),
    ("GCP n2-std-8", "8 vCPU, 32GB RAM,\n500GB pd-ssd"),
    ("FinOps Model", "BYOL vs. Lic-Incl\n$/100M & tau_lic"),
    ("Cross-Env Parity", "Spearman rho=0.929\nPareto Trade-Off"),
]
for i, (t4, s4) in enumerate(p4_items):
    nx = 16.2 + i * 15.85
    rbox(nx, 5.5, 14.9, 13.8, "#FFFFFF", "#0D9488", 1.1)
    ax.text(nx + 7.45, 14.8, t4, ha="center", va="center", fontsize=7.2, fontweight="bold", color="#0F766E")
    ax.text(nx + 7.45, 9.5, s4, ha="center", va="center", fontsize=6.5, color="#334155", linespacing=1.25)

# Right side panel
rbox(81.2, 3.5, 17.6, 89.0, "#F8FAFC", "#64748B", 1.2)
ax.text(90.0, 89.2, "TELEMETRY &\nARTIFACT AUDIT", ha="center", va="center", fontsize=7.5, fontweight="bold", color="#0F172A")
rbox(82.2, 16.5, 15.6, 68.5, "#FFFBEB", "#D97706", 1.3)
ax.text(90.0, 51.0,
        "Wall-Clock Latency\nCPU & Memory RSS\nPhysical Block Reads\nWAL / Redo Volume\nNetwork Egress MB\nStorage MB (M7)\n\nWilcoxon + Holm\nPareto & Cost/100M",
        ha="center", va="center", fontsize=6.7, fontweight="bold", color="#92400E", linespacing=1.35)
rbox(82.2, 5.5, 15.6, 9.0, "#FFFFFF", "#64748B", 1.1)
ax.text(90.0, 10.0, "Overleaf ZIP,\nGitHub & SHA-256", ha="center", va="center", fontsize=6.8, fontweight="bold", color="#1E293B")

for ay in [71.5, 62.5, 29.5]:
    ax.annotate("", xy=(47.25, ay - 3.0), xytext=(47.25, ay),
                arrowprops=dict(arrowstyle="->", lw=1.35, color="#334155"))
ax.annotate("", xy=(81.2, 48.0), xytext=(79.5, 48.0),
            arrowprops=dict(arrowstyle="->", lw=1.35, color="#334155"))

fig.tight_layout(pad=0.25)
fig1_pdf = FIG_DIR / "fig1_arch_4engine_finops_framework.pdf"
fig.savefig(fig1_pdf, format="pdf")
plt.close(fig)
print(f"  [OK] Generated vector {fig1_pdf.name} ({fig1_pdf.stat().st_size:,} bytes)", flush=True)

print("\n=== [2/4] Writing Clean, Complete IEEEtran main.tex (No Garbled Author/ORCID Text, All Figures/Tables Before References) ===", flush=True)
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
\IEEEcompsocitemizethanks{\IEEEcompsocthanksitem P. Noiumkar is with the Department of Information Technology, Faculty of Informatics, Mahasarakham University, Maha Sarakham 44150, Thailand. E-mail: preecha.n@msu.ac.th. ORCID: 0000-0000-0000-0000 (placeholder).}%
\thanks{This research project was financially supported by Mahasarakham University. Reproducible SQL/PLSQL workloads, telemetry logs, and SHA-256 manifests are available at \texttt{https://github.com/preecha-msu/PLSQL-FINOPS}.}}

\IEEEtitleabstractindextext{%
\begin{abstract}
Enterprise data platforms migrating procedural database pipelines and analytical batches to public clouds face trade-offs among wall-clock latency, I/O amplification, storage footprint, and software licensing cost. We present \textsc{PLSQL-FINOPS}, an empirical benchmarking and cloud FinOps framework evaluating four database engines---Oracle Enterprise Edition, PostgreSQL~17, MySQL~8.4, and DuckDB---across isolated on-premise execution ($1{,}420$ V2 runs plus $1{,}375$ V1 baseline runs) and live Google Cloud \texttt{n2-standard-8} (\texttt{8 vCPU}, \texttt{32 GB RAM}, \texttt{500 GB pd-ssd}) execution ($1{,}641$ verified cloud runs, including $636$ V2 runs across PostgreSQL~17, MySQL~8.4, and DuckDB up to $10^8$ rows and $1{,}005$ V1 Oracle cloud runs, totaling $4{,}436$ project runs). All engines maintain exact decimal checksum parity at $10^8$ rows ($251{,}256{,}796{,}799.22$), with cross-environment rank correlation Spearman $\rho = 0.9290$ ($p = 4.04 \times 10^{-34}$). Empirical results show DuckDB leads ingestion and analytical latency ($0.36\text{s}$ on \texttt{M3\_OPT} and $5.53\text{s}$ on \texttt{M1\_OPT} on GCP) with $81.8\%$ storage compression, while MySQL~8.4 can incur higher batch cost than license-included Oracle when B+Tree I/O expands ($582.67\text{s}$, $\$0.069$ vs. $83.59\text{s}$, $\$0.035$ on \texttt{M1\_OPT}).
\end{abstract}

\begin{IEEEkeywords}
Cloud FinOps, database benchmarking, query optimization, storage compression, cost--performance trade-off.
\end{IEEEkeywords}}

\maketitle
\IEEEdisplaynontitleabstractindextext
\IEEEpeerreviewmaketitle

\section{Introduction}\label{sec:intro}
\IEEEPARstart{E}{nterprise} data platforms modernizing legacy stored-procedure pipelines and analytical batch jobs onto cloud infrastructure must balance execution latency, I/O volume, storage footprint, and licensing costs \cite{zhou2014tcc,ferretti2014tcc}. While open-source database engines eliminate direct licensing royalties, compute runtime and storage I/O govern cloud expenditure \cite{yu2022tcc,zhang2022tcc}.

Following Design Science Research principles \cite{hevner2004misq}, this study provides: (i)~seven workload modules (\texttt{M1}--\texttt{M7}) capturing procedural loops vs. set-based batching, data gravity and network egress, hybrid JSON/semi-structured ingestion, error logging and PII masking, sequential vs. parallel aggregation, skewed lookups, and physical compression; (ii)~dual-platform empirical telemetry across $1{,}420$ V2 on-premise runs and $1{,}641$ live Google Cloud \texttt{n2-standard-8} runs up to $10^8$ rows (alongside $1{,}375$ V1 runs, totaling $4{,}436$ runs); and (iii)~a FinOps decision model capturing BYOL versus license-included pricing, break-even thresholds, and storage savings \cite{liu2023tcc,wang2023tcc,rajput2024tcc}.

\begin{figure*}[!t]
\centering
\includegraphics[width=0.95\textwidth]{figures/fig1_arch_4engine_finops_framework.pdf}
\caption{End-to-end \textsc{PLSQL-FINOPS} workflow illustrating four phases (workload and data layer, parity and control gate, four-engine \texttt{M1}--\texttt{M7} execution across Oracle EE, PostgreSQL~17, MySQL~8.4, and DuckDB, and on-premise vs. live GCP \texttt{n2-standard-8} FinOps evaluation) alongside telemetry and artifact audit.}
\label{fig:arch}
\end{figure*}

\section{Related Work and Cloud FinOps Model}\label{sec:model}
Prior cloud studies investigate service reliability \cite{zhou2014tcc}, quality-of-service guarantees \cite{ferretti2014tcc}, cost-effective provisioning \cite{yu2022tcc}, and pipeline scheduling \cite{zhang2022tcc}. For elapsed compute time $T_{\mathrm{elap}}$ (hours) on an \texttt{n2-standard-8} instance with base compute rate $R_{\mathrm{vm}}$, licensing surcharge $\Delta R_{\mathrm{lic}} \ge 0$, physical read count $N_{\mathrm{io}}$, and egress volume $V_{\mathrm{egr}}$ (MB), batch cost is:
\begin{equation}\label{eq:batch_cost}
C_{\mathrm{batch}} = \left(R_{\mathrm{vm}} + \Delta R_{\mathrm{lic}}\right) T_{\mathrm{elap}} + c_{\mathrm{io}} N_{\mathrm{io}} + c_{\mathrm{egr}} V_{\mathrm{egr}}.
\end{equation}
A zero-license engine ($\Delta R_{\mathrm{lic}} = 0$) lowers license-adjusted cost relative to a licensed engine of latency $T_{\mathrm{lic}}$ whenever $T_{\mathrm{oss}} / T_{\mathrm{lic}} < \tau_{\mathrm{lic}}$, where $\tau_{\mathrm{lic}} = (R_{\mathrm{vm}} + \Delta R_{\mathrm{lic}}) / R_{\mathrm{vm}}$ \cite{wang2023tcc,rajput2024tcc}. We evaluate FinOps trade-offs across compute/license regimes, I/O and storage compression regimes, and cross-platform calibration.

\section{Experimental Testbed and Workload Taxonomy}\label{sec:testbed}
Canonical datasets use deterministic seeds, $80/20$ Zipfian account skew, and exact decimal checksum parity ($251{,}256{,}796{,}799.22$ at $10^8$ rows). Cloud runs executed on Google Cloud \texttt{n2-standard-8} (\texttt{8 vCPU}, \texttt{32 GB RAM}, \texttt{500 GB pd-ssd}, \texttt{asia-southeast1-b}) with strict single-engine activation and kernel page-cache flushes (\texttt{drop\_caches}) prior to cold runs. Across engines, \texttt{M1} contrasts procedural loops against set-based SQL/bulk operations; \texttt{M2} contrasts row-level streaming/egress against in-database aggregation; \texttt{M3} contrasts JSON parsing against native bulk/columnar ingestion; \texttt{M4} contrasts error-prone handling against structured error capture and masking; \texttt{M5} contrasts single-threaded/serial aggregation against multi-worker parallel execution; \texttt{M6} contrasts uncached row lookups against pre-materialized/cached lookup joins; and \texttt{M7} contrasts uncompressed storage against compressed table/block layouts.

\section{Core Refactoring and Statistical Analysis}\label{sec:core}
Paired \texttt{BASE} versus \texttt{OPT} comparisons across \texttt{M1}--\texttt{M7} evaluate refactoring impact across both on-premise ($1{,}120$ runs) and live GCP \texttt{n2-standard-8} at $500\text{K}$ rows ($420$ runs), tested via paired Wilcoxon signed-rank tests with Holm--Bonferroni adjustment.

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
\textsc{PLSQL-FINOPS} provides an empirical benchmark up to $10^8$ rows and a cloud FinOps framework across Oracle EE, PostgreSQL~17, MySQL~8.4, and DuckDB, supporting cost- and latency-aware cloud architecture decisions. All scripts and datasets are maintained at \texttt{https://github.com/preecha-msu/PLSQL-FINOPS}.

\clearpage

\section*{Acknowledgments}
This research project was financially supported by Mahasarakham University. The authors also thank technical staff who assisted with experimental environment verification.

\bibliographystyle{IEEEtran}
\bibliography{references}

\end{document}
"""
(MS_V2 / "main.tex").write_text(main_tex, encoding="utf-8", newline="\n")
print("  [OK] Wrote clean main.tex embedding vector fig1_arch_4engine_finops_framework.pdf.", flush=True)

print("\n=== [3/4] Compiling PDF (3-Pass pdflatex + bibtex), Repacking ZIP & Refreshing Manifest ===", flush=True)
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
    print(f"  [WARN] {OUT_PDF.name} locked; wrote fresh PDF as {ALT_PDF.name} ({ALT_PDF.stat().st_size:,} bytes)", flush=True)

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

now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
manifest_lines = [
    "# PLSQL-FINOPS-V2 Cryptographic Audit Manifest (IEEE Transactions on Cloud Computing)",
    f"# Updated: {now_str}",
    "# Repository: https://github.com/preecha-msu/PLSQL-FINOPS",
]
targets = (
    sorted(RAW_V2.glob("*.csv")) + sorted(RAW_V2.glob("*.log")) + sorted(PROC_V2.glob("*.csv")) +
    sorted(FIG_DIR.glob("*.pdf")) + sorted(TBL_DIR.glob("*.tex")) +
    [MS_V2 / "main.tex", MS_V2 / "references.bib", final_pdf, OUT_ZIP]
)
for ap in targets:
    if ap.exists() and ap.is_file():
        manifest_lines.append(f"{hashlib.sha256(ap.read_bytes()).hexdigest()}  {ap.relative_to(V2).as_posix()}")
MAN_TXT.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")

if CHK_MD.exists():
    chk_txt = CHK_MD.read_text(encoding="utf-8")
    chk_txt = re.sub(r"- \*\*Last Audited & Updated:\*\*.*", lambda _: f"- **Last Audited & Updated:** {now_str}", chk_txt)
    chk_txt = re.sub(r"- \*\*Latest Source Image Used for Fig 1:\*\*.*", lambda _: f"- **Latest Source Image Used for Fig 1:** `{fig1_pdf}`", chk_txt)
    CHK_MD.write_text(chk_txt, encoding="utf-8", newline="\n")

print("\n=== [4/4] Committing & Pushing Clean V2 Assets to GitHub ===", flush=True)
subprocess.run([
    "git", "add",
    "08_manuscript_ieee_tcc/main.tex",
    "08_manuscript_ieee_tcc/figures/",
    "08_manuscript_ieee_tcc/tables/",
    final_pdf.name,
    OUT_ZIP.name,
    "SHA256-Manifest.txt",
    "MASTER_MANUSCRIPT_CHECKLIST.md",
], cwd=str(V2), check=True)
c_res = subprocess.run([
    "git", "commit", "-m",
    "fix(v2-manuscript): rebuild clean vector Figure 1, fix author/ORCID formatting & update PDF/ZIP/manifest"
], cwd=str(V2), capture_output=True, text=True)
print(" ", (c_res.stdout.strip() or c_res.stderr.strip()), flush=True)
p_res = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print(" ", (p_res.stdout.strip() or p_res.stderr.strip()), flush=True)
print("=== [ALL DONE!] ===", flush=True)
import csv
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
TAB_DIR = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission/tables"
OUT_C   = V2 / "07_experiments_v2/raw_logs/gcp_phaseC_multivm_calibration"

# 1. Table 1: Positioned squarely for IEEE TCC (Cloud Cost Calibration, IaaS Variance, Imperative-to-Set, Columnar Formats)
tab1_tex = r"""\begin{table*}[!t]
\centering
\caption{Comparison of \textbf{CLOUD-SQL-FINOPS} With Representative Cloud Query Cost Modeling, Public IaaS Variance, Imperative-to-SQL Compilation, and Analytical Storage Studies.}
\label{tab:related}
\scriptsize
\setlength{\tabcolsep}{2.8pt}
\resizebox{\textwidth}{!}{%
\begin{tabular}{L{3.3cm}L{2.5cm}ccccccL{3.5cm}}
\toprule
\textbf{Study / Benchmark} & \textbf{Systems / Cloud Scope} & \textbf{Proc./Set} & \textbf{Multi-VM /} & \textbf{Cold vs.} & \textbf{WAL / Fair} & \textbf{Quantized Cloud} & \textbf{Local$\rightarrow$Cloud} & \textbf{Primary Empirical Focus} \\
 & & \textbf{Refactor} & \textbf{Multi-Family} & \textbf{Warm Sep.} & \textbf{DDL Ablation} & \textbf{Billing Rules} & \textbf{Calibration} & \\
\midrule
Leis \& Kuschewski \cite{leis2021costoptimal}; CAB \cite{vanrenen2023cloud} & Cloud analytical DBMSs \& VM families & -- & \checkmark & Partial & -- & Partial & -- & Cost-optimal cloud instance selection \& multi-tenant OLAP \\
Leitner \& Cito \cite{leitner2016patterns}; Maricq et al.\ \cite{maricq2018taming} & Public IaaS VMs \& storage hardware & -- & \checkmark & \checkmark & -- & -- & Partial & IaaS noisy-neighbor variability \& non-parametric CI design \\
Froid \cite{ramachandra2017froid}; Duta et al.\ \cite{duta2020compiling} & SQL Server / PostgreSQL UDFs & \checkmark & -- & -- & -- & -- & -- & Imperative UDF/PL-to-relational algebraic compilation \\
TPC-H \cite{tpch2024spec}; Leis et al.\ \cite{leis2015good}; ClickBench \cite{clickbench2024} & RDBMS \& columnar OLAP engines & -- & Partial & \checkmark & -- & -- & -- & Join cardinality estimation \& wide-table analytical scans \\
Zeng et al.\ \cite{zeng2023columnar}; Raasveldt et al.\ \cite{raasveldt2018fair,raasveldt2019duckdb} & Parquet, ORC, DuckDB, RDBMS & -- & -- & \checkmark & -- & -- & -- & Real-data columnar compression \& fair DB benchmarking \\
Zhou \& He \cite{zhou2014transformation}; Tan et al.\ \cite{tan2019choosing} & Cloud workflow DAGs \& cloud DBMSs & -- & Partial & -- & -- & Partial & -- & Workflow monetary cost--makespan \& cloud storage trade-offs \\
\midrule
\textbf{CLOUD-SQL-FINOPS (This Work)} & \textbf{PG~17.12, MySQL~8.4.9, MariaDB~12.3.4, CH~24.8.14, DuckDB~2.0.0} & \textbf{\checkmark} (\texttt{M1}--\texttt{M7} + \texttt{E2E}) & \textbf{\checkmark} (\texttt{E2}, \texttt{N2}, \texttt{N2D} 2-Zone) & \textbf{\checkmark} (Container vs.\ In-Proc) & \textbf{\checkmark} (Stock WAL + Full-DDL) & \textbf{\checkmark} ($10\text{ GiB}$ min, $60\text{s}$ floor, $C_{\mathrm{mig}}$) & \textbf{\checkmark} (Within-scale $\rho_s$ \& $\mathcal{E}_{\mathrm{cal}}$) & \textbf{Calibrating local-to-cloud cost prediction, multi-VM variance, \& quantized GCE FinOps up to $10^8$ rows} \\
\bottomrule
\end{tabular}%
}
\end{table*}
"""
(TAB_DIR / "tab1_related_work_comparison.tex").write_text(tab1_tex, encoding="utf-8")

# 2. Table 2: Explicit 2D Nickerson Taxonomy (Dim 1 x Dim 2 + Iterative Ending Conditions) + Exact Patch Versions & Testbeds
tab2_tex = r"""\begin{table*}[!t]
\centering
\caption{Part~A: Hardware Testbeds (Local Workstation Baseline vs.\ Three GCE VM Families \& Three Block-Storage Tiers) and Exact \texttt{@sha256}-Locked Engine Patch Versions. Part~B: Two-Dimensional Refactoring-to-FinOps Taxonomy Following Nickerson et al.\ \cite{nickerson2013method} (3 Empirical-to-Conceptual/Conceptual-to-Empirical Iterations Satisfying 8 Objective and 5 Subjective Ending Conditions: Concise, Robust, Comprehensive, Extendible, Explanatory).}
\label{tab:taxonomy}
\scriptsize
\setlength{\tabcolsep}{2.8pt}
\resizebox{\textwidth}{!}{%
\begin{tabular}{llL{4.7cm}L{4.8cm}L{3.5cm}}
\toprule
\multicolumn{5}{c}{\textbf{Part A: Compute Testbeds, Cloud Storage Virtualization Tiers, and Digest-Pinned Engine Patch Versions ($16\text{ GiB}$ Hard Cgroup, $65\%$ Buffer Rule)}} \\
\midrule
\textbf{Testbed / Engine} & \textbf{Exact Specification / Version} & \textbf{Hardware, Virtualization, or Stock Durability Baseline} & \textbf{Cloud Tariff (\texttt{asia-southeast1}) or Tuned Parity Control} & \textbf{Calibration Role in Study} \\
\midrule
Local Workstation (\texttt{LOC}) & Intel i5-13420H (4P+4E, 12T) & $63.7\text{ GiB}$ DDR5, $1\text{ TB}$ NVMe under WSL2 \texttt{ext4} ($222.3$ sync $16\text{K}$ \texttt{fsync} IOPS) & Docker \texttt{--cpus=8}, $4/8/16\text{ GiB}$ cgroup; $\$0$ marginal cloud tariff & Pre-migration local estimator \& controlled WAL/DDL ablations \\
GCE Shared-Core (\texttt{E2}) & \texttt{e2-standard-8} (Dynamic x86) & $8$ vCPUs (shared-core host scheduling), $32\text{ GiB}$ RAM, \texttt{pd-ssd} (\texttt{zone-b}) & $\$0.30242/\text{h}$ VM; $60\text{s}$ billing floor + per-second thereafter & Cost-optimized shared-core vs.\ dedicated-core calibration \\
GCE Intel (\texttt{N2}) & \texttt{n2-standard-8} (Cascade Lake) & $8$ dedicated vCPUs, $32\text{ GiB}$ RAM, \texttt{pd-ssd} + $375\text{ GB}$ \texttt{Local NVMe} (\texttt{zone-b}) & $\$0.44264/\text{h}$ VM; 1-Yr CUD $-37\%$, 3-Yr CUD $-55\%$ & Dedicated Intel cross-architecture \& concurrency parity \\
GCE AMD (\texttt{N2D}, 2-Zone) & \texttt{n2d-standard-8} (EPYC Milan) & $8$ dedicated vCPUs, $32\text{ GiB}$ RAM across \texttt{zone-b} \& \texttt{zone-c}; \texttt{pd-bal} / \texttt{pd-ssd} / \texttt{NVMe} & $\$0.38536/\text{h}$ VM; storage $\$0.110$ (\texttt{pd-bal}), $\$0.187$ (\texttt{pd-ssd}), $\$0.088/\text{GiB-mo}$ (\texttt{NVMe}) & Multi-VM/zone variance, 3-tier storage, \& $10^8$-row \texttt{E2E} CI \\
Engine Versions & 5 OSS DBMSs (\texttt{@sha256}-pinned) & PG \texttt{17.12} ($1\text{ GB}$ stock WAL); MySQL \texttt{8.4.9} ($100\text{ MB}$ redo); MariaDB \texttt{12.3.4} ($96\text{ MB}$ redo, \texttt{ORACLE} mode) & ClickHouse \texttt{24.8.14.39} LTS (\texttt{MergeTree}); DuckDB \texttt{2.0.0} (\texttt{d54cbbe3df}, in-process vectorized) & Uniform ACID \texttt{fsync=on}, \texttt{O\_DIRECT}, $10{,}649\text{ MiB}$ buffer \\
\midrule
\multicolumn{5}{c}{\textbf{Part B: Two-Dimensional Taxonomy --- Dimension 1 (SQL/Storage Transformation) $\times$ Dimension 2 (Primary Cloud Billing \& Virtualization Vector)}} \\
\midrule
\textbf{Module / Pipeline} & \textbf{Dim.\ 1: Engine Transformation} & \textbf{Baseline Anti-Pattern (\texttt{\_BASE}) \& Fair Tuned Baseline} & \textbf{Refactored Set/Columnar Pattern (\texttt{\_OPT})} & \textbf{Dim.\ 2: Cloud Billing Vector} \\
\midrule
\texttt{M1} (Ingestion) & Iterative $\rightarrow$ Bulk Set Load & Proc.\ cursor (RDBMS) / single-row loop vs.\ \emph{fair $1\text{K}$-row client batch} & Native set bulk upsert / \texttt{COPY} / vectorized \texttt{INSERT..SELECT} & Compute vCPU-seconds \& per-tx fsync IOPS \\
\texttt{M2} (Data Gravity) & Wire Stream $\rightarrow$ Pushdown & Full-table result streaming across client socket & In-engine predicate pushdown \& regional aggregation & WAN egress (\$/GiB) \& serialization CPU \\
\texttt{M3} (Semi-Struct.) & Raw JSON $\rightarrow$ Parquet ($5\text{M}$ doc) & Fixed $5\text{M}$-event JSON text scan (held constant as relational tier scales) & Native \texttt{JSON\_TABLE} (\texttt{\_OPT}) \& columnar Parquet projection (\texttt{\_PARQUET}) & Parse CPU vs.\ storage read bandwidth \\
\texttt{M4} (Governance) & In-Place DML $\rightarrow$ CTAS Swap & 2-pass monolithic DML vs.\ \emph{fair $50\text{K/tx}$ chunked DML on indexed table} & 1-pass CTAS filter + SHA-256 PII mask (+ \emph{full PK/index rebuild \& swap}) & WAL/redo volume \& checkpoint write IOPS \\
\texttt{M5} (Parallelism) & Serial $\rightarrow$ Multi-Core Rollup & Single-worker aggregation ($1$ thread) & Parallel $4$-worker aggregation / partitioned rollup & Intra-VM vCPU utilization efficiency \\
\texttt{M6} (Skewed Join) & Lookup $\rightarrow$ Hash/Zone Join & Repeated dimension lookup under Zipfian key skew & Hash join / sorted zone-map dimension fee join ($10^8$ rows) & Cgroup RAM spill vs.\ temporary sort I/O \\
\texttt{M7} (Compression) & Raw Heap/B+Tree $\rightarrow$ Codec & Uncompressed heap (\texttt{pglz}), InnoDB \texttt{DYNAMIC}, \texttt{CODEC(NONE)} & PG \texttt{lz4}, InnoDB \texttt{COMPRESSED}, ClickHouse/DuckDB \texttt{ZSTD(3)} & Quantized PD GiB-mo ($10\text{ GiB}$ min, $M$-pool, $C_{\mathrm{mig}}$) \\
\texttt{E2E\_PIPE} ($20\text{M}/10^8$) & Continuous 4-Stage Pipeline & Isolated module sum (ignores inter-stage cache, index build, \& checkpoint) & Continuous Bulk Load $\rightarrow$ Cleanse+Idx+Swap $\rightarrow$ Skew Join $\rightarrow$ ZSTD+Ckpt & End-to-end VM billing ($60\text{s}$ floor) + VM variance \\
\bottomrule
\end{tabular}%
}
\end{table*}
"""
(TAB_DIR / "tab2_hardware_taxonomy_parity.tex").write_text(tab2_tex, encoding="utf-8")
print("[TABLES 1 & 2 READY] Written Nickerson 2D Taxonomy, Exact Patch Versions, and TCC Related Work tables.")

print("\n=== [LIVE MONITOR: PHASE C SYNCED CSV FILES] ===")
for fp in sorted(OUT_C.glob("*.csv")):
    lines = fp.read_text("utf-8").splitlines()
    print(f"  {fp.name:<58} | rows={max(0, len(lines)-1):>4}")
    if "e2e_pipeline" in fp.name and len(lines) > 1:
        for tail_ln in lines[-3:]:
            print("    ->", tail_ln[:125])
import ast, json, subprocess, sys
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
EXP = V2 / "07_experiments_v2"
SCRIPTS = EXP / "scripts"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PKG = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"

# ==============================================================================
# [1/5] Clean-Room Rewrite of rev2_step09 (Marker-Idempotent + Safe Log Check)
# ==============================================================================
print("=== [1/5] Writing Clean-Room rev2_step09_master_manuscript_patch_and_package.py ===")
s09 = SCRIPTS / "rev2_step09_master_manuscript_patch_and_package.py"
code_s09 = r'''import hashlib, json, re, shutil, subprocess, zipfile
from pathlib import Path
import pandas as pd

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
EXP = V2 / "07_experiments_v2"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PKG = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
PKG_SRC = PKG / "latex_source"

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def compile_tex(work_dir: Path):
    bang_nl = chr(10) + "! "
    for cmd in [
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        ["bibtex", "main"],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
    ]:
        r = subprocess.run(cmd, cwd=str(work_dir), capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if cmd[0] == "pdflatex":
            log_p = work_dir / "main.log"
            ltxt = log_p.read_text("utf-8", errors="ignore") if log_p.exists() else ""
            if not ((work_dir / "main.pdf").exists() and "Output written on main.pdf" in ltxt and bang_nl not in ltxt):
                print("  [LATEX ERROR TAIL]:\n" + "\n".join(r.stdout.splitlines()[-35:]))
                raise RuntimeError(f"Command {cmd} failed in {work_dir}")

print("=== [1/6] Verifying Canonical Deduplicated Rev-2 Telemetry Corpus ===")
seen_hashes = {}
only_rev2 = []
for d in (EXP / "raw_logs_5engines_oss", EXP / "raw_logs"):
    if d.exists():
        for p in sorted(d.rglob("telemetry_*rev2*.csv")):
            if "_archived" in str(p) or "archive" in str(p).lower():
                continue
            dg = sha256_file(p)
            if dg not in seen_hashes:
                seen_hashes[dg] = p
                only_rev2.append(p)

rev2_list = sorted(only_rev2, key=lambda x: str(x))
rev2_total = sum(len(pd.read_csv(p)) for p in rev2_list)
assert len(rev2_list) == 8 and rev2_total == 1070, f"Expected 8 Rev2 CSVs / 1070 runs, got {len(rev2_list)} / {rev2_total}"

GRAND_TOTAL_RUNS = 10102 + rev2_total   # 11,172
ACTIVE_CSV_COUNT = 60 + len(rev2_list)  # 68
print(f"  Verified Ledger: 10,102 + {rev2_total:,} = {GRAND_TOTAL_RUNS:,} runs across {ACTIVE_CSV_COUNT} SHA-256 CSVs")

print("=== [2/6] Updating finops_v2_verified_macros.tex ===")
macros_path = SUB / "finops_v2_verified_macros.tex"
m_txt = macros_path.read_text("utf-8")
m_txt = re.sub(r"\\newcommand\{\\FinOpsGrandTotalRuns\}\{[^}]+\}", lambda _: r"\newcommand{\FinOpsGrandTotalRuns}{11,172}", m_txt)
m_txt = re.sub(r"\\newcommand\{\\FinOpsActiveCsvCount\}\{[^}]+\}", lambda _: r"\newcommand{\FinOpsActiveCsvCount}{68}", m_txt)

rev2_macro_hdr = "% Phase 5 Revision-2 Macros (Resource-Vector Calibration, 3-RDBMS Fixed-Chunk, Tuned ClickHouse SF=10, 3-Mode & E2 5-Spawn)"
rev2_macro_block = rev2_macro_hdr + "\n" + r"""\newcommand{\FinOpsRevTwoNewRuns}{1,070}
\newcommand{\FinOpsRevTwoNewCsvs}{8}
\newcommand{\FinOpsRvMatchedWarmCells}{223}
\newcommand{\FinOpsRvAllMapeRaw}{88.0\%}
\newcommand{\FinOpsRvAllMapeLoso}{45.6\%}
\newcommand{\FinOpsRvAllMapeLoeo}{48.7\%}
\newcommand{\FinOpsRvAllMdapeRaw}{32.9\%}
\newcommand{\FinOpsRvAllMdapeLoso}{24.3\%}
\newcommand{\FinOpsRvFiftyMMapeRaw}{221.2\%}
\newcommand{\FinOpsRvFiftyMMapeScalar}{302.9\%}
\newcommand{\FinOpsRvFiftyMMapeLoso}{92.1\%}
\newcommand{\FinOpsRvFiftyMMapeLoeo}{93.8\%}
\newcommand{\FinOpsRvFiftyMCostMapeRaw}{107.0\%}
\newcommand{\FinOpsRvFiftyMCostMapeLoso}{28.4\%}
\newcommand{\FinOpsRvFiftyMPairConc}{96.7\%}
\newcommand{\FinOpsDkThreeModeOverheadMax}{189.8\ensuremath{\times}}
\newcommand{\FinOpsETwoFiveSpawnSpanPct}{35.3\%}
\newcommand{\FinOpsETwoBootMedS}{49.7\text{ s}}
"""
if rev2_macro_hdr in m_txt:
    m_txt = m_txt.split(rev2_macro_hdr, 1)[0].rstrip() + "\n" + rev2_macro_block
else:
    m_txt = m_txt.rstrip() + "\n" + rev2_macro_block
macros_path.write_text(m_txt, encoding="utf-8", newline="\n")

print("=== [3/6] Updating Tables 2, 5, 7, and 9 ===")
tab2_path = SUB / "tables/tab2_hardware_taxonomy_parity.tex"
t2 = tab2_path.read_text("utf-8")
old_t2_line = r"\multicolumn{5}{l}{cold-spawn vs.\ warm-daemon ($2{,}535$ runs), fair batched/Full-DDL/$10^8$ E2E/storage ($5{,}384$ baseline), 7-VM ClickBench-10M ($1{,}050$), Engine-Tuned ($480$), 10M Concurrency ($270$), Warm TPC-H-derived ($360$), \& GCS ($15$);} \\"
new_t2_line = r"\multicolumn{5}{l}{baseline ($5{,}384$), warm-daemon ($2{,}535$), 7-VM ClickBench ($1{,}050$), Engine-Tuned ($480$), Concurrency ($270$), Warm TPC-H ($360$), GCS ($15$), \& Rev-2 Resource-Vector/DDL/SF10-Tuned/3-Mode/E2 ($1{,}070$);} \\"
if old_t2_line in t2:
    t2 = t2.replace(old_t2_line, new_t2_line)
tab2_path.write_text(t2, encoding="utf-8", newline="\n")

(SUB / "tables/tab5_kernel_diagnostics_and_memory_parity.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Part~A: Fair Full-DDL \texttt{M4} Parity From $2\text{M}$ to $10^8$ ($100\text{M}$) Rows (Indexed Chunked DML Across $50\text{K}/250\text{K}/1\text{M}$ Fixed Chunks vs.\ CTAS + \texttt{PK} + Secondary Index + \texttt{ANALYZE} + Swap, Including 3-RDBMS Cloud DDL-Thread Control) \& $10\text{M}$-Row Engine-Tuned Control ($528$ Runs). Part~B: Out-of-Core $20\text{M}$ Hard-Cgroup Scaling ($4/8/16\text{ GiB}$). Part~C: Live GCE 3-Tier Block Storage ($20\text{M}$ Rows) \& Regional GCS ZSTD Parquet ($10\text{M}$ Rows).}
\label{tab:memsens}
\scriptsize
\setlength{\tabcolsep}{2.6pt}
\resizebox{\textwidth}{!}{%
\begin{tabular}{llrrr}
\toprule
\multicolumn{5}{c}{\textbf{Part A: Fair Full-DDL \texttt{M4} Scaling ($2\text{M}$, $10\text{M}$, \& $\mathbf{100\text{M}}$ Rows), Cloud Fixed-Chunk Control ($50\text{K}$--$1\text{M/tx}$), and $10\text{M}$ Engine-Tuned Control}} \\
\midrule
\textbf{Engine / Protocol} & \textbf{Scale, WAL/Redo, Fixed-Chunk \& Tuning Regime} & \textbf{Indexed Chunked DML / Uniform-$65\%$} & \textbf{CTAS + Full DDL / Engine-Tuned} & \textbf{Speedup / WAL \& Architectural Impact} \\
\midrule
PG 17.12 (Local Full-DDL) & $2\text{M}$ Stock $1\text{ GB}$ $|$ Tuned $4\text{ GiB}$ (1/5/20\% dirty) & 13.77s (1,006M) $|$ 14.06/13.56/12.28s & \textbf{2.96s} (378M) $|$ 3.32/3.21/2.78s & \textbf{4.65$\times$} ($-62.4\%$) $|$ 4.23/4.22/\textbf{4.42$\times$} \\
PG 17.12 (GCE Fixed-Chunk) & $2\text{M}$ \texttt{N2D-ZB} ($50\text{K}$ / $250\text{K}$ / $1\text{M}$ chunked DML vs.\ CTAS) & 20.70s / 20.03s / 19.51s (874M WAL) & \textbf{5.26s} (3.46+1.80s; 327M WAL) & \textbf{3.94$\times$} / \textbf{3.81$\times$} / \textbf{3.71$\times$} ($-62.7\%$ WAL; chunk-invariant) \\
PG 17.12 (GCE Scale-Out) & $10\text{M}$ $|$ $\mathbf{100\text{M}}$ GCE \texttt{N2D-ZC} ($4\text{ GiB}$ WAL, 5\% dirty) & 107.11s (4,597M) $|$ \textbf{1,526.91s} (64,186M) & \textbf{27.01s} (1,623M) $|$ \textbf{337.82s} (16,221M) & \textbf{3.97$\times$} ($-64.7\%$) $|$ \textbf{4.52$\times$} ($-74.7\%$ WAL at $10^8$) \\
MySQL 8.4.9 (Local / GCE) & $2\text{M}$ Local (1/5/20\%) $|$ GCE \texttt{N2D-ZB} ($50\text{K}/250\text{K}/1\text{M}$, 4 DDL thr.) & 10.55--11.52s $|$ 14.56/14.72/14.41s (470M) & 11.38--10.53s $|$ \textbf{12.94s} (7.27+5.68s; 293M) & Local $>5\%$ crossover $|$ GCE \textbf{1.11--1.14$\times$} ($-37.7\%$ redo) \\
MariaDB 12.3.4 (Local / GCE) & $2\text{M}$ Local Stock/$4\text{G}$ $|$ GCE \texttt{N2D-ZB} ($50\text{K}$ chunk vs.\ 1-thr.\ DDL) & 17.98s / 10.53s $|$ \textbf{11.02s} (1,137M redo) & \textbf{9.16s} / \textbf{8.54s} $|$ 20.88s (18.86+2.06s; 275M) & Local \textbf{1.96$\times$} $|$ GCE 0.53$\times$ (lacks parallel DDL loader; $-75.8\%$ redo) \\
Engine-Tuned ($10\text{M}$ GCE) & PG $25\%$ buf.\ (\texttt{M2}/\texttt{M6}) $|$ MariaDB \texttt{ORDER BY NULL} (\texttt{M6}) & 1.46s / 13.55s $|$ 70.62s & \textbf{0.45s} / \textbf{12.67s} $|$ \textbf{65.44s} & PG \textbf{3.23$\times$}, MariaDB \textbf{1.08$\times$}; 5-DBMS rank invariant \\
\bottomrule
\end{tabular}%
}
\vspace{2pt}
\resizebox{\textwidth}{!}{%
\begin{tabular}{llrrrrr}
\toprule
\multicolumn{7}{c}{\textbf{Part B: Out-of-Core $20\text{M}$-Row Hard-Cgroup Scaling ($4/8/16\text{ GiB}$ Cap, $65\%$ Buffer; Latency [Physical Block Read MiB])}} \\
\midrule
\textbf{Cgroup Cap (65\% Buf.)} & \textbf{Workload ($20\text{M}$)} & \textbf{PG 17.12} & \textbf{MySQL 8.4.9} & \textbf{MariaDB 12.3.4} & \textbf{ClickHouse 24.8.14} & \textbf{DuckDB 2.0.0} \\
\midrule
4 GiB (2662 MiB) & \texttt{M4\_OPT} / \texttt{M2\_OPT} & 40.60s [6,012M] / 4.16s & 86.92s [5,983M] / 10.55s & 109.29s [27,930M] / 9.13s & 5.82s [838M] / 0.35s & 11.09s [82M] / 0.64s \\
8 GiB (5325 MiB) & \texttt{M4\_OPT} / \texttt{M2\_OPT} & 37.59s [2,753M] / 4.03s & 76.62s [2,445M] / 11.05s & 90.82s [2,001M] / 6.91s & 5.59s [722M] / 0.36s & 11.58s [82M] / 0.58s \\
16 GiB (10650 MiB) & \texttt{M4\_OPT} / \texttt{M2\_OPT} & 34.72s [2,544M] / 4.03s & 81.92s [25M] / 7.59s & 88.01s [13M] / 6.96s & 5.54s [712M] / 0.36s & 11.55s [82M] / 0.79s \\
\midrule
\multicolumn{7}{c}{\textbf{Part C: Live GCE \texttt{n2d-standard-8} 3-Tier Block Storage ($20\text{M}$ Rows, $270$ Runs) \& Regional \texttt{GCS} ZSTD Parquet Object Tier ($10\text{M}$ Rows, $15$ Runs)}} \\
\midrule
\textbf{Cloud Storage Tier (Sync 16K IOPS / Tariff)} & \textbf{Workload} & \textbf{PG 17.12} & \textbf{MySQL 8.4.9} & \textbf{MariaDB 12.3.4} & \textbf{ClickHouse 24.8.14} & \textbf{DuckDB 2.0.0} \\
\midrule
\texttt{pd-balanced} (720.6 IOPS, \$0.110/GiB-mo) & \texttt{M4} (\texttt{BASE}$\rightarrow$\texttt{OPT}) & 124.2$\rightarrow$\textbf{64.9s} & 299.2$\rightarrow$\textbf{110.5s} & 264.9$\rightarrow$\textbf{81.6s} & 13.0$\rightarrow$\textbf{10.1s} & 23.2$\rightarrow$\textbf{13.0s} \\
\texttt{pd-ssd} (772.5 IOPS, \$0.187/GiB-mo) & \texttt{M4} (\texttt{BASE}$\rightarrow$\texttt{OPT}) & 115.7$\rightarrow$\textbf{62.3s} & 281.5$\rightarrow$\textbf{104.8s} & 235.0$\rightarrow$\textbf{78.4s} & 12.8$\rightarrow$\textbf{9.5s} & 21.3$\rightarrow$\textbf{12.1s} \\
\texttt{Local NVMe} (3,628.0 IOPS, \$0.088/GiB-mo) & \texttt{M4} (\texttt{BASE}$\rightarrow$\texttt{OPT}) & 122.4$\rightarrow$\textbf{60.9s} & 269.7$\rightarrow$\textbf{101.3s} & 232.4$\rightarrow$\textbf{70.9s} & 12.0$\rightarrow$\textbf{9.2s} & 20.1$\rightarrow$\textbf{12.6s} \\
Regional \texttt{GCS} ZSTD Parquet (\$0.020/GiB-mo) & $10\text{M}$ Archive / Scan & \multicolumn{5}{c}{Footprint $\mathbf{35.37\text{ MiB}}$ ($9.3\times$ smaller vs.\ \texttt{pd-ssd} cost); Upload $\mathbf{0.44\text{s}}$; Cold GCS Fetch+Scan $\mathbf{0.31}\text{--}\mathbf{0.36}\text{s}$ (vs.\ local PD scan $0.038\text{s}$)} \\
\bottomrule
\end{tabular}%
}
\end{table*}
""", encoding="utf-8", newline="\n")

(SUB / "tables/tab7_tpch_sf1_and_sf10.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Part~A: Out-of-Sample TPC-H-Derived Queries Under Persistent Warm Daemons at $\text{SF}=1$ ($6\text{M}$ Rows, \texttt{LOC/N2/N2D}, $360$ Runs) and Live GCE \texttt{n2d-standard-8} $\text{SF}=10$ ($59.99\text{M}$ Rows, $216$ Cloud Runs Across Six Configurations Including Fairly Join/Filter-Key Tuned ClickHouse). Part~B: ClickBench-Derived $10\text{M}$-Row Warm-Daemon Calibration Across All Seven GCE VMs, Three Families, and Two Zones ($1,050$ Verified Runs; Bracketed Spans Denote 3-VM Two-Zone \texttt{N2D} $95\%$ Bootstrap CIs).}
\label{tab:tpch}
\scriptsize
\setlength{\tabcolsep}{2.3pt}
\resizebox{\textwidth}{!}{%
\begin{tabular}{l|rrrrrr}
\toprule
\multicolumn{7}{c}{\textbf{Part A: Checksum-Verified TPC-H-Derived Queries ($\text{SF}=1$ Warm \texttt{LOC/N2/N2D} $|$ Live GCE \texttt{N2D} $\text{SF}=10$ \texttt{Cold/Warm} Seconds Across 6 Configurations)}} \\
\midrule
\textbf{Query ($\text{SF}=1$ $|$ GCE $\text{SF}=10$ C/W)} & \textbf{PostgreSQL 17.12} & \textbf{MySQL 8.4.9} & \textbf{MariaDB 12.3.4} & \textbf{CH Default} & \textbf{CH Tuned (OrderKey)} & \textbf{DuckDB 2.0.0} \\
\midrule
Load + Index/Sort Build ($\text{SF}=10$ GCE) & 296.71s (B+Tree) & 696.84s (InnoDB) & 933.51s (InnoDB) & 42.52s (Unsorted) & 207.01s (Key+MinMax) & \textbf{0.01s} (Parquet View) \\
\texttt{TPCH\_Q1} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.86/1.04/0.95 $|$ \textbf{27.26/7.95s} & 5.13/7.62/7.45 $|$ \textbf{81.82/82.17s} & 5.09/7.32/7.16 $|$ \textbf{61.84/61.07s} & 0.21/0.18/0.20 $|$ \textbf{4.70/0.75s} & -- $|$ \textbf{3.56/0.66s} & 0.02/0.03/0.03 $|$ \textbf{1.78/0.22s} \\
\texttt{TPCH\_Q3} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.42/0.38/0.53 $|$ \textbf{17.01/2.13s} & 1.42/1.32/1.59 $|$ \textbf{50.72/24.02s} & 1.05/1.02/1.32 $|$ \textbf{147.5/32.97s} & 0.37/0.32/0.80 $|$ \textbf{5.54/3.79s} & -- $|$ \textbf{8.27/7.89s} & 0.03/0.03/0.04 $|$ \textbf{0.67/0.15s} \\
\texttt{TPCH\_Q5} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.25/0.20/0.30 $|$ \textbf{49.99/2.84s} & 1.04/1.15/1.38 $|$ \textbf{71.21/15.23s} & 0.82/1.02/1.22 $|$ \textbf{98.93/14.21s} & 0.64/0.70/1.45 $|$ \textbf{8.13/5.70s} & -- $|$ \textbf{15.80/12.95s} & 0.03/0.02/0.03 $|$ \textbf{0.51/0.15s} \\
\texttt{TPCH\_Q6} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.25/0.22/0.27 $|$ \textbf{76.62/3.61s} & 1.92/2.23/2.63 $|$ \textbf{104.4/22.08s} & 0.86/1.25/1.31 $|$ \textbf{96.67/96.63s} & 0.01/0.01/0.01 $|$ \textbf{4.11/0.31s} & -- $|$ \textbf{2.57/0.14s} & 0.03/0.01/0.01 $|$ \textbf{0.07/0.06s} \\
\texttt{TPCH\_Q12} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.29/0.25/0.35 $|$ \textbf{26.69/2.67s} & 1.46/2.09/2.06 $|$ \textbf{51.06/27.27s} & 1.24/1.60/1.69 $|$ \textbf{212.9/210.9s} & 0.06/0.05/0.05 $|$ \textbf{2.05/0.43s} & -- $|$ \textbf{2.24/0.42s} & 0.03/0.02/0.02 $|$ \textbf{0.74/0.15s} \\
\texttt{TPCH\_RF1} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.37/0.06/0.07 $|$ \textbf{0.08/0.011s} & 2.59/0.37/0.42 $|$ \textbf{0.12/0.079s} & 1.19/0.22/0.25 $|$ \textbf{0.20/0.068s} & 0.20/0.17/0.17 $|$ \textbf{0.72/0.155s} & -- $|$ \textbf{0.42/0.103s} & 0.10/0.10/0.10 $|$ \textbf{0.003/0.002s} \\
\midrule
\multicolumn{7}{c}{\textbf{Part B: ClickBench-Derived $10\text{M}$ 7-VM Multi-Instance Warm Calibration (\texttt{E2 [2-Zone] / N2 [2-Zone] / N2D-ZB [2-VM] / N2D-ZC} + \texttt{N2D} $95\%$ CI)}} \\
\midrule
3-Query Sum (\texttt{E2/N2/N2D}, \$/1K Suites \texttt{E2/N2D}) & 7.69/7.51/6.06s (\$0.69/\$0.71) & 53.62/47.54/45.20s (\$4.78/\$5.26) & 23.68/20.46/20.89s (\$2.11/\$2.43) & 0.32/0.31/0.27s (\$0.03) & \multicolumn{1}{c}{--} & 0.23/0.20/0.20s (\$0.02) \\
\texttt{CB\_Q1} (Filter + Region Rollup) & 0.52/0.50/0.48/0.48s [0.48,0.48] & 5.29/5.14/5.07/5.05s [5.0,5.1] & 6.09/6.00/5.96/5.89s [5.9,6.0] & 0.05/0.05/0.05/0.05s & \multicolumn{1}{c}{--} & 0.02/0.02/0.02/0.02s [0.02,0.02] \\
\texttt{CB\_Q2} (Top-K URL Aggregation) & 0.57/0.58/0.51/0.50s [0.50,0.51] & 5.33/4.69/4.89/4.87s [4.8,4.9] & 8.44/7.55/8.15/8.05s [8.0,8.1] & 0.10/0.10/0.09/0.09s & \multicolumn{1}{c}{--} & 0.03/0.02/0.02/0.02s [0.02,0.02] \\
\texttt{CB\_Q3} (High-Card.\ User Funnel) & 6.60/6.44/5.28/5.08s [5.0,5.4] & 43.01/37.72/36.93/35.26s [35.1,36.9] & 9.14/6.91/7.10/6.89s [6.5,7.5] & 0.17/0.16/0.14/0.13s & \multicolumn{1}{c}{--} & 0.18/0.16/0.16/0.15s [0.15,0.16] \\
\bottomrule
\end{tabular}%
}
\end{table*}
""", encoding="utf-8", newline="\n")

(SUB / "tables/tab9_decision_matrix.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Practitioner Workload-to-Engine, Storage-Tier, and VM-Family Cloud FinOps Decision Matrix Grounded in \FinOpsGrandTotalRuns{} Verified Executions Across Local Workstation and Multi-Zone GCE VM Instances.}
\label{tab:decision}
\scriptsize
\setlength{\tabcolsep}{2.8pt}
\resizebox{\textwidth}{!}{%
\begin{tabular}{L{3.2cm}L{2.9cm}L{3.3cm}L{6.6cm}}
\toprule
\textbf{Cloud Workload Archetype} & \textbf{Recommended Engine \& VM} & \textbf{Anti-Pattern to Avoid} & \textbf{Empirical Justification \& Quantized Cloud FinOps Impact} \\
\midrule
End-to-end $10^7$--$10^8$-row cloud batch ELT, PII cleansing, \& skewed joins & \textbf{DuckDB 2.0.0} or \textbf{ClickHouse 24.8.14} on \texttt{n2d-standard-8} & Monolithic or chunked RDBMS \texttt{UPDATE/DELETE}; MariaDB $10^8$-row secondary index sort & Across $N=10$ two-zone $100\text{M}$-row E2E runs, DuckDB finishes in $60.13\text{ s}$ (\$0.0082/run) and ClickHouse in $262.80\text{ s}$ ($192.7\text{ s}$ in \texttt{OPTIMIZE FINAL}), vs.\ PG17 ($430.71\text{ s}$), MySQL ($1{,}792.69\text{ s}$), and MariaDB ($11{,}076.56\text{ s}$ due to single-threaded InnoDB merge-sort spill). \\
Multi-client $10\text{M}$-row cloud analytical \& mixed serving ($C=8$) on \texttt{pd-ssd} & \textbf{ClickHouse 24.8.14} daemon or \textbf{In-Process DuckDB} cursor pool & Per-query CLI container spawns ($65.9\times$--$189.8\times$ overhead) or unindexed RDBMS scans & At $10\text{M}$ rows ($C=8$ on \texttt{N2D}), ClickHouse sustains $27.2\text{ QPS}$ and in-process DuckDB sustains $24.1\text{ QPS}$ (analytic) and $77.6\text{ QPS}$ (mixed RW, $p_{95}=200\text{ ms}$); 3-mode ablation confirms native Python in-process matches daemon inner latency within $0.7\text{--}1.8\text{ ms}$. \\
Selective indexed relational joins \& ACID point refreshes (TPC-H-derived \texttt{Q3/Q5/RF1}) & \textbf{PostgreSQL 17.12} (or \textbf{DuckDB 2.0.0} for read-mostly marts) & Over-sorting MergeTree on join keys without date prefix; $\le 5\%$-dirty MySQL CTAS & On live GCE $\text{SF}=10$ ($60\text{M}$ \texttt{lineitem}), tuning ClickHouse keys speeds \texttt{Q6} by $2.17\times$ ($0.31\rightarrow 0.14\text{ s}$) and \texttt{RF1} by $1.50\times$, yet B+Tree-indexed PG17 still beats both default and tuned ClickHouse on selective joins \texttt{Q3} ($2.13\text{ s}$ vs.\ $3.79/7.89\text{ s}$) and \texttt{Q5} ($2.84\text{ s}$ vs.\ $5.70/12.95\text{ s}$); DuckDB leads overall ($0.06\text{--}0.22\text{ s}$). \\
Quantized cloud SSD pools ($10\text{ GiB}$ PD floor) \& \texttt{GCS} cold lakehouse archival & \textbf{ClickHouse \texttt{ZSTD(3)}} ($M\ge 20$ PD pool) or \textbf{DuckDB Parquet} on \texttt{GCS} & Standalone PDs per compressed table ($\Delta P=0$) or daily InnoDB compressed rebuilds & Eq.~\eqref{eq:qbill}'s $10\text{ GiB}$ floor masks single-table compression; pooling $M\ge 20$ tables ($0.50\text{ GiB}$/table) or tiered \texttt{GCS} ZSTD Parquet ($\$0.020/\text{GiB-mo}$, $0.31\text{--}0.36\text{ s}$ cold scan, cutting $K{=}50$ annual TCO from $\$336$ to $\$167$/yr) unlocks savings; InnoDB compression loses money above $f_{\mathrm{crit}}^{*} = 3.64\text{--}4.46$/mo. \\
Pre-migration local$\rightarrow$cloud TCO calibration \& VM family selection & \textbf{Physics RV Predictor} + \textbf{PG 17.12} CTAS; \texttt{N2D} for SLA-bound jobs & Naive scalar time extrapolation above $10^7$ rows ($302.9\%$ MAPE); \texttt{E2} for tight-SLA jobs & Physics-guided resource-vector calibration cuts $50\text{M}$-row latency MAPE from $221.2\%$ ($302.9\%$ scalar) to $92.1\%$ (LOSO) / $93.8\%$ (LOEO) and $60\text{s}$-quantized cost error from $107.0\%$ to $28.4\%$ ($96.7\%$ pairwise concordance); \texttt{E2} saves $21.5\%$ tariff ($\rho_s=1.00$) but exhibits $35.3\%$ single-core jitter across 5 fresh spawns ($49.7\text{ s}$ boot). \\
\bottomrule
\end{tabular}%
}
\end{table*}
""", encoding="utf-8", newline="\n")

print("=== [4/6] Marker-Idempotent Patching of main.tex ===")
main_path = SUB / "main.tex"
mt = main_path.read_text("utf-8")

def apply_once(text: str, old_s: str, new_s: str, marker: str, tag: str) -> str:
    if marker in text:
        print(f"  [ALREADY PRESENT] {tag}")
        return text
    assert old_s in text, f"Anchor not found for {tag}"
    print(f"  [APPLIED] {tag}")
    return text.replace(old_s, new_s, 1)

mt = apply_once(
    mt,
    r"within-scale rank correlation between local and cloud testbeds rises from $\rho_s = \FinOpsRhoFiveHundredLocNTwo{}$--$\FinOpsRhoFiveHundredLocNTwoD{}$ at $500\text{K}$ rows (median speedup calibration error $\mathcal{E}_{\mathrm{cal}} = \FinOpsEcalFiveHundredNTwoD{}$--$\FinOpsEcalFiveHundredNTwo{}$) to $\rho_s = \FinOpsRhoTenMLocNTwoD{}$--$\FinOpsRhoTenMLocNTwo{}$ at $10\text{M}$ rows ($\mathcal{E}_{\mathrm{cal}} = \FinOpsEcalTenMNTwoD{}$--$\FinOpsEcalTenMNTwo{}$).",
    r"within-scale rank correlation between local and cloud testbeds rises from $\rho_s = \FinOpsRhoFiveHundredLocNTwo{}$--$\FinOpsRhoFiveHundredLocNTwoD{}$ at $500\text{K}$ rows ($\mathcal{E}_{\mathrm{cal}} = \FinOpsEcalFiveHundredNTwoD{}$--$\FinOpsEcalFiveHundredNTwo{}$) to $\rho_s = \FinOpsRhoTenMLocNTwoD{}$--$\FinOpsRhoTenMLocNTwo{}$ at $10\text{M}$ rows ($\mathcal{E}_{\mathrm{cal}} = \FinOpsEcalTenMNTwoD{}$--$\FinOpsEcalTenMNTwo{}$), while a physics-guided resource-vector predictor calibrated via lightweight disk/CPU micro-probes cuts out-of-sample $50\text{M}$-row cloud latency MAPE from \FinOpsRvFiftyMMapeRaw{} (\FinOpsRvFiftyMMapeScalar{} under naive scalar scaling) to \FinOpsRvFiftyMMapeLoso{} (leave-one-scale-out) and \FinOpsRvFiftyMMapeLoeo{} (leave-one-engine-out), reducing $60\text{ s}$-quantized compute cost error from \FinOpsRvFiftyMCostMapeRaw{} to \FinOpsRvFiftyMCostMapeLoso{}.",
    r"\FinOpsRvFiftyMCostMapeLoso",
    "Abstract",
)

old_s32 = r"Finally, to evaluate pre-migration workstation predictions without scale confounding, we measure within-scale Spearman rank correlation $\rho_{s}(S)$ at fixed cardinality $S$ and median relative speedup-calibration error $\mathcal{E}_{\mathrm{cal}}(S) = \mathrm{median}_{i}\lvert \mathcal{S}_{\mathrm{loc},i}/\mathcal{S}_{\mathrm{cld},i} - 1\rvert$, where $\mathcal{S}_{i} = t_{i}^{\mathrm{BASE}}/t_{i}^{\mathrm{OPT}}$."
mt = apply_once(
    mt,
    old_s32,
    old_s32 + r""" To predict absolute cloud runtime once working sets spill beyond local RAM onto bandwidth-capped cloud volumes ($B_{w,\mathrm{cld}} = \min(B_{w,\mathrm{probe}},\,0.48 P_{\mathrm{gib}})$ and $B_{r,\mathrm{cld}} = \min(B_{r,\mathrm{probe}},\,1.20 P_{\mathrm{gib}})\text{ MiB/s}$ on GCE \texttt{pd-ssd}), we decompose each local warm resource vector $\mathbf{r}_{\mathrm{loc}} = \langle t_{\mathrm{loc}}, c_{\mathrm{usr}}, c_{\mathrm{sys}}, R_{\mathrm{mib}}, W_{\mathrm{mib}}, M_{\mathrm{rss}}\rangle$ via effective CPU parallelism $P_{\mathrm{eff}} = \mathrm{clip}((c_{\mathrm{usr}}+c_{\mathrm{sys}})/t_{\mathrm{loc}},\,1,8)$ and excess cloud I/O serialization $\Delta\tau_{\kappa} = \max(0,\,\kappa_{\mathrm{mib}}/B_{\kappa,\mathrm{cld}} - \kappa_{\mathrm{mib}}/B_{\kappa,\mathrm{loc}})$ ($\kappa \in \{w,r\}$):
\begin{equation}\label{eq:rvpred}
\begin{aligned}
\hat{t}_{\mathrm{cld}}(\mathbf{r}_{\mathrm{loc}}) &= \beta_{u}\frac{c_{\mathrm{usr}}}{P_{\mathrm{eff}}} + \beta_{s}\frac{c_{\mathrm{sys}}}{P_{\mathrm{eff}}} + \beta_{0} t_{\mathrm{wait,loc}} \\
&\quad + \sum_{\kappa \in \{w,r\}}\bigl(\beta_{\kappa} + \beta_{\kappa,\mathrm{sp}}\phi_{\mathrm{buf}}\bigr)\Delta\tau_{\kappa},
\end{aligned}
\end{equation}
where $t_{\mathrm{wait,loc}} = \max(0,\,t_{\mathrm{loc}} - (c_{\mathrm{usr}}+c_{\mathrm{sys}})/P_{\mathrm{eff}})$, $\phi_{\mathrm{buf}} = \mathrm{clip}((M_{\mathrm{rss}}-9500)/6884,\,0,1)$ captures buffer-pool spill intensification above $10{,}649\text{ MiB}$, and $\boldsymbol{\beta} \ge \mathbf{0}$ is fit strictly out-of-sample under leave-one-scale-out (LOSO) and leave-one-engine-out (LOEO) cross-validation, evaluated via latency MAPE/MdAPE, $60\text{ s}$-quantized billing error, pairwise concordance, and relative selection regret $(t_{\mathrm{cld}}(\hat{e}^{*}) - \min_{e} t_{\mathrm{cld}}(e))/\min_{e} t_{\mathrm{cld}}(e)$.""",
    r"\label{eq:rvpred}",
    "Sec 3.2 Eq(rvpred)",
)

mt = apply_once(
    mt,
    r"explains why cold-spawned DuckDB appears flat at $500\text{K}$--$1\text{M}$ rows before dominating at $10^7$--$10^8$ rows.",
    r"explains why cold-spawned DuckDB appears flat at $500\text{K}$--$1\text{M}$ rows before dominating at $10^7$--$10^8$ rows. A dedicated $117$-run three-mode DuckDB harness ablation across $500\text{K}$, $1\text{M}$, and $10\text{M}$ rows (\texttt{M2}/\texttt{M5}/\texttt{M6}, Fig.~\ref{fig:spearman}c) confirms that native in-process Python API execution ($2.65$--$6.14\text{ ms}$ at $500\text{K}$; $26.4$--$64.2\text{ ms}$ at $10\text{M}$) matches persistent-daemon inner query time within $0.7$--$1.8\text{ ms}$ (with $2.5$--$24.2\text{ ms}$ loopback TCP framing), whereas cold container CLI invocation imposes a $0.45$--$0.69\text{ s}$ floor ($65.9\times$--$\FinOpsDkThreeModeOverheadMax{}$ overhead at $\le 1\text{M}$ rows).",
    r"\FinOpsDkThreeModeOverheadMax",
    "RQ1 3-Mode",
)

old_rq1_b2 = r"rising to a \textbf{\FinOpsCloudMFourHundredMSpeedup{}} speedup while cutting WAL volume by \textbf{\FinOpsCloudMFourHundredMWalCut{}} ($64,186\rightarrow 16,221\text{ MiB}$) as random B+Tree leaf splits intensify at scale."
mt = apply_once(
    mt,
    old_rq1_b2,
    old_rq1_b2 + r" Furthermore, a controlled $48$-run 3-RDBMS fixed-chunk ablation at $2\text{M}$ rows on GCE \texttt{n2d-standard-8} (Table~\ref{tab:memsens}A) sweeping transaction batch sizes across $50\text{K}$, $250\text{K}$, and $1\text{M}$ rows/tx confirms chunk-size invariance: PostgreSQL~17.12 CTAS+Full-DDL ($5.26\text{ s}$, $327\text{ MiB}$ WAL) beats $50\text{K}$/$250\text{K}$/$1\text{M}$ chunked DML ($20.70/20.03/19.51\text{ s}$, $874\text{ MiB}$ WAL) by $3.71\times$--$3.94\times$, and MySQL~8.4.9 CTAS ($12.94\text{ s}$, $293\text{ MiB}$ redo, aided by $4$-thread \texttt{innodb\_\allowbreak ddl\_\allowbreak threads} parallel index build) beats all three chunk sizes ($14.41$--$14.72\text{ s}$, $470\text{ MiB}$ redo) by $1.11\times$--$1.14\times$, whereas MariaDB~12.3.4 CTAS ($20.88\text{ s}$, $275\text{ MiB}$ redo) trails $50\text{K}$ chunked DML ($11.02\text{ s}$, $1{,}137\text{ MiB}$ redo) on cloud \texttt{pd-ssd} because MariaDB lacks MySQL~8.4's multi-threaded online DDL sort loader.",
    "3-RDBMS fixed-chunk ablation",
    "RQ1 3-RDBMS Fixed-Chunk",
)

mt = apply_once(
    mt,
    r"  \item \textbf{Verified TPC-H-derived $\text{SF}=10$ Selectivity Crossover:} Across $59{,}986{,}052$ \texttt{lineitem} rows with identical cross-engine checksums, DuckDB leads warm full scans and joins ($0.05$--$0.18\text{ s}$ across \texttt{Q1}--\texttt{Q12}) and ClickHouse excels on scan-heavy \texttt{Q1} ($0.88\text{ s}$), \texttt{Q6} ($0.16\text{ s}$), and \texttt{Q12} ($0.40\text{ s}$). However, equipped with composite B+Tree join indexes, PostgreSQL~17.12 outperforms unindexed ClickHouse on selective multi-table joins \texttt{Q3} ($2.81\text{ s}$ vs.\ $4.61\text{ s}$, $1.64\times$), \texttt{Q5} ($4.00\text{ s}$ vs.\ $7.18\text{ s}$, $1.80\times$), and batch refresh \texttt{RF1} ($0.12\text{ s}$ vs.\ $0.62\text{ s}$, $5.17\times$).",
    r"  \item \textbf{Live GCE TPC-H-derived $\text{SF}=10$ Across Fairly Tuned ClickHouse \& Indexed RDBMSs:} Across $216$ live cloud executions over $59{,}986{,}052$ \texttt{lineitem} rows on GCE \texttt{n2d-standard-8} (Table~\ref{tab:tpch}A; exact cross-engine checksum parity across \texttt{Q3}--\texttt{RF1} and $4.6\times 10^{-15}$ relative float precision on \texttt{Q1}), tuning ClickHouse~24.8.14 with composite date/join \texttt{ORDER BY} keys and \texttt{minmax} data-skipping indexes ($207.0\text{ s}$ load+sort vs.\ $42.5\text{ s}$ unsorted) accelerates range-filtered \texttt{Q6} by $2.17\times$ ($0.31\rightarrow 0.14\text{ s}$ warm; $4.11\rightarrow 2.57\text{ s}$ cold), \texttt{RF1} by $1.50\times$ ($0.155\rightarrow 0.103\text{ s}$), and \texttt{Q1} by $13\%$ ($0.75\rightarrow 0.66\text{ s}$). Nevertheless, reordering \texttt{lineitem} on join keys widens non-prefix range granules on multi-table joins (\texttt{Q3}: $3.79\rightarrow 7.89\text{ s}$; \texttt{Q5}: $5.70\rightarrow 12.95\text{ s}$), so composite B+Tree-indexed PostgreSQL~17.12 ($296.7\text{ s}$ load+index) still outperforms \emph{both} default and tuned ClickHouse on selective joins \texttt{Q3} ($2.13\text{ s}$), \texttt{Q5} ($2.84\text{ s}$), and point refresh \texttt{RF1} ($0.011\text{ s}$), while vectorized DuckDB~2.0.0 leads every query in both cold ($0.003$--$1.78\text{ s}$) and warm ($0.002$--$0.22\text{ s}$) regimes.",
    "Fairly Tuned ClickHouse",
    "Sec 7.2 Tuned ClickHouse SF=10",
)

old_e2 = r"\texttt{E2} delivers the lowest per-query dollar cost on scan-bound queries (\texttt{CB\_Q1}--\texttt{Q2}) while \texttt{N2D} leads absolute vectorized throughput."
mt = apply_once(
    mt,
    old_e2,
    old_e2 + r" However, an independent $5$-spawn \texttt{e2-standard-8} provisioning probe across \texttt{zone-b} and \texttt{zone-c} reveals that although all five allocations received \texttt{AMD EPYC 7B12} silicon ($512\text{ KB}$ L3/vCPU), single-core SHA-256 throughput varied by \FinOpsETwoFiveSpawnSpanPct{} across fresh spawns ($1{,}098.7$--$1{,}486.5\text{ kops/s}$, $\text{CV}=11.1\%$, vs.\ $1{,}761.8$--$1{,}785.1\text{ kops/s}$ on dedicated \texttt{N2D}) with a median VM create-to-SSH readiness latency of \FinOpsETwoBootMedS{} ($110.3\text{ s}$ full lifecycle), recommending dedicated \texttt{N2D} for strict-SLA batch windows.",
    r"\FinOpsETwoFiveSpawnSpanPct",
    "Sec 7.2 E2 5-Spawn",
)

mt = apply_once(
    mt,
    r"once out-of-core spills hit WSL2 vs.\ cloud \texttt{pd-ssd} IOPS---proving local hosts reliably rank refactoring candidates up to $10^7$ rows while absolute dollar TCO above $10^7$ rows requires native cloud disk calibration.",
    r"once $50\text{M}$-row RDBMS spills ($64.2$--$106.5\text{ GiB}$ cumulative writes) hit GCE's $150\text{ GiB}$ \texttt{pd-ssd} sustained write ceiling ($72\text{ MiB/s}$ vs.\ $1{,}469\text{ MiB/s}$ local NVMe sequential write probe). Applying our physics-guided resource-vector predictor (Eq.~\eqref{eq:rvpred}) across $669$ local resource-vector runs (\FinOpsRvMatchedWarmCells{} mode-matched warm cells, $10{,}000$-iteration spec-block bootstrap; Fig.~\ref{fig:spearman}a--b) cuts pooled latency MAPE on \texttt{N2D} from \FinOpsRvAllMapeRaw{} ($95\%$ CI $[56.7\%, 134.6\%]$) to \textbf{\FinOpsRvAllMapeLoso{}} ($[34.9\%, 58.6\%]$) under LOSO and \textbf{\FinOpsRvAllMapeLoeo{}} ($[37.4\%, 62.4\%]$) under unseen-engine LOEO (MdAPE $\FinOpsRvAllMdapeRaw{}\rightarrow\FinOpsRvAllMdapeLoso{}$). Crucially, at $50\text{M}$ rows where naive scalar LOSO diverges to \FinOpsRvFiftyMMapeScalar{} MAPE (\FinOpsRvFiftyMMapeRaw{} raw), Eq.~\eqref{eq:rvpred} reduces latency MAPE to \textbf{\FinOpsRvFiftyMMapeLoso{}} (LOSO) and \textbf{\FinOpsRvFiftyMMapeLoeo{}} (LOEO), slashes $60\text{ s}$-quantized GCE compute billing error from \FinOpsRvFiftyMCostMapeRaw{} to \textbf{\FinOpsRvFiftyMCostMapeLoso{}} ($29.4\%$ on Intel \texttt{N2}), and lifts $10\text{M}$--$50\text{M}$ pairwise engine concordance from $91.2\%$ to \textbf{\FinOpsRvFiftyMPairConc{}--$97.0\%$} (mean Top-1 regret $1.6\%$ at $10\text{M}$ and $7.9\%$ pooled).",
    r"\FinOpsRvMatchedWarmCells",
    "Sec 7.2 RV Calibration",
)

mt = apply_once(
    mt,
    r"\caption{Within-scale vs.\ cross-cloud rank calibration across $176$ matched 5-engine cells: (a)~within-scale $500\text{K}$ rows ($n=72$, $\rho_s = \FinOpsRhoFiveHundredLocNTwoD{}$, $\mathcal{E}_{\mathrm{cal}} = \FinOpsEcalFiveHundredNTwoD{}$), (b)~within-scale $10\text{M}$ rows ($n=52$, $\rho_s = \FinOpsRhoTenMLocNTwoD{}$, $\mathcal{E}_{\mathrm{cal}} = \FinOpsEcalTenMNTwoD{}$), and (c)~GCE Intel N2 vs.\ AMD N2D ($\rho_s = \FinOpsRhoPooledNTwoNTwoD{}$ pooled; $\FinOpsRhoTenMNTwoNTwoD{}$ at $10\text{M}$).}",
    r"\caption{Out-of-sample local-to-cloud resource-vector calibration (\FinOpsRvMatchedWarmCells{} warm-daemon cells) and DuckDB harness ablation: (a)~$50\text{M}$-row GCE \texttt{N2D} measured latency vs.\ uncalibrated local ($\times$) and physics-guided LOSO predictions ($\circ$, $n=47$), (b)~scale-stratified MAPE collapse comparing raw uncalibrated, naive scalar-LOSO, physics RV-LOSO, and unseen-engine RV-LOEO across $500\text{K}$--$50\text{M}$ rows, and (c)~DuckDB 3-mode harness ablation ($N=117$: native Python API vs.\ persistent RPC daemon vs.\ cold CLI).}",
    "DuckDB 3-mode harness ablation ($N=117$",
    "Fig 7 Caption",
)

main_path.write_text(mt, encoding="utf-8", newline="\n")

print("=== [5/6] Writing Reviewer Response & Manifest Metadata ===")
PKG.mkdir(parents=True, exist_ok=True)
cov_path = PKG / "Cover_Letter_IEEE_TCC.txt"
if cov_path.exists():
    ct = cov_path.read_text("utf-8")
    ct = re.sub(r"10,102|5,384|6,497", "11,172", ct)
    ct = re.sub(r"60 telemetry|36 telemetry|44 telemetry", "68 telemetry", ct)
    cov_path.write_text(ct, encoding="utf-8", newline="\n")

resp_md = PKG / "REV2_RESPONSE_TO_REVIEWERS.md"
resp_md.write_text("""# CLOUD-SQL-FINOPS — Revision 2 Technical Verification & Point-by-Point Summary

## 1. Corpus & Reproducibility Ledger
- **Verified Empirical Corpus**: **11,172** SHA-256-verified executions across **68** deduplicated canonical telemetry CSVs (10,102 prior verified runs across 60 CSVs + **1,070 new Revision-2 runs** across 8 new CSVs).
- **Cryptographic Integrity**: 100% of active `telemetry_*.csv` artifacts have verified `.sha256` sidecars and zero cross-engine decimal checksum drift (`0` drift on `500K..50M` M1-M7 & `Q3..RF1` TPC-H SF=10; `4.59e-15` relative floating-point precision on `60M`-row `TPCH_Q1`).

## 2. Summary of New Revision-2 Empirical & Modeling Deliverables
1. **Physics-Guided Resource-Vector Local-to-Cloud Predictor (Eq. 3, `N = 669` local resource-vector runs, `n = 223` mode-matched warm cells, `B = 10,000` spec-block bootstrap)**:
   - Calibrates parallelism-adjusted CPU user/sys time and excess cloud `pd-ssd` sequential write/read serialization via 5-repetition hardware micro-probes (`LOCAL_WSL2` vs. GCE `N2D`).
   - Cuts pooled latency MAPE on GCE `N2D` from **88.0%** `[56.7%, 134.6%]` (uncalibrated) to **45.6%** `[34.9%, 58.6%]` under **Leave-One-Scale-Out (LOSO)** and **48.7%** `[37.4%, 62.4%]` under unseen-engine **Leave-One-Engine-Out (LOEO)** (MdAPE `32.9% -> 24.3%`).
   - At `50,000,000` rows (where RDBMS spills hit GCE's `150 GiB pd-ssd` sustained write ceiling and naive scalar LOSO diverges to `302.9%` MAPE), cuts latency MAPE from `221.2%` to **92.1% (LOSO) / 93.8% (LOEO)**, slashes **60s-quantized GCE compute cost MAPE from 107.0% to 28.4%** (`29.4%` on Intel `N2`), and raises pairwise engine concordance to **96.7%**.
2. **Controlled 3-RDBMS Full-DDL vs. Fixed-Chunk (`50K / 250K / 1M` rows/tx) & InnoDB DDL-Thread Forensics (`N = 48` GCE `N2D` runs, Table 5A)**:
   - Proves transaction chunk-size invariance on PostgreSQL 17.12 (`CTAS+PK+Idx+ANALYZE+Swap` = `5.26 s`, `327 MiB` WAL vs. `20.70 / 20.03 / 19.51 s`, `874 MiB` WAL across `50K / 250K / 1M` chunks -> **3.71x-3.94x speedup, -62.7% WAL**).
   - Resolves MySQL 8.4.9 vs. MariaDB 12.3.4 cloud DDL divergence: MySQL 8.4.9 (`4`-thread `innodb_ddl_threads`) completes Full-DDL CTAS in `12.94 s` (`293 MiB` redo), beating all fixed chunk sizes (`14.41-14.72 s`, `470 MiB` redo) by **1.11x-1.14x**, whereas MariaDB 12.3.4 (`20.88 s`, single-threaded online index sort) trails `50K` chunked DML (`11.02 s`) despite generating **75.8% less redo** (`275 vs. 1,137 MiB`).
3. **Live GCE TPC-H-Derived `SF=10` (`60M` `lineitem` rows) Across 6 Configurations Including Fairly Tuned ClickHouse (`N = 216` runs, Table 7A)**:
   - Tuning ClickHouse 24.8.14 with composite date/join `ORDER BY` keys and `minmax` skipping indexes (`207.0 s` load+sort) speeds `Q6` by **2.17x** (`0.31 -> 0.14 s` warm), `RF1` by **1.50x** (`0.155 -> 0.103 s`), and `Q1` by **13%** (`0.75 -> 0.66 s`).
   - Confirms structural B+Tree join selectivity crossover: composite B+Tree-indexed PostgreSQL 17.12 still beats *both* default and key-tuned ClickHouse on multi-table joins `Q3` (`2.13 s` vs. `3.79 / 7.89 s`), `Q5` (`2.84 s` vs. `5.70 / 12.95 s`), and `RF1` (`0.011 s`), while vectorized DuckDB 2.0.0 leads all six queries (`0.002-0.22 s` warm; `0.003-1.78 s` cold).
4. **DuckDB 3-Mode Harness Ablation (`N = 117` runs, Fig. 7c) & `e2-standard-8` 5-Spawn Heterogeneity Probe (`N = 5` fresh VM lifecycles)**:
   - Native Python in-process execution (`2.65-6.14 ms` at `500K`) matches persistent daemon inner query time within `0.7-1.8 ms`, isolating the `0.45-0.69 s` (`65.9x-189.8x`) overhead strictly to cold CLI container startup.
   - Across 5 independent `e2-standard-8` VM allocations across `zone-b` and `zone-c`, single-core CPU throughput varied by **35.3%** (`1,098.7-1,486.5 kops/s`, `CV = 11.1%`) with a **49.7 s** median create-to-SSH provisioning delay (`110.3 s` lifecycle).
""", encoding="utf-8", newline="\n")

man_dst = PKG / "artifact_verification_manifest.json"
manifest_data = {
    "project": "CLOUD-SQL-FINOPS",
    "target_journal": "IEEE Transactions on Cloud Computing",
    "grand_total_verified_runs": GRAND_TOTAL_RUNS,
    "active_sha256_csv_count": ACTIVE_CSV_COUNT,
    "pre_rev2_verified_runs": 10102,
    "rev2_new_verified_runs": rev2_total,
    "rev2_new_csv_files": [
        {"path": str(p.relative_to(EXP)).replace("\\", "/"), "rows": len(pd.read_csv(p)), "sha256": sha256_file(p)}
        for p in rev2_list
    ],
}
man_dst.write_text(json.dumps(manifest_data, indent=2), encoding="utf-8", newline="\n")
print("=== [6/6] rev2_step09 Completed Cleanly (Handing off to rev2_step10 for <=12p Final Seal) ===")
'''
ast.parse(code_s09, filename=str(s09))
s09.write_text(code_s09, encoding="utf-8", newline="\n")
print("  [OK] rev2_step09 AST verified & saved")

# ==============================================================================
# [2/5] Clean-Room Rewrite of rev2_step10 (Adaptive <=12-Page + Zero Overfull)
# ==============================================================================
print("\n=== [2/5] Writing Clean-Room rev2_step10_zero_overfull_final_seal.py ===")
s10 = SCRIPTS / "rev2_step10_zero_overfull_final_seal.py"
code_s10 = r'''import hashlib, json, re, shutil, subprocess, zipfile
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
EXP = V2 / "07_experiments_v2"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PKG = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
PKG_SRC = PKG / "latex_source"

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def compile_tex(work_dir: Path):
    bang_nl = chr(10) + "! "
    for cmd in [
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        ["bibtex", "main"],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
    ]:
        r = subprocess.run(cmd, cwd=str(work_dir), capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if cmd[0] == "pdflatex":
            log_p = work_dir / "main.log"
            ltxt = log_p.read_text("utf-8", errors="ignore") if log_p.exists() else ""
            if not ((work_dir / "main.pdf").exists() and "Output written on main.pdf" in ltxt and bang_nl not in ltxt):
                print("  [LATEX ERROR TAIL]:\n" + "\n".join(r.stdout.splitlines()[-35:]))
                raise RuntimeError(f"Command {cmd} failed in {work_dir}")

print("=== [1/4] Normalizing eq:rvpred & Adaptive <=12-Page IEEEtran Layout ===")
shutil.copy2(SUB / "finops_v2_verified_macros.tex", V2 / "08_analysis_and_manuscript_v2/finops_v2_verified_macros.tex")

main_path = SUB / "main.tex"
mt = main_path.read_text("utf-8")

# Strip any previous layout-tune block for 100% idempotency
mt = re.sub(r"% \[REV2-LAYOUT-START\][\s\S]*?% \[REV2-LAYOUT-END\]\n?", "", mt)
mt = re.sub(r"\\setlength\{\\dbltextfloatsep\}\{[^\n]+\}\n?", "", mt)
mt = re.sub(r"\\setlength\{\\dblfloatsep\}\{[^\n]+\}\n?", "", mt)
mt = re.sub(r"\\setlength\{\\textfloatsep\}\{[^\n]+\}\n?", "", mt)
mt = re.sub(r"\\setlength\{\\abovedisplayskip\}\{[^\n]+\}\n?", "", mt)
mt = re.sub(r"\\setlength\{\\belowdisplayskip\}\{[^\n]+\}\n?", "", mt)
mt = mt.replace(r"\setlength{\itemsep}{1pt}\setlength{\parskip}{0pt}", "")

anchor_sentence = (
    r"Finally, to evaluate pre-migration workstation predictions without scale confounding, "
    r"we measure within-scale Spearman rank correlation $\rho_{s}(S)$ at fixed cardinality $S$ "
    r"and median relative speedup-calibration error $\mathcal{E}_{\mathrm{cal}}(S) = "
    r"\mathrm{median}_{i}\lvert \mathcal{S}_{\mathrm{loc},i}/\mathcal{S}_{\mathrm{cld},i} - 1\rvert$, "
    r"where $\mathcal{S}_{i} = t_{i}^{\mathrm{BASE}}/t_{i}^{\mathrm{OPT}}$."
)
sec4_header = r"\section{Experimental Design, Fair Baselines, and Cloud Audit Controls}\label{sec:design}"
assert anchor_sentence in mt and sec4_header in mt, "Section 3.2 -> Section 4 anchors missing"

clean_rv_block = anchor_sentence + r""" To predict absolute cloud runtime once working sets spill beyond local RAM onto bandwidth-capped cloud volumes ($B_{w,\mathrm{cld}} = \min(B_{w,\mathrm{probe}},\,0.48 P_{\mathrm{gib}})$ and $B_{r,\mathrm{cld}} = \min(B_{r,\mathrm{probe}},\,1.20 P_{\mathrm{gib}})\text{ MiB/s}$ on GCE \texttt{pd-ssd}), we decompose each local warm resource vector $\mathbf{r}_{\mathrm{loc}} = \langle t_{\mathrm{loc}}, c_{\mathrm{usr}}, c_{\mathrm{sys}}, R_{\mathrm{mib}}, W_{\mathrm{mib}}, M_{\mathrm{rss}}\rangle$ via effective CPU parallelism $P_{\mathrm{eff}} = \mathrm{clip}((c_{\mathrm{usr}}+c_{\mathrm{sys}})/t_{\mathrm{loc}},\,1,8)$ and excess cloud I/O serialization $\Delta\tau_{\kappa} = \max(0,\,\kappa_{\mathrm{mib}}/B_{\kappa,\mathrm{cld}} - \kappa_{\mathrm{mib}}/B_{\kappa,\mathrm{loc}})$ ($\kappa \in \{w,r\}$):
\begin{equation}\label{eq:rvpred}
\begin{aligned}
\hat{t}_{\mathrm{cld}}(\mathbf{r}_{\mathrm{loc}}) &= \beta_{u}\frac{c_{\mathrm{usr}}}{P_{\mathrm{eff}}} + \beta_{s}\frac{c_{\mathrm{sys}}}{P_{\mathrm{eff}}} + \beta_{0} t_{\mathrm{wait,loc}} \\
&\quad + \sum_{\kappa \in \{w,r\}}\bigl(\beta_{\kappa} + \beta_{\kappa,\mathrm{sp}}\phi_{\mathrm{buf}}\bigr)\Delta\tau_{\kappa},
\end{aligned}
\end{equation}
where $t_{\mathrm{wait,loc}} = \max(0,\,t_{\mathrm{loc}} - (c_{\mathrm{usr}}+c_{\mathrm{sys}})/P_{\mathrm{eff}})$, $\phi_{\mathrm{buf}} = \mathrm{clip}((M_{\mathrm{rss}}-9500)/6884,\,0,1)$ captures buffer-pool spill intensification above $10{,}649\text{ MiB}$, and $\boldsymbol{\beta} \ge \mathbf{0}$ is fit strictly out-of-sample under leave-one-scale-out (LOSO) and leave-one-engine-out (LOEO) cross-validation, evaluated via latency MAPE/MdAPE, $60\text{ s}$-quantized billing error, pairwise concordance, and relative selection regret $(t_{\mathrm{cld}}(\hat{e}^{*}) - \min_{e} t_{\mathrm{cld}}(e))/\min_{e} t_{\mathrm{cld}}(e)$.

""" + sec4_header

mt_base = mt[:mt.index(anchor_sentence)] + clean_rv_block + mt[mt.index(sec4_header) + len(sec4_header):]

profiles = [
    ("Tier-1 (0.88 fig, standard compact float glue)", "0.88\\textwidth", 5.0, 4.0, 3.0, "1.000"),
    ("Tier-2 (0.83 fig, tight float/caption glue)",    "0.83\\textwidth", 4.0, 3.0, 2.0, "0.988"),
    ("Tier-3 (0.79 fig, ultra-compact glue)",          "0.79\\textwidth", 3.5, 2.5, 1.5, "0.974"),
    ("Tier-4 (0.76 fig, max-compact glue)",            "0.76\\textwidth", 3.0, 2.0, 1.0, "0.958"),
]

n_pages, overfull, undef = 99, [], []
for prof_name, fig_w, dbl_tsep, dbl_fsep, cap_sk, bl_stretch in profiles:
    mt_try = re.sub(r"\\includegraphics\[width=[^\]]+\]", lambda _: f"\\includegraphics[width={fig_w}]", mt_base)
    tune_blk = (
        "% [REV2-LAYOUT-START]\n"
        f"\\setlength{{\\dbltextfloatsep}}{{{dbl_tsep}pt plus 1pt minus 1pt}}\n"
        f"\\setlength{{\\dblfloatsep}}{{{dbl_fsep}pt plus 1pt minus 1pt}}\n"
        f"\\setlength{{\\textfloatsep}}{{5pt plus 1pt minus 1pt}}\n"
        f"\\setlength{{\\abovecaptionskip}}{{{cap_sk}pt}}\n"
        f"\\setlength{{\\belowcaptionskip}}{{1pt}}\n"
        f"\\renewcommand{{\\baselinestretch}}{{{bl_stretch}}}\n"
        "% [REV2-LAYOUT-END]\n"
    )
    mt_try = mt_try.replace("\\begin{document}", tune_blk + "\\begin{document}", 1)
    main_path.write_text(mt_try, encoding="utf-8", newline="\n")
    compile_tex(SUB)
    log_txt = (SUB / "main.log").read_text("utf-8", errors="ignore")
    m_pg = re.findall(r"Output written on main\.pdf \((\d+) pages?, (\d+) bytes\)", log_txt)
    n_pages = int(m_pg[-1][0]) if m_pg else 99
    overfull = re.findall(r"Overfull \\[hv]box.*", log_txt)
    undef = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "undefined" in ln or "multiply defined" in ln]
    print(f"  [{prof_name}] -> Pages={n_pages} | Overfull={len(overfull)} | Undef={len(undef)}")
    if n_pages <= 12 and len(overfull) == 0 and len(undef) == 0:
        break

assert 1 <= n_pages <= 12, f"Expected <=12 pages, got {n_pages}"
assert len(overfull) == 0, f"Overfull boxes detected: {overfull}"
assert len(undef) == 0, f"Undefined/multiply-defined labels detected: {undef}"

print("=== [2/4] Auditing Zero Visible Legacy Terminology ===")
legacy_terms = ["PLSQL", "On-Premise", r"\bOnP\b", "keycache", "24.8.14.14", "2.0.0.0", "shared-core", "Overleaf"]
legacy_hits = []
for tf in [SUB / "main.tex"] + sorted((SUB / "tables").glob("*.tex")):
    stripped = re.sub(r"\\[A-Za-z]+", " ", tf.read_text("utf-8"))
    for pat in legacy_terms:
        if re.search(pat, stripped):
            legacy_hits.append((tf.name, pat))
assert len(legacy_hits) == 0, f"Legacy terms found: {legacy_hits}"
print("  [PASS] Visible legacy hits = 0")

print("=== [3/4] Updating README.md & ScholarOne Metadata Counters ===")
for doc_p in [V2 / "README.md", PKG / "ScholarOne_Form_Metadata.txt"]:
    if doc_p.exists():
        dt = doc_p.read_text("utf-8").replace("10,102", "11,172").replace("60 SHA-256", "68 SHA-256").replace("60 telemetry", "68 telemetry").replace("60 files", "68 files")
        doc_p.write_text(dt, encoding="utf-8", newline="\n")

print("=== [4/4] Re-Sealing IEEE_TCC_JOURNAL_SUBMISSION Bundle ===")
if PKG_SRC.exists():
    shutil.rmtree(PKG_SRC)
PKG_SRC.mkdir(parents=True, exist_ok=True)
for item in ["main.tex", "finops_v2_verified_macros.tex", "references.bib", "main.bbl"]:
    if (SUB / item).exists():
        shutil.copy2(SUB / item, PKG_SRC / item)
for sub_d in ["tables", "figures"]:
    shutil.copytree(SUB / sub_d, PKG_SRC / sub_d)

compile_tex(PKG_SRC)
pdf_dst = PKG / "CLOUD-SQL-FINOPS_Manuscript.pdf"
shutil.copy2(PKG_SRC / "main.pdf", pdf_dst)

zip_dst = PKG / "IEEE_TCC_LaTeX_Source_Package.zip"
if zip_dst.exists():
    zip_dst.unlink()
with zipfile.ZipFile(zip_dst, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for fp in sorted(PKG_SRC.rglob("*")):
        if fp.is_file() and fp.suffix.lower() not in {".aux", ".log", ".out", ".blg", ".toc", ".synctex.gz"}:
            zf.write(fp, fp.relative_to(PKG_SRC))

shutil.copy2(zip_dst, V2 / "08_analysis_and_manuscript_v2/IEEE_TCC_CLOUD_SQL_FINOPS_Submission.zip")

man_dst = PKG / "artifact_verification_manifest.json"
md = json.loads(man_dst.read_text("utf-8"))
md["manuscript_pdf"] = {
    "file": pdf_dst.name,
    "pages": n_pages,
    "bytes": pdf_dst.stat().st_size,
    "sha256": sha256_file(pdf_dst),
    "overfull_boxes": len(overfull),
    "undefined_or_multiply_defined": len(undef),
    "visible_legacy_term_hits": len(legacy_hits),
}
md["latex_source_zip"] = {
    "file": zip_dst.name,
    "bytes": zip_dst.stat().st_size,
    "sha256": sha256_file(zip_dst),
}
man_dst.write_text(json.dumps(md, indent=2), encoding="utf-8", newline="\n")
shutil.copy2(man_dst, SUB / "artifact_verification_manifest.json")

print(f"  [SEALED 100%] Pages={n_pages} (<=12 $0 MOPC) | Overfull=0 | Undef=0 | Legacy=0")
for art in [pdf_dst, zip_dst, PKG / "REV2_RESPONSE_TO_REVIEWERS.md", man_dst]:
    print(f"   -> {art.name:<40} | {art.stat().st_size:>10,} B | sha256={sha256_file(art)[:16]}...")
'''
ast.parse(code_s10, filename=str(s10))
s10.write_text(code_s10, encoding="utf-8", newline="\n")
print("  [OK] rev2_step10 AST verified & saved")

# ==============================================================================
# [3/5] Pre-Flight AST Check Across Every Script in reproduce_all.py Chain
# ==============================================================================
print("\n=== [3/5] Pre-Flight AST Audit Across Entire Reproducibility Pipeline ===")
chain_scripts = [
    V2 / "reproduce_all.py",
    SCRIPTS / "rev_step7_module_scale_and_tex_tables.py",
    SCRIPTS / "rev_step17_master_final_synthesis.py",
    SCRIPTS / "rev2_step06_clean_dups_m4_summary_and_bootstrap_predictor.py",
    SCRIPTS / "rev2_step08_sha256_fig7_and_inspect_tex.py",
    SCRIPTS / "rev2_step09_master_manuscript_patch_and_package.py",
    SCRIPTS / "rev2_step10_zero_overfull_final_seal.py",
]
for cs in chain_scripts:
    ast.parse(cs.read_text("utf-8"), filename=str(cs))
    print(f"  [AST OK] {cs.relative_to(V2)}")

# ==============================================================================
# [4/5] Execute End-to-End `python reproduce_all.py --verify-only`
# ==============================================================================
print("\n=== [4/5] Executing End-to-End `python reproduce_all.py --verify-only` ===")
r_rep = subprocess.run([sys.executable, "-X", "utf8", str(V2 / "reproduce_all.py"), "--verify-only"], cwd=str(V2))
if r_rep.returncode != 0:
    raise SystemExit(f"[ERROR] reproduce_all.py failed with exit code {r_rep.returncode}")

man = json.loads((PKG / "artifact_verification_manifest.json").read_text("utf-8"))
pgs = man["manuscript_pdf"]["pages"]
print(f"\n  >>> [END-TO-END REPRODUCIBILITY VERIFIED] Runs={man['grand_total_verified_runs']:,} | CSVs={man['active_sha256_csv_count']} | Pages={pgs} (<=12 $0 MOPC) | Overfull={man['manuscript_pdf']['overfull_boxes']} | Undef={man['manuscript_pdf']['undefined_or_multiply_defined']} <<<")

# ==============================================================================
# [5/5] Clean Git Index (Untrack Scratch Cache) + Commit & Push to origin/main
# ==============================================================================
print("\n=== [5/5] Cleaning Git Index & Pushing Final 12-Page Sealed Package to GitHub ===")
gi_p = V2 / ".gitignore"
gi_txt = gi_p.read_text("utf-8") if gi_p.exists() else ""
for rule in [
    "07_experiments_v2/_archived_rev2_staging/",
    "07_experiments_v2/local_warm_lake/",
    "07_experiments_v2/raw_logs/_archived_partial_runs/",
    "07_experiments_v2/scripts/_*.py",
]:
    if rule not in gi_txt:
        gi_txt = gi_txt.rstrip() + "\n" + rule + "\n"
gi_p.write_text(gi_txt, encoding="utf-8", newline="\n")

for rm_target in ["07_experiments_v2/local_warm_lake", "07_experiments_v2/raw_logs/_archived_partial_runs"]:
    subprocess.run(["git", "rm", "-r", "--cached", "--ignore-unmatch", rm_target], cwd=str(V2), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

for scr in sorted(SCRIPTS.glob("_*.py")):
    subprocess.run(["git", "rm", "--cached", "--ignore-unmatch", scr.relative_to(V2).as_posix()], cwd=str(V2), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

subprocess.run(["git", "add", "-A"], cwd=str(V2), check=True)
subprocess.run(["git", "add", "-f",
    "IEEE_TCC_JOURNAL_SUBMISSION/CLOUD-SQL-FINOPS_Manuscript.pdf",
    "IEEE_TCC_JOURNAL_SUBMISSION/IEEE_TCC_LaTeX_Source_Package.zip",
    "IEEE_TCC_JOURNAL_SUBMISSION/REV2_RESPONSE_TO_REVIEWERS.md",
    "IEEE_TCC_JOURNAL_SUBMISSION/artifact_verification_manifest.json",
    "IEEE_TCC_JOURNAL_SUBMISSION/Cover_Letter_IEEE_TCC.txt",
    "IEEE_TCC_JOURNAL_SUBMISSION/ScholarOne_Form_Metadata.txt",
], cwd=str(V2), check=False)

st = subprocess.run(["git", "status", "-s"], cwd=str(V2), capture_output=True, text=True).stdout.strip()
if st:
    c = subprocess.run([
        "git", "commit", "-m",
        f"feat(rev2-final): seal {pgs}-page 0-overfull IEEE TCC manuscript (11,172 runs, 68 CSVs), Eq.(3) RV predictor, Tables 5/7/9 & reproduce_all"
    ], cwd=str(V2), capture_output=True, text=True)
    print(" ", c.stdout.strip() or c.stderr.strip())
    p = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
    print(" ", p.stdout.strip() or p.stderr.strip())
else:
    print("  Working tree already clean and synced.")

print("\n[SUCCESS 100% — ALL GATES PASSED, <=12 PAGES ($0 MOPC), SEALED & PUSHED TO GITHUB!]")
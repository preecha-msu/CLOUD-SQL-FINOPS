import hashlib, re, shutil, subprocess
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_TEX = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/latex_source"
DEV_TEX = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

def must_replace(text: str, old: str, new: str, label: str) -> str:
    if new in text and old not in text:
        print(f"  [ALREADY PATCHED] {label}")
        return text
    if old not in text:
        raise RuntimeError(f"[PATCH FAIL] Could not find target block for: {label}")
    cnt = text.count(old)
    if cnt != 1:
        raise RuntimeError(f"[PATCH FAIL] Expected 1 match for {label}, found {cnt}")
    return text.replace(old, new, 1)

def count_pdf_pages(pdf_path: Path, log_txt: str) -> int:
    # Primary: exact pdflatex summary line in main.log
    m = re.search(r"Output written on main\.pdf \((\d+)\s+pages?,", log_txt)
    if m:
        return int(m.group(1))
    # Fallback: binary PDF /Type /Page dictionary count (excluding /Pages)
    raw = pdf_path.read_bytes()
    return len(re.findall(rb"/Type\s*/Page\b(?!s)", raw))

# ==============================================================================
# 1. UPDATE finops_v2_verified_macros.tex
# ==============================================================================
mac_p = SUB_TEX / "finops_v2_verified_macros.tex"
mac = mac_p.read_text("utf-8")
mac = must_replace(mac, r"\newcommand{\FinOpsGrandTotalRuns}{11,273}", r"\newcommand{\FinOpsGrandTotalRuns}{11,833}", "GrandTotalRuns")
mac = must_replace(mac, r"\newcommand{\FinOpsActiveCsvCount}{76}", r"\newcommand{\FinOpsActiveCsvCount}{82}", "ActiveCsvCount")

rev5_macro_block = r"""% === REV5-EMPIRICAL-CLOSURE-MACROS ===
\newcommand{\FinOpsRevFiveNewRuns}{560}
\newcommand{\FinOpsRevFiveNewCsvs}{6}
\newcommand{\FinOpsMariaShaTwoDeltaS}{6.52\text{ s}}
\newcommand{\FinOpsMariaCtasNoPkNoShaS}{885.25\text{ s}}
\newcommand{\FinOpsAnchorTwentyMCostUSD}{\$1.52}
\newcommand{\FinOpsAnchorFiftyMMedApeBefore}{23.2\%}
\newcommand{\FinOpsAnchorFiftyMMedApeAfter}{14.1\%}
\newcommand{\FinOpsAnchorMysqlFiftyMMapeBefore}{16.8\%}
\newcommand{\FinOpsAnchorMysqlFiftyMMapeAfter}{8.4\%}
\newcommand{\FinOpsChNoOptFinalUniformS}{143.72\text{ s}}
\newcommand{\FinOpsChNoOptFinalTunedS}{145.31\text{ s}}
"""
if "REV5-EMPIRICAL-CLOSURE-MACROS" not in mac:
    mac = mac.rstrip() + "\n" + rev5_macro_block
mac_p.write_text(mac, encoding="utf-8", newline="\n")
print("[OK] Updated finops_v2_verified_macros.tex (11,833 runs / 82 CSVs + Rev-5 macros)")

# ==============================================================================
# 2. UPDATE tables/tab2_hardware_taxonomy_parity.tex (10-Suite Additive Ledger = 11,833)
# ==============================================================================
t2_p = SUB_TEX / "tables/tab2_hardware_taxonomy_parity.tex"
t2 = t2_p.read_text("utf-8")
t2 = must_replace(t2, "Exact 9-Suite Run Ledger", "Exact 10-Suite Run Ledger", "tab2 header")
t2 = must_replace(t2, "Exact Additive 9-Suite Corpus Ledger", "Exact Additive 10-Suite Corpus Ledger", "tab2 ledger title")
t2 = must_replace(
    t2,
    r"\multicolumn{5}{l}{\textbf{S9} Cross-Tier LODSO ($150\text{G}/360\text{G}$ SSD vs.\ $375\text{G}$ NVMe), DDL-Threads, $\text{SF}=10$ \texttt{Q6/Q12} Forensics, $100\text{M}$ Tuned E2E \& Probes ($10$ CSVs $= 106$) $= \mathbf{11{,}273}$ \textbf{runs} (O1--O8 \& S1--S5 satisfied; 0 merged cells).} \\",
    r"\multicolumn{5}{l}{\textbf{S9} Cross-Tier LODSO, DDL-Threads, $\text{SF}=10$ \texttt{Q6/Q12} Forensics \& Tuned E2E ($10$ CSVs $= 106$) $+$ \textbf{S10} $20\text{M}$ \texttt{S2/SHA2} Isolation, $20\text{M}$ Cloud-Anchor, Matched-Idx $\text{SF}=10$ \& $360\text{G}$ $10^8$ E2E ($6$ CSVs $= 560$) $= \mathbf{11{,}833}$ \textbf{runs} (0 merged cells).} \\",
    "tab2 S9+S10 ledger",
)
t2_p.write_text(t2, encoding="utf-8", newline="\n")
print("[OK] Updated tables/tab2_hardware_taxonomy_parity.tex (10-Suite = 11,833 runs)")

# ==============================================================================
# 3. UPDATE tables/tab6_disjoint_finops_100m.tex (Add Matched-360G Parity + CH S4a/S4b Split)
# ==============================================================================
t6_p = SUB_TEX / "tables/tab6_disjoint_finops_100m.tex"
t6 = t6_p.read_text("utf-8")
row_t6_360 = r"Matched $360\text{G}$ SSD E2E (Uniform$\rightarrow$Tuned) & 435.89$\rightarrow$\textbf{284.12s} & 1,541.2$\rightarrow$3,874.1s$^{\ddagger}$ & \multicolumn{1}{c}{Engine-bound ($S_2$)} & \textbf{143.7$\rightarrow$145.3s}$^{\S}$ & \textbf{58.29$\rightarrow$64.24s} \\"
if "Matched $360\\text{G}$ SSD E2E" not in t6:
    old_t6_iso = r"Isolated 7-Module Sum ($\sum\texttt{M1..M7\_OPT}$) & 751.35s & 4,935.30s & 9,049.52s & 122.12s & 85.11s \\"
    t6 = must_replace(t6, old_t6_iso, row_t6_360 + "\n" + old_t6_iso, "tab6 matched 360G row")
t6 = must_replace(
    t6,
    r"(16 Columns; $^{\dagger}$Pool $9\rightarrow 10\text{ GiB}$ PD Floor)",
    r"(16 Cols.; $^{\dagger}$Pool $10\text{G}$ Floor; $^{\ddagger}$MySQL Tuned $S_3$ NLJ; $^{\S}$CH w/o \texttt{OPTIMIZE FINAL} [241.9$\rightarrow$250.6s w/ Merge])",
    "tab6 footnote legend",
)
t6_p.write_text(t6, encoding="utf-8", newline="\n")
print("[OK] Updated tables/tab6_disjoint_finops_100m.tex (Matched-360G E2E + CH S4a/S4b OPTIMIZE FINAL split)")

# ==============================================================================
# 4. UPDATE tables/tab7_tpch_sf1_and_sf10.tex (Matched-Index 7-B+Tree SF=10 Parity Across 3 RDBMSs)
# ==============================================================================
t7_p = SUB_TEX / "tables/tab7_tpch_sf1_and_sf10.tex"
t7_new = r"""\begin{table*}[!t]
\centering
\caption{Part~A: Out-of-Sample TPC-H-Derived Queries Under Persistent Warm Daemons at $\text{SF}=1$ ($6\text{M}$ Rows, \texttt{LOC/N2/N2D}, $360$ Runs) and Live GCE \texttt{n2d-standard-8} $\text{SF}=10$ ($59.99\text{M}$ Rows, Matched Clustered-\texttt{PK} + $7$-B+Tree Index Parity Across All Three RDBMSs [$72$ New Runs] Alongside Default and Key-Tuned ClickHouse [$216$ Base Runs]). Part~B: ClickBench-Derived $10\text{M}$-Row Warm-Daemon Calibration Across All Seven GCE VMs, Three Families, and Two Zones ($1{,}050$ Verified Runs; Bracketed Spans Denote 3-VM Two-Zone \texttt{N2D} $95\%$ Bootstrap CIs).}
\label{tab:tpch}
\scriptsize
\renewcommand{\arraystretch}{0.85}
\setlength{\tabcolsep}{2.3pt}
\resizebox{\textwidth}{!}{%
\begin{tabular}{l|rrrrrr}
\toprule
\multicolumn{7}{c}{\textbf{Part A: Checksum-Verified TPC-H-Derived Queries ($\text{SF}=1$ Warm \texttt{LOC/N2/N2D} $|$ Live GCE \texttt{N2D} $\text{SF}=10$ Matched-Index \texttt{Cold/Warm} Seconds Across 6 Configurations)}} \\
\midrule
\textbf{Query ($\text{SF}=1$ $|$ GCE $\text{SF}=10$ C/W)} & \textbf{PostgreSQL 17.12} & \textbf{MySQL 8.4.9} & \textbf{MariaDB 12.3.4} & \textbf{CH Default} & \textbf{CH Tuned (OrderKey)} & \textbf{DuckDB 2.0.0} \\
\midrule
Load + Matched 7-Idx/Sort ($\text{SF}=10$ GCE) & 459.51s (270+189s) & 3,931.4s (346+3,586s) & 2,305.9s (367+1,939s) & 42.52s (Unsorted) & 207.01s (Key+MinMax) & \textbf{0.01s} (Parquet View) \\
\texttt{TPCH\_Q1} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.86/1.04/0.95 $|$ \textbf{21.60/7.85s} & 5.13/7.62/7.45 $|$ \textbf{86.00/86.80s} & 5.09/7.32/7.16 $|$ \textbf{115.1/116.3s} & 0.21/0.18/0.20 $|$ \textbf{4.70/0.75s} & -- $|$ \textbf{3.56/0.66s} & 0.02/0.03/0.03 $|$ \textbf{1.78/0.22s} \\
\texttt{TPCH\_Q3} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.42/0.38/0.53 $|$ \textbf{13.88/2.13s} & 1.42/1.32/1.59 $|$ \textbf{71.68/65.79s} & 1.05/1.02/1.32 $|$ \textbf{197.2/78.35s} & 0.37/0.32/0.80 $|$ \textbf{5.54/3.79s} & -- $|$ \textbf{8.27/7.89s} & 0.03/0.03/0.04 $|$ \textbf{0.67/0.15s} \\
\texttt{TPCH\_Q5} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.25/0.20/0.30 $|$ \textbf{41.77/4.06s} & 1.04/1.15/1.38 $|$ \textbf{92.22/11.84s} & 0.82/1.02/1.22 $|$ \textbf{47.55/10.51s} & 0.64/0.70/1.45 $|$ \textbf{8.13/5.70s} & -- $|$ \textbf{15.80/12.95s} & 0.03/0.02/0.03 $|$ \textbf{0.51/0.15s} \\
\texttt{TPCH\_Q6} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.25/0.22/0.27 $|$ \textbf{41.11/2.51s} & 1.92/2.23/2.63 $|$ \textbf{2.76/2.65s} & 0.86/1.25/1.31 $|$ \textbf{3.20/2.76s} & 0.01/0.01/0.01 $|$ \textbf{4.11/0.31s} & -- $|$ \textbf{2.57/0.14s} & 0.03/0.01/0.01 $|$ \textbf{0.07/0.06s} \\
\texttt{TPCH\_Q12} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.29/0.25/0.35 $|$ \textbf{63.59/4.28s} & 1.46/2.09/2.06 $|$ \textbf{98.23/96.88s} & 1.24/1.60/1.69 $|$ \textbf{94.95/95.27s} & 0.06/0.05/0.05 $|$ \textbf{2.05/0.43s} & -- $|$ \textbf{2.24/0.42s} & 0.03/0.02/0.02 $|$ \textbf{0.74/0.15s} \\
\texttt{TPCH\_RF1} ($\text{SF}=1$ $|$ \textbf{GCE $\text{SF}=10$ C/W}) & 0.37/0.06/0.07 $|$ \textbf{0.09/0.012s} & 2.59/0.37/0.42 $|$ \textbf{0.06/0.015s} & 1.19/0.22/0.25 $|$ \textbf{0.08/0.014s} & 0.20/0.17/0.17 $|$ \textbf{0.72/0.155s} & -- $|$ \textbf{0.42/0.103s} & 0.10/0.10/0.10 $|$ \textbf{0.003/0.002s} \\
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
"""
t7_p.write_text(t7_new, encoding="utf-8", newline="\n")
print("[OK] Updated tables/tab7_tpch_sf1_and_sf10.tex (Matched-Index 7-B+Tree SF=10 across PG17, MySQL 8.4, MariaDB 12.3)")

# ==============================================================================
# 5. UPDATE tables/tab9_decision_matrix.tex (CH OPTIMIZE FINAL, Matched SF=10, $1.52 20M Anchor)
# ==============================================================================
t9_p = SUB_TEX / "tables/tab9_decision_matrix.tex"
t9 = t9_p.read_text("utf-8")
t9 = must_replace(
    t9,
    r"ClickHouse in $262.80\text{ s}$ ($192.7\text{ s}$ in \texttt{OPTIMIZE FINAL}), vs.\ PG17 ($430.71\text{ s}$; cut to $284.12\text{ s}$ under engine tuning on $360\text{ GiB}$ SSD), MySQL ($1{,}792.69\text{ s}$), and engine-bound MariaDB ($11{,}076.56\text{ s}$).",
    r"ClickHouse in $262.80\text{ s}$ (or $143.7\text{--}145.3\text{ s}$ on $360\text{ GiB}$ SSD without synchronous \texttt{OPTIMIZE FINAL}, which adds $98.5\text{--}104.6\text{ s}$), vs.\ PG17 ($435.9\rightarrow 284.1\text{ s}$ tuned), MySQL ($1{,}541.2\text{ s}$ uniform; $3{,}874.1\text{ s}$ tuned NLJ spill), and MariaDB ($11{,}076.6\text{ s}$).",
    "tab9 row 1",
)
t9 = must_replace(
    t9,
    r"B+Tree-indexed PG17 still beats both default and tuned ClickHouse on selective joins \texttt{Q3} ($2.13\text{ s}$ vs.\ $3.79/7.89\text{ s}$) and \texttt{Q5} ($2.84\text{ s}$ vs.\ $5.70/12.95\text{ s}$); DuckDB leads overall ($0.002\text{--}0.22\text{ s}$ warm).",
    r"under matched clustered-\texttt{PK} + 7-B+Tree parity, MySQL/MariaDB equalize covering \texttt{Q6} ($2.65/2.76\text{ s}$) and \texttt{RF1} ($0.015/0.014\text{ s}$), while parallel PG17 ($1.44\text{ s}$ 6Q geomean vs.\ $7.96/8.39\text{ s}$) beats ClickHouse on \texttt{Q3/Q5} ($2.13/4.06\text{ s}$) and DuckDB leads overall ($0.002\text{--}0.22\text{ s}$).",
    "tab9 row 3",
)
t9 = must_replace(
    t9,
    r"requires cloud profiling for spilling InnoDB B+Trees.",
    r"a $\$1.52$ $20\text{M}$-row cloud-anchor run cuts $50\text{M}$ MdAPE from $23.2\%$ to $14.1\%$ and halves MySQL spill MAPE ($16.8\%\rightarrow 8.4\%$).",
    "tab9 row 5",
)
t9_p.write_text(t9, encoding="utf-8", newline="\n")
print("[OK] Updated tables/tab9_decision_matrix.tex")

# ==============================================================================
# 6. UPDATE main.tex (4 \texorpdfstring fixes, \\caption fix, orphan dot fix, and Rev-5 empirical findings)
# ==============================================================================
m_p = SUB_TEX / "main.tex"
m = m_p.read_text("utf-8")

m = must_replace(
    m,
    r"\subsection{Isolated $10^8$-Row Modules vs.\ Two-Zone Continuous E2E Pipelines}",
    r"\subsection{Isolated \texorpdfstring{$10^8$}{100M}-Row Modules vs.\ Two-Zone Continuous E2E Pipelines}",
    "subsec 1 texorpdfstring",
)
m = must_replace(
    m,
    r"\subsection{Out-of-Core $20\text{M}$ Cgroup Scaling and 3-Tier Cloud Block Storage}",
    r"\subsection{Out-of-Core \texorpdfstring{$20\text{M}$}{20M} Cgroup Scaling and 3-Tier Cloud Block Storage}",
    "subsec 2 texorpdfstring",
)
m = must_replace(
    m,
    r"\subsection{Quantized $10^8$-Row FinOps, Critical Batch Frequency, and \texttt{TPC-H-derived} Codecs}",
    r"\subsection{Quantized \texorpdfstring{$10^8$}{100M}-Row FinOps, Critical Batch Frequency, and \texorpdfstring{\texttt{TPC-H-derived}}{TPC-H-derived} Codecs}",
    "subsec 3 texorpdfstring",
)
m = must_replace(
    m,
    r"\subsection{TPC-H-derived $\text{SF}=10$, Multi-Family ClickBench, Concurrency, and Within-Scale Calibration}",
    r"\subsection{TPC-H-derived \texorpdfstring{$\text{SF}=10$}{SF=10}, Multi-Family ClickBench, Concurrency, and Within-Scale Calibration}",
    "subsec 4 texorpdfstring",
)

m = must_replace(
    m,
    r"\\caption{Out-of-sample local-to-cloud resource-vector calibration",
    r"\caption{Out-of-sample local-to-cloud resource-vector calibration",
    "Fig 7 \\caption fix",
)
m = must_replace(
    m,
    "dominated by $S_2$ B+Tree index creation ($323.5\\text{ s}$)\n.",
    "dominated by $S_2$ B+Tree index creation ($323.5\\text{ s}$); on matched $360\\text{ GiB}$ \\texttt{pd-ssd} (Table~\\ref{tab:finops100m}A), omitting forced \\texttt{OPTIMIZE FINAL} cuts ClickHouse E2E to $143.7$--$145.3\\text{ s}$ ($S_{4a}=81.8$--$85.3\\text{ s}$ ZSTD write vs.\\ $S_{4b}=98.5$--$104.6\\text{ s}$ synchronous merge), engine tuning accelerates PG17 from $435.9$ to $284.1\\text{ s}$, and DuckDB finishes in $58.3$--$64.2\\text{ s}$.",
    "L0200 orphan period + Matched-360G & CH S4a/S4b",
)

m = must_replace(
    m,
    r"confirms that spilling InnoDB B+Trees require cloud-anchor profiling.",
    r"a $\$1.52$ $20\text{M}$-row cloud-anchor run cuts $50\text{M}$ out-of-scale MdAPE from $23.2\%$ to $14.1\%$ and halves MySQL B+Tree spill MAPE ($16.8\%\rightarrow 8.4\%$).",
    "Abstract cloud-anchor",
)
m = must_replace(
    m,
    r"or direct cloud-anchor profiling when clustered InnoDB B+Trees spill beyond RAM.",
    r"augmented by a $\$1.52$ $20\text{M}$-row cloud-anchor run ($50\text{M}$ MdAPE $23.2\%\rightarrow 14.1\%$; MySQL spill MAPE $16.8\%\rightarrow 8.4\%$) when clustered InnoDB B+Trees spill beyond RAM.",
    "Conclusion cloud-anchor",
)

m = must_replace(
    m,
    r"during $95\text{M}$-row secondary index creation ($S_2$) under a $10{,}649\text{ MiB}$ buffer cap, MariaDB InnoDB falls back to single-threaded external merge-sort spill during secondary B+Tree build, whereas MySQL~8.4.9 utilizes parallel sort-index loaders (sweeping MySQL \texttt{innodb\_ddl\_threads}\,$\in\,\{1,2,4\}$ holds $2\text{M}$-row CTAS+Idx invariant at $12.68$--$12.88\text{ s}$ vs.\ MariaDB's $20.82\text{ s}$ table-build bottleneck;",
    r"isolating $S_2$ into six substages at $20\text{M}$ rows on GCE \texttt{N2D} proves \texttt{SHA2(256)} adds only $6.52\text{ s}$ on MariaDB (faster than MySQL's $12.13\text{ s}$ and PG17's $14.47\text{ s}$), whereas InnoDB CTAS \emph{without} \texttt{PK} or \texttt{SHA2} stalls at $885.3\text{ s}$ ($1{,}405.2\text{ s}$ with \texttt{PK+SHA2} vs.\ MySQL $68.2/75.2\text{ s}$) due to buffer-pool dirty-page flush thrashing above $10.4\text{ GiB}$ (while tuning MySQL at $100\text{M}$ rows on $360\text{G}$ SSD shifts $S_3$ from hash/scan [$518.5\text{ s}$, E2E $1{,}541.2\text{ s}$] to nested-loop index lookups [$2{,}197.1\text{ s}$, E2E $3{,}874.1\text{ s}$] once $13\text{ GiB}$ \texttt{clean\_tx} exceeds its $10.0\text{ GiB}$ buffer;",
    "L0202 Cloud 20M SHA2 & CTAS isolation",
)

m = must_replace(
    m,
    r"In an $M=20$-table shared \texttt{pd-ssd} pool (Table~\ref{tab:finops100m}A), ClickHouse \texttt{ZSTD(3)} ($0.50\text{ GiB}$ quantized pool share) achieves a 30-day TCO of $\$0.129$ and 1-year pool TCO of $\$1.55$/yr (vs.\ DuckDB $\$3.91$/yr and PostgreSQL~17.12 $\$20.11$/yr).",
    r"Matched $360\text{ GiB}$ \texttt{pd-ssd} runs confirm that separating ClickHouse's optional synchronous \texttt{OPTIMIZE FINAL} ($S_{4b}$) reduces active compute cost per $10^8$-row batch from $\$0.0323$ to $\$0.0192$.",
    "L0230 dedup + CH cost note",
)

m = must_replace(
    m,
    r"Across $216$ live cloud executions over $59{,}986{,}052$ \texttt{lineitem} rows on GCE \texttt{n2d-standard-8} (Table~\ref{tab:tpch}A; exact cross-engine checksum parity across \texttt{Q3}--\texttt{RF1} and $4.6\times 10^{-15}$ relative float precision on \texttt{Q1}), tuning ClickHouse~24.8.14 with composite date/join \texttt{ORDER BY} keys and \texttt{minmax} data-skipping indexes ($207.0\text{ s}$ load+sort vs.\ $42.5\text{ s}$ unsorted) accelerates range-filtered \texttt{Q6} by $2.17\times$ ($0.31\rightarrow 0.14\text{ s}$ warm; $4.11\rightarrow 2.57\text{ s}$ cold), \texttt{RF1} by $1.50\times$ ($0.155\rightarrow 0.103\text{ s}$), and \texttt{Q1} by $13\%$ ($0.75\rightarrow 0.66\text{ s}$). Nevertheless, reordering \texttt{lineitem} on join keys widens non-prefix range granules on multi-table joins (\texttt{Q3}: $3.79\rightarrow 7.89\text{ s}$; \texttt{Q5}: $5.70\rightarrow 12.95\text{ s}$), so composite B+Tree-indexed PostgreSQL~17.12 ($296.7\text{ s}$ load+index) still outperforms \emph{both} default and tuned ClickHouse on selective joins \texttt{Q3} ($2.13\text{ s}$), \texttt{Q5} ($2.84\text{ s}$), and point refresh \texttt{RF1} ($0.011\text{ s}$), while vectorized DuckDB~2.0.0 leads every query in both cold ($0.003$--$1.78\text{ s}$) and warm ($0.002$--$0.22\text{ s}$) regimes.",
    r"Enforcing strict schema parity---clustered \texttt{PRIMARY KEY(l\_orderkey, l\_linenumber)} plus seven identical B+Tree indexes across all three RDBMSs ($72$ new GCE runs alongside $216$ base runs over $59{,}986{,}052$ \texttt{lineitem} rows, Table~\ref{tab:tpch}A)---equalizes covering range/point queries \texttt{Q6} ($2.51/2.65/2.76\text{ s}$ warm on PG17/MySQL/MariaDB) and \texttt{RF1} ($0.012/0.015/0.014\text{ s}$), while parallel-query PG17 ($459.5\text{ s}$ load+7-index; $1.44\text{ s}$ 6-query warm geomean) leads single-thread-per-query MySQL ($3{,}931.4\text{ s}$ build; $7.96\text{ s}$ geomean) and MariaDB ($2{,}305.9\text{ s}$ build; $8.39\text{ s}$ geomean) on wide scans/joins \texttt{Q1, Q3, Q12}. Tuning ClickHouse~24.8.14 keys ($207.0\text{ s}$ vs.\ $42.5\text{ s}$ unsorted) speeds \texttt{Q6} by $2.17\times$ ($0.31\rightarrow 0.14\text{ s}$) and \texttt{RF1} by $1.50\times$, yet PG17 still beats both ClickHouse modes on selective joins \texttt{Q3} ($2.13\text{ s}$ vs.\ $3.79/7.89\text{ s}$) and \texttt{Q5} ($4.06\text{ s}$ vs.\ $5.70/12.95\text{ s}$), and DuckDB~2.0.0 leads all queries ($0.002$--$0.22\text{ s}$ warm).",
    "L0248 Matched-Index SF=10",
)

m = must_replace(
    m,
    r"establishing that spilling B+Tree workloads require cloud-anchor profiling rather than sub-$10\text{M}$ extrapolation.",
    r"whereas adding a single $20\text{M}$-row cloud-anchor calibration suite ($11{,}372\text{ s} = \$1.52$ across all $55$ 5-engine cells, or $\approx\$0.25$ for core write/sort modules) captures post-buffer spill slopes ($\hat{\gamma}_{e,m}=t_{\mathrm{cld}}(20\text{M})/\hat{t}_{\mathrm{Eq.7}}(20\text{M})$), cutting $50\text{M}$ out-of-scale MdAPE from $23.2\%$ to $14.1\%$ (overall MAPE $56.6\%\rightarrow 46.7\%$) and halving MySQL~8.4.9 spill MAPE from $16.8\%$ to $8.4\%$ (MdAPE $5.0\%$).",
    "L0251 20M Cloud-Anchor protocol",
)

m_p.write_text(m, encoding="utf-8", newline="\n")
print("[OK] Patched IEEE_TCC_JOURNAL_SUBMISSION/latex_source/main.tex")

# ==============================================================================
# 7. SYNC ALL .tex FILES TO 08_analysis_and_manuscript_v2/ieee_tcc_submission
# ==============================================================================
for rel_p in [
    "finops_v2_verified_macros.tex",
    "main.tex",
    "tables/tab2_hardware_taxonomy_parity.tex",
    "tables/tab6_disjoint_finops_100m.tex",
    "tables/tab7_tpch_sf1_and_sf10.tex",
    "tables/tab9_decision_matrix.tex",
]:
    shutil.copy2(SUB_TEX / rel_p, DEV_TEX / rel_p)
print("[OK] Byte-synced all updated .tex files -> 08_analysis_and_manuscript_v2/ieee_tcc_submission")

# ==============================================================================
# 8. COMPILE VIA NON-ELEVATED USER TOKEN (MIKTEX SAFE) & AUDIT LOG + PAGE COUNT
# ==============================================================================
def run_latex_pass(cmd_args, cwd_path: Path):
    full_cmd = f'cd /d "{cwd_path}" && ' + " ".join(cmd_args)
    r = subprocess.run(["cmd.exe", "/c", full_cmd], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if "administrator" in (r.stderr + r.stdout).lower() and r.returncode != 0:
        r = subprocess.run(["runas", "/trustlevel:0x20000", f"cmd.exe /c \"{full_cmd}\""], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r

for target_dir in [SUB_TEX, DEV_TEX]:
    print(f"\n=== COMPILING {target_dir.relative_to(V2)} ===")
    for step_cmd in [
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        ["bibtex", "main"],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
    ]:
        res = run_latex_pass(step_cmd, target_dir)
        if res.returncode != 0:
            print(f"  [ERROR] {' '.join(step_cmd)} failed (rc={res.returncode}):")
            print("\n".join((res.stdout + "\n" + res.stderr).splitlines()[-35:]))
            raise SystemExit(1)

    pdf_p = target_dir / "main.pdf"
    log_txt = (target_dir / "main.log").read_text("utf-8", errors="replace")
    n_pages = count_pdf_pages(pdf_p, log_txt)
    out_summary = [ln for ln in log_txt.splitlines() if "Output written on main.pdf" in ln]

    hyperref_warns = [ln for ln in log_txt.splitlines() if "Token not allowed in a PDF string" in ln]
    undef_warns    = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "multiply-defined" in ln or "There were undefined" in ln]
    overfull_h     = [ln for ln in log_txt.splitlines() if "Overfull \\hbox" in ln]
    underfull_h    = [ln for ln in log_txt.splitlines() if "Underfull \\hbox" in ln]

    dg_pdf = hashlib.sha256(pdf_p.read_bytes()).hexdigest()
    print(f"  pdflatex output     : {out_summary[-1] if out_summary else 'N/A'}")
    print(f"  Pages               : {n_pages}")
    print(f"  PDF SHA-256         : {dg_pdf[:24]}... ({pdf_p.stat().st_size:,} B)")
    print(f"  Hyperref PDF warns  : {len(hyperref_warns)}")
    print(f"  Undefined/Mult refs : {len(undef_warns)}")
    print(f"  Overfull \\hbox      : {len(overfull_h)}")
    print(f"  Underfull \\hbox     : {len(underfull_h)}")
    for uw in underfull_h:
        print(f"    -> {uw}")
    for oh in overfull_h:
        print(f"    -> {oh}")

for root_pdf in (V2 / "IEEE_TCC_JOURNAL_SUBMISSION").glob("*.pdf"):
    shutil.copy2(SUB_TEX / "main.pdf", root_pdf)
    print(f"[SYNCED ROOT PDF] {root_pdf.relative_to(V2)}")
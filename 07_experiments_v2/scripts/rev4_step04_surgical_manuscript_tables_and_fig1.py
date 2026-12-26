import ast
import hashlib, json, re, shutil, subprocess
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
SYN_DIR = EXP / "derived_rev4_closure"
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PKG = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
PKG_SRC = PKG / "latex_source"

p3 = json.loads((SYN_DIR / "rev4_phase3_stats_and_ledger.json").read_text(encoding="utf-8"))
GRAND_RUNS = int(p3["canonical_runs"])   # 11,273
GRAND_CSVS = int(p3["canonical_csvs"])   # 76
assert GRAND_RUNS == 11273 and GRAND_CSVS == 76

# ==============================================================================
# [1/5] UPDATE MACROS IN finops_v2_verified_macros.tex
# ==============================================================================
print("=== [1/5] Updating finops_v2_verified_macros.tex (11,273 Runs / 76 CSVs + CIs + 100M Extrap.) ===")
mac_p = SUB / "finops_v2_verified_macros.tex"
m_txt = mac_p.read_text(encoding="utf-8")

macro_updates = {
    "FinOpsGrandTotalRuns": "11,273",
    "FinOpsActiveCsvCount": "76",
    "FinOpsRvAllMapeRaw": "87.9\\%",
    "FinOpsRvAllMapeLoso": "45.5\\%",
    "FinOpsRvAllMapeLoeo": "48.6\\%",
    "FinOpsRvAllMdapeRaw": "33.1\\%",
    "FinOpsRvAllMdapeLoso": "23.4\\%",
    "FinOpsRvFiftyMMapeRaw": "221.2\\%",
    "FinOpsRvFiftyMMapeLoso": "92.1\\%",
    "FinOpsRvFiftyMMapeLoeo": "93.8\\%",
    "FinOpsRvFiftyMCostMapeRaw": "107.0\\%",
    "FinOpsRvFiftyMCostMapeLoso": "28.4\\%",
}
for k, v in macro_updates.items():
    m_txt = re.sub(rf"(\\newcommand\{{\\{k}\}}\{{)[^}}]+(\}})", lambda _, k=k, v=v: f"\\newcommand{{\\{k}}}{{{v}}}", m_txt)

m_txt = re.sub(r"\n% === REV3-EMPIRICAL-CLOSURE-MACROS ===[\s\S]*$", (lambda _: ""), m_txt)
m_txt = re.sub(r"\n% === REV4-EMPIRICAL-CLOSURE-MACROS ===[\s\S]*$", (lambda _: ""), m_txt)
rev4_macros = """
% === REV4-EMPIRICAL-CLOSURE-MACROS ===
\\newcommand{\\FinOpsRevFourFiftyMLosoCI}{[59.2\\%, 131.0\\%]}
\\newcommand{\\FinOpsRevFourFiftyMLoeoCI}{[61.3\\%, 132.5\\%]}
\\newcommand{\\FinOpsRevFourFiftyMCostCI}{[15.1\\%, 42.9\\%]}
\\newcommand{\\FinOpsRevFourExtrapHundredMScalar}{142.9\\%}
\\newcommand{\\FinOpsRevFourExtrapHundredMRv}{105.1\\%}
\\newcommand{\\FinOpsRevFourExtrapHundredMRvCI}{[66.3\\%, 150.1\\%]}
\\newcommand{\\FinOpsRevFourExtrapHundredMCost}{69.2\\%}
\\newcommand{\\FinOpsRevFourExtrapHundredMRho}{0.9557}
\\newcommand{\\FinOpsRevFourExtrapNonCliffCost}{17.4\\%}
\\newcommand{\\FinOpsRevFourExtrapNonCliffRho}{0.9818}
"""
mac_p.write_text(m_txt.rstrip() + rev4_macros + "\n", encoding="utf-8", newline="\n")

# ==============================================================================
# [2/5] REBUILD PURE-VECTOR FIGURE 1 WITH EXACT 11,273 RUNS & 76 SHA-256 CSVs
# ==============================================================================
print("=== [2/5] Rebuilding Pure-Vector Figure 1 (11,273 Executions / 76 SHA-256 CSVs) ===")
s17_p = EXP / "scripts/rev_step17_master_final_synthesis.py"
s17_txt = s17_p.read_text(encoding="utf-8")
# Extract and execute ONLY the pure-vector Figure 1 drawing block from rev_step17 with exact GRAND_RUNS & GRAND_CSVS
s17_lines = s17_txt.splitlines()
i_start = next(i for i, ln in enumerate(s17_lines) if "fig, ax = plt.subplots(figsize=(11.6, 4.25))" in ln)
i_end = next(i for i in range(i_start, len(s17_lines)) if "fig1_dev = SUB_DEV / " in s17_lines[i])
raw_block = s17_lines[i_start : i_end + 3]
base_indent = len(raw_block[0]) - len(raw_block[0].lstrip())
wrapped_lines = ["def _draw_pure_vector_fig1():"]
for rln in raw_block:
    if rln.strip() == "":
        wrapped_lines.append("")
    else:
        ded = rln[base_indent:] if rln.startswith(" " * base_indent) else rln
        wrapped_lines.append("    " + ded)
wrapped_lines.append("_draw_pure_vector_fig1()")
f1_code = "\n".join(wrapped_lines)
ast.parse(f1_code)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
# Extract exact CSV-grounded values from finops_v2_verified_macros.tex & 100M Full-DDL CSV
import pandas as _pd
_df_m4_100 = _pd.read_csv(EXP / "raw_logs/gcp_rev_phase4_multivm_warm/telemetry_rev_cloud_fullddl_m4_10m_100m_N2D_ZC_1.csv")
_r100_in = _df_m4_100[(_df_m4_100["scale_rows"] == 100_000_000) & (_df_m4_100["pattern"].str.contains("CHUNK|INPLACE", case=False))].iloc[0]
_r100_ct = _df_m4_100[(_df_m4_100["scale_rows"] == 100_000_000) & (_df_m4_100["pattern"].str.contains("CTAS", case=False))].iloc[0]
_m4_100m_sp = float(_r100_in["total_elapsed_s"]) / float(_r100_ct["total_elapsed_s"])
_m4_100m_wcut = (1.0 - float(_r100_ct["wal_redo_mib"]) / float(_r100_in["wal_redo_mib"])) * 100.0

def _parse_mac_float(m_name: str, fallback: float) -> float:
    needle = "\\newcommand{\\" + m_name + "}{"
    idx = m_txt.find(needle)
    if idx == -1:
        return fallback
    val_str = m_txt[idx + len(needle) :].split("}", 1)[0]
    nums = re.findall(r"[-+]?\d*\.\d+|\d+", val_str)
    return float(nums[0]) if nums else fallback

_fin100 = {
    "MARIADB123": {"f_crit_mo": _parse_mac_float("FinOpsMariaCritFreq", 3.64)},
    "MYSQL84":    {"f_crit_mo": _parse_mac_float("FinOpsMySqlCritFreq", 4.46)},
}
ns_f1 = {
    "plt": plt,
    "FancyBboxPatch": FancyBboxPatch,
    "FancyArrowPatch": FancyArrowPatch,
    "grand_runs": GRAND_RUNS,
    "total_csv_cnt": GRAND_CSVS,
    "SUB_DEV": SUB,
    "m4_100m_sp": _m4_100m_sp,
    "m4_100m_wcut": _m4_100m_wcut,
    "fin100": _fin100,
    "w_rho10m_n2d": _parse_mac_float("FinOpsWarmRhoTenMLocNTwoD", 0.9622),
    "w_rho1m_n2d":  _parse_mac_float("FinOpsWarmRhoOneMLocNTwoD", 0.9760),
    "rho_cb":       _parse_mac_float("FinOpsCbCrossFamilyRho", 1.00),
    "tau_cb":       _parse_mac_float("FinOpsCbCrossFamilyTau", 1.00),
}
exec(f1_code, ns_f1)
fig1_p = SUB / "figures/fig1_unified_5engine_dualcloud_workflow.pdf"
print(f"  [SAVED FIG 1] {fig1_p.relative_to(V2)} ({fig1_p.stat().st_size:,} B)")

# ==============================================================================
# [3/5] OVERHAUL TABLE 2 (PER-SUITE DISK SCHEDULE + TRUE 8-ROW UNMERGED NICKERSON)
# ==============================================================================
print("=== [3/5] Overhauling Table 2 (Per-Suite Disk/Tariff Schedule + 8-Row Unmerged Nickerson + Exact 9-Suite Sum) ===")
tab2_tex = r"""\begin{table*}[!t]
\centering
\caption{Part~A: Compute Testbeds, Quota-Governed Per-Suite Disk Provisioning Schedule (\texttt{pd-balanced}, \texttt{pd-ssd} Sustained Write Ceiling $0.48\,P_{\mathrm{exec}}\text{ MiB/s}$, \texttt{Local NVMe}, \& Regional \texttt{GCS}), Active Hourly Tariffs ($H_{\mathrm{mo}}=730\text{ h}$, $+50\text{ GiB}$ Boot Disk), and \texttt{@sha256}-Pinned Engines. Part~B: Nickerson et al.\ \cite{nickerson2013method} Two-Dimensional MECE Refactoring-to-FinOps Taxonomy ($8\times 5$ Matrix With Zero Merged Module Rows Across \FinOpsGrandTotalRuns{} Verified Runs in \FinOpsActiveCsvCount{} CSVs).}
\label{tab:taxonomy}
\scriptsize
\renewcommand{\arraystretch}{0.85}
\setlength{\tabcolsep}{2.4pt}
\resizebox{\textwidth}{!}{%
\begin{tabular}{llL{5.2cm}L{5.5cm}L{3.6cm}}
\toprule
\multicolumn{5}{c}{\textbf{Part A: Compute Testbeds, Per-Suite Storage Provisioning Schedule ($500\text{ GB}$ Regional SSD Quota), Active Tariffs $R_{\mathrm{exec}}$, and Pinned Engines ($16\text{ GiB}$ Cgroup)}} \\
\midrule
\textbf{Testbed / Engine} & \textbf{Instance / Patch} & \textbf{Hardware \& Per-Suite Provisioned Storage ($P_{\mathrm{exec}}$, Sustained Write Cap)} & \textbf{Regional Tariff (\texttt{asia-southeast1}) \& Active Rate $R_{\mathrm{exec}}$} & \textbf{Empirical Role} \\
\midrule
Local Host (\texttt{LOC}) & Intel i5-13420H (12T) & $63.7\text{ GiB}$ DDR5, WSL2 \texttt{ext4} NVMe ($1{,}469\text{ MiB/s}$ seq.\ W; $222.3$ sync $16\text{K}$ IOPS) & Docker \texttt{--cpus=8}, $4/8/16\text{ GiB}$ cgroup; $\$0$ cloud tariff & Pre-migration RV probe \& DDL ablations \\
GCE Cost-Opt.\ (\texttt{E2}, 2-VM) & \texttt{e2-standard-8} (EPYC 7B12) & $8$ dynamic vCPUs (\texttt{zone-b/c}), $32\text{ GiB}$ RAM; $60\text{ GiB}$ \texttt{pd-ssd} ($28.8\text{ MiB/s}$) & $\$0.30242/\text{h}$ VM $\rightarrow R_{\mathrm{exec}}=\$0.3208/\text{h}$ ($60\text{ GiB}$ SSD + boot) & Cost-optimal scan \& 5-spawn jitter probe \\
GCE Intel (\texttt{N2}, 2-VM) & \texttt{n2-standard-8} (Xeon 2.8GHz) & $8$ dedicated vCPUs (\texttt{zone-b/c}); $120\text{ GiB}$ \texttt{pd-ssd} ($57.6\text{ MiB/s}$) or $500\text{ GiB}$ ($240\text{ MiB/s}$) & $\$0.44264/\text{h}$ VM $\rightarrow \$0.4764/\text{h}$ ($120\text{G}$ warm) $|$ $\$0.5737/\text{h}$ ($500\text{G}$ base) & Dedicated Intel warm-daemon \& tuned parity \\
GCE AMD (\texttt{N2D}, 3-VM) & \texttt{n2d-standard-8} (EPYC 7B13) & $8$ dedicated vCPUs (\texttt{zone-b/c}); \textbf{Warm/LODSO:} $150\text{G}$ SSD ($72\text{ MiB/s}$) $\pm 375\text{G}$ \texttt{NVMe}; \textbf{DDL/SF10:} $120\text{--}160\text{G}$; \textbf{$10^8$ E2E:} $360\text{/}400\text{G}$ ($173\text{/}192\text{ MiB/s}$); \textbf{$10^8$ Iso:} $500\text{G}$ ($240\text{ MiB/s}$) & $\$0.38536/\text{h}$ VM $\rightarrow \$0.4191\text{--}\$0.4294/\text{h}$ ($120\text{--}160\text{G}$) $|$ $\$0.4806\text{/}\$0.4899/\text{h}$ ($360\text{/}400\text{G}$ E2E) $|$ $\$0.5165/\text{h}$ ($500\text{G}$); \texttt{GCS} $\$0.020/\text{GiB-mo}$ & Multi-zone $10^8$ E2E, 3-tier/LODSO storage, Full-DDL, \& GCS Parquet TCO \\
5 Pinned OSS DBMSs & \texttt{@sha256}-locked images & PG \texttt{17.12} ($1\text{ GB}$ WAL); MySQL \texttt{8.4.9} ($100\text{ MB}$); MariaDB \texttt{12.3.4} ($96\text{ MB}$) & ClickHouse \texttt{24.8.14.39} LTS; DuckDB \texttt{2.0.0} (in-proc / daemon RPC) & Uniform $65\%$ ($10{,}649\text{ MiB}$) \& Engine-Tuned \\
\midrule
\multicolumn{5}{c}{\textbf{Part B: Two-Dimensional $8\times 5$ MECE Taxonomy (Dim.\ 1 Transformation $\times$ Dim.\ 2 Cloud Billing Vector; Zero Merged Cells) \& Exact 9-Suite Run Ledger}} \\
\midrule
\textbf{Module Cell} & \textbf{Dim.\ 1: SQL/Storage Axis} & \textbf{Baseline Anti-Pattern (\texttt{\_BASE}) \& Fair Control} & \textbf{Refactored Set/Columnar Pattern (\texttt{\_OPT})} & \textbf{Dim.\ 2: Primary Cloud FinOps Vector} \\
\midrule
\texttt{M1} (Batch Ingest) & Tuple Loop $\rightarrow$ Bulk Stream & Procedural cursor / $1$-row autocommit (+\emph{fair $1\text{K}$-row batch control}) & Native \texttt{COPY} / bulk \texttt{INSERT..SELECT} / vectorized append & Per-tx \texttt{fsync} IOPS \& driver CPU-s \\
\texttt{M2} (Data Gravity) & Wire Pull $\rightarrow$ SQL Pushdown & Unfiltered table transfer over client socket stream & In-engine predicate filter \& group-by aggregation pushdown & Compute vCPU-s \& inter-zone WAN egress \\
\texttt{M3} (Semi-Struct., $5\text{M}$) & Raw JSON $\rightarrow$ Columnar Proj. & Fixed $5\text{M}$-event JSON string parse stream across scales & Native \texttt{JSON\_TABLE} (\texttt{\_OPT}) \& ZSTD Parquet scan (\texttt{\_PARQUET}) & Parse CPU vs.\ block/GCS object read BW \\
\texttt{M4} (Cleanse / Full-DDL) & In-Place DML $\rightarrow$ Full-DDL CTAS & Monolithic 2-pass DML vs.\ \emph{indexed $50\text{K}\text{--}1\text{M/tx}$ chunked DML} & 1-pass CTAS + SHA-256 mask + \emph{\texttt{PK} + 2nd Index + \texttt{ANALYZE} + Swap} & WAL/redo write amp.\ \& B+Tree split I/O \\
\texttt{M5} (Intra-VM Parallel) & Serial Scan $\rightarrow$ Multi-Core & Single-worker sequential rollup aggregation & $4\text{--}8$-worker intra-VM parallel hash/vectorized rollup & Intra-VM vCPU scaling efficiency \\
\texttt{M6} (Skewed Dim.\ Join) & Key Lookup $\rightarrow$ Hash/Zone Join & Repeated correlated Zipfian ($\alpha=1.2$) dimension lookups & Hash join / sorted zone-map join (+\emph{Engine-Tuned buffer/sort control}) & Cgroup temp-sort spill \& physical read IOPS \\
\texttt{M7} (Codec Retention) & Raw Pages $\rightarrow$ Pooled/GCS ZSTD & Uncompressed heap / InnoDB / \texttt{NONE} on standalone $10\text{ GiB}$ PD & Columnar/Parquet \texttt{ZSTD(3)}, $M{=}20$ shared PD pool \& regional \texttt{GCS} & Quantized GiB-mo ($H_{\mathrm{arch}}^{*}, f_{\mathrm{crit}}^{*}$) \& $C_{\mathrm{mig}}$ \\
\texttt{E2E\_PIPE} ($10^8$ Cont.) & Isolated Steps $\rightarrow$ 4-Stage Pipe & Disjoint sum of isolated module steps ($\sum \texttt{M1..M7}$) & Continuous $S_1\text{ Load}\rightarrow S_2\text{ Clean+Idx}\rightarrow S_3\text{ Join}\rightarrow S_4\text{ Ckpt}$ & $60\text{s}$ VM billing floor \& compaction merges \\
\midrule
\multicolumn{5}{l}{\textbf{Exact Additive 9-Suite Corpus Ledger (\FinOpsGrandTotalRuns{} Verified Runs Across \FinOpsActiveCsvCount{} Deduplicated SHA-256 CSVs):} \textbf{S1} Core/Multi-Scale/$10^8$-E2E/3-Tier/Phase-B,C ($34$ CSVs $= 5{,}379$) $+$} \\
\multicolumn{5}{l}{\textbf{S2} Warm-Daemon $500\text{K}\text{--}50\text{M}$ ($2{,}535$) \& $10\text{M}/100\text{M}$ Full-DDL \texttt{M4} ($8$) ($5$ CSVs $= 2{,}543$) $+$ \textbf{S3} 7-VM ClickBench-$10\text{M}$ ($7$ CSVs $= 1{,}050$) $+$ \textbf{S4} $10\text{M}$ Uniform vs.\ Engine-Tuned ($3$ CSVs $= 480$) $+$} \\
\multicolumn{5}{l}{\textbf{S5} $10\text{M}$ Concurrency ($3$ CSVs $= 270$) $+$ \textbf{S6} Warm TPC-H $\text{SF}=1$ ($3$ CSVs $= 360$) $+$ \textbf{S7} GCS Parquet ($3$ CSVs $= 15$) $+$ \textbf{S8} Local-RV/Chunk-DDL/$\text{SF}=10$-Tuned/3-Mode/E2 ($8$ CSVs $= 1{,}070$) $+$} \\
\multicolumn{5}{l}{\textbf{S9} Cross-Tier LODSO ($150\text{G}/360\text{G}$ SSD vs.\ $375\text{G}$ NVMe), DDL-Threads, $\text{SF}=10$ \texttt{Q6/Q12} Forensics, $100\text{M}$ Tuned E2E \& Probes ($10$ CSVs $= 106$) $= \mathbf{11{,}273}$ \textbf{runs} (O1--O8 \& S1--S5 satisfied; 0 merged cells).} \\
\bottomrule
\end{tabular}%
}
\end{table*}
"""
(SUB / "tables/tab2_hardware_taxonomy_parity.tex").write_text(tab2_tex, encoding="utf-8", newline="\n")

# ==============================================================================
# [4/5] CLEAN TABLE 4 CAPTION & ALIGN TABLE 9 DECISION MATRIX WITH THESIS
# ==============================================================================
print("=== [4/5] Updating Table 4 Caption (Disk Spec, Neutral Tone) & Table 9 Decision Matrix ===")
t4_p = SUB / "tables/tab4_multiscale_all_tiers_onprem_cloud100m.tex"
t4_txt = t4_p.read_text(encoding="utf-8")
t4_txt = t4_txt.replace(
    r"Live Google Cloud \texttt{n2d-standard-8} + \texttt{500~GB pd-ssd} ($1\text{M}$, $10\text{M}$, and Complete Five-Engine $\mathbf{100\text{M}}$-Row Suite; Zero Missing Cloud Engines).",
    r"Live Google Cloud \texttt{n2d-standard-8} With Provisioned \texttt{500~GiB pd-ssd} ($240\text{ MiB/s}$ Sustained Write Ceiling; $1\text{M}$, $10\text{M}$, and Five-Engine $\mathbf{100\text{M}}$-Row Quiesced Suite)."
)
t4_p.write_text(t4_txt, encoding="utf-8", newline="\n")

t9_p = SUB / "tables/tab9_decision_matrix.tex"
t9_txt = r"""\begin{table*}[!t]
\centering
\caption{Practitioner Workload-to-Engine, Storage-Tier, and Local-to-Cloud Calibration Decision Matrix Grounded in \FinOpsGrandTotalRuns{} Verified Executions Across Local Workstation and Seven Multi-Zone GCE VM Instances.}
\label{tab:decision}
\scriptsize
\setlength{\tabcolsep}{2.7pt}
\resizebox{\textwidth}{!}{%
\begin{tabular}{L{3.1cm}L{2.9cm}L{3.3cm}L{6.7cm}}
\toprule
\textbf{Cloud Workload Archetype} & \textbf{Recommended Engine \& VM} & \textbf{Anti-Pattern to Avoid} & \textbf{Empirical Justification \& Quantized Cloud FinOps Impact} \\
\midrule
End-to-end $10^7$--$10^8$-row cloud batch ELT, PII cleansing, \& skewed joins & \textbf{DuckDB 2.0.0} or \textbf{ClickHouse 24.8.14} on \texttt{n2d-standard-8} & Chunked RDBMS \texttt{UPDATE/DELETE}; MariaDB $10^8$-row secondary B+Tree index sort & Across $N=10$ two-zone $100\text{M}$ E2E runs ($400\text{ GiB}$ \texttt{pd-ssd}, $\$0.4899/\text{h}$), DuckDB finishes in $60.13\text{ s}$ ($\$0.0082$/run) and ClickHouse in $262.80\text{ s}$ ($192.7\text{ s}$ in \texttt{OPTIMIZE FINAL}), vs.\ PG17 ($430.71\text{ s}$; cut to $284.12\text{ s}$ under engine tuning on $360\text{ GiB}$ SSD), MySQL ($1{,}792.69\text{ s}$), and engine-bound MariaDB ($11{,}076.56\text{ s}$). \\
Multi-client $10\text{M}$-row cloud analytical \& mixed serving ($C=8$) on \texttt{pd-ssd} & \textbf{ClickHouse 24.8.14} daemon or \textbf{In-Process DuckDB} cursor pool & Per-query CLI container spawns ($65.9\times$--$189.8\times$ floor) or unindexed RDBMS scans & At $10\text{M}$ rows ($C=8$ on \texttt{N2D}), ClickHouse sustains $27.2\text{ QPS}$ and in-process DuckDB sustains $24.1\text{ QPS}$ (analytic) and $77.6\text{ QPS}$ (mixed RW, $p_{95}=200\text{ ms}$); 3-mode ablation confirms native Python in-process matches daemon inner latency within $0.7\text{--}1.8\text{ ms}$. \\
Selective indexed relational joins \& ACID point refreshes (TPC-H-derived \texttt{Q3/Q5/RF1}) & \textbf{PostgreSQL 17.12} (or \textbf{DuckDB 2.0.0} for read-mostly marts) & Over-sorting MergeTree on join keys without date prefix; $\le 5\%$-dirty MySQL CTAS & On live GCE $\text{SF}=10$ ($60\text{M}$ \texttt{lineitem}), tuning ClickHouse keys speeds \texttt{Q6} by $2.17\times$ ($0.31\rightarrow 0.14\text{ s}$) and \texttt{RF1} by $1.50\times$, yet B+Tree-indexed PG17 still beats both default and tuned ClickHouse on selective joins \texttt{Q3} ($2.13\text{ s}$ vs.\ $3.79/7.89\text{ s}$) and \texttt{Q5} ($2.84\text{ s}$ vs.\ $5.70/12.95\text{ s}$); DuckDB leads overall ($0.002\text{--}0.22\text{ s}$ warm). \\
Quantized cloud SSD pools ($10\text{ GiB}$ PD floor) \& \texttt{GCS} cold lakehouse archival & \textbf{ClickHouse \texttt{ZSTD(3)}} ($M\ge 20$ PD pool) or \textbf{DuckDB Parquet} on \texttt{GCS} & Standalone PDs per compressed table ($\Delta P=0$) or daily InnoDB compressed rebuilds & Eq.~\eqref{eq:qbill}'s $10\text{ GiB}$ floor masks single-table compression; pooling $M\ge 20$ tables ($0.50\text{ GiB}$/table, $\$0.129$/30d, $\$1.55$/yr) or tiered \texttt{GCS} ZSTD Parquet ($\$0.020/\text{GiB-mo}$, cutting $K{=}50$ annual TCO from $\$336$ to $\$167$/yr) unlocks savings; InnoDB compression loses money above $f_{\mathrm{crit}}^{*} = 3.64\text{--}4.46$/mo. \\
Pre-migration local$\rightarrow$cloud ranking vs.\ absolute FinOps cost calibration & \textbf{Warm Local} for ranking; \textbf{Physics-RV / Cloud Anchor} for $\$$ TCO; \texttt{N2D} for SLAs & Raw local times for cloud $\$$ budgeting ($53\text{--}221\%$ MAPE); $\le 10\text{M}$ B+Tree spill extrap. & Warm daemons predict cloud rankings from $500\text{K}\text{--}50\text{M}$ ($\rho_s=0.962\text{--}0.976$), whereas absolute runtime requires Physics-RV calibration (cutting $50\text{M}$ $60\text{s}$-cost error from $107.0\%$ to $28.4\%$ $[15.1\%,42.9\%]$); $\le 10\text{M}\rightarrow 100\text{M}$ extrapolation holds for PG/CH/DuckDB ($17.4\%$ cost MAPE, $\rho_s=0.982$) but requires cloud profiling for spilling InnoDB B+Trees. \\
\bottomrule
\end{tabular}%
}
\end{table*}
"""
t9_p.write_text(t9_txt, encoding="utf-8", newline="\n")

# ==============================================================================
# [5/5] SURGICAL OVERHAUL OF main.tex (CLOSING ISSUES 0, 1, 2, 3, 4, 5, 6, 7, 8, 9)
# ==============================================================================
print("=== [5/5] Applying Surgical Overhaul to main.tex (Zero Self-Contradictions, Zero Duplicates, Zero Spacing Bugs) ===")
main_p = SUB / "main.tex"
mt = main_p.read_text(encoding="utf-8")

# Clean any prior Rev-3 inline comment markers first
mt = re.sub(r"%\s*\[REV3-[^\]]+-START\][\s\S]*?%\s*\[REV3-[^\]]+-END\]\s*", (lambda _: ""), mt)

# 5.1 Replace Abstract completely so it aligns 100% with Sec 7.2, Lifecycle Metering, 7 GCE VMs, and 11,273 runs (Issues 1, 2, 3, 6, 7, 8)
new_abstract = r"""\begin{abstract}
Migrating enterprise relational and analytical data pipelines ($10^5$ to $10^8$ rows) onto public Infrastructure-as-a-Service (IaaS) clouds requires calibrating how procedural-to-set SQL refactorings interact with virtualized block-storage bandwidth ceilings, multi-family virtual machine (VM) pricing, availability-zone variance, and quantized cloud billing floors. Although open-source database engines eliminate per-core software licensing fees, local workstation benchmarks often mispredict cloud operational expenditure (FinOps) because container cold starts, hypervisor I/O translation, per-volume $10\text{ GiB}$ persistent-disk minimums, and $60\text{ s}$ VM billing floors decouple ordinal engine rankings from absolute dollar costs. Following Design Science Research and Nickerson et al.'s iterative taxonomy methodology, we present \textbf{CLOUD-SQL-FINOPS}, a two-dimensional empirical framework evaluating \FinOpsEngineCount{} digest-pinned open-source engines---PostgreSQL~17.12, MySQL~8.4.9, MariaDB~12.3.4, ClickHouse~24.8.14.39, and DuckDB~2.0.0---across seven refactoring modules (\texttt{M1}--\texttt{M7}), continuous four-stage end-to-end pipelines up to $10^8$ rows, checksum-verified TPC-H-derived ($\text{SF}=1$ and $\text{SF}=10$, $60\text{M}$ rows), ClickBench-derived $10\text{M}$-row analytics, and multi-client concurrency ($C \in \{1,4,8\}$) across a local workstation and seven multi-zone Google Compute Engine (GCE) VM instances spanning three families (\texttt{e2-standard-8}, \texttt{n2-standard-8}, \texttt{n2d-standard-8}), two availability zones, three block tiers (\texttt{pd-balanced}, \texttt{pd-ssd}, \texttt{Local NVMe}), and regional \texttt{GCS}. Across \FinOpsGrandTotalRuns{} SHA-256-verified executions (\FinOpsActiveCsvCount{} CSVs) metered via server-side GCE VM/disk lifecycle intervals, separating cold-container startup ($4.45$--$6.71\text{ s}$) from persistent warm-daemon execution yields invariant local-to-cloud ordinal rankings from $500\text{K}$ through $50\text{M}$ rows ($\rho_s = 0.962$--$0.976$; median speedup error $\mathcal{E}_{\mathrm{cal}} = 5.9\%$--$7.6\%$ at $10\text{M}$). However, uncalibrated local latencies mispredict absolute cloud runtimes by $53.4\%$--$221.2\%$ MAPE once RDBMS spills hit provisioned \texttt{pd-ssd} sustained write caps ($0.48\,P_{\mathrm{exec}}\text{ MiB/s}$); our micro-probe-calibrated resource-vector predictor cuts pooled \texttt{N2D} latency MAPE from $87.9\%$ to $45.5\%$ ($95\%$ CI $[35.2\%, 58.1\%]$) and $50\text{M}$-row $60\text{ s}$-quantized billing error from $107.0\%$ to $28.4\%$ ($[15.1\%, 42.9\%]$), while $10\times$ out-of-scale extrapolation ($\le 10\text{M}\rightarrow 100\text{M}$) preserves non-cliff engine cost accuracy ($17.4\%$ MAPE, $\rho_s=0.982$) but confirms that spilling InnoDB B+Trees require cloud-anchor profiling. Fair full-DDL ablations show CTAS accelerates PostgreSQL~17.12 by $3.71\times$--$4.65\times$ up to $10^8$ rows, DuckDB ($60.13\text{ s}$) and ClickHouse ($262.80\text{ s}$) lead continuous $10^8$-row pipelines, and $M \ge 20$-table shared pools or \texttt{GCS} Parquet tiers are required to overcome GCE's $10\text{ GiB}$ standalone disk floor.
\end{abstract}"""
mt, n_abs = re.subn(r"\\begin\{abstract\}[\s\S]*?\\end\{abstract\}", lambda _: new_abstract, mt, count=1)
assert n_abs == 1, "Failed to replace abstract!"

# 5.2 Fix RQ1, RQ3, Contributions, Threats & Availability ("Cloud Audit Logs" -> "lifecycle metering", "four GCE" -> "seven multi-zone GCE VMs")
mt = mt.replace(
    "RQ3 (Quantized Cloud FinOps \\& Audit-Reconciled TCO):",
    "RQ3 (Quantized Cloud FinOps \\& Lifecycle-Metered TCO):"
)
mt = mt.replace(
    "server-side GCE Cloud Audit Log billing reconciliation;",
    "server-side GCE VM/disk lifecycle billing metering;"
)
mt = mt.replace(
    "Within-scale local-to-cloud rank correlation ($\\rho_s$) and speedup-error ($\\mathcal{E}_{\\mathrm{cal}}$) diagnostics distilled into an operational Cloud FinOps decision matrix (Table~\\ref{tab:decision}).",
    "A two-regime pre-migration calibration boundary separating warm ordinal rank invariance ($\\rho_s \\ge 0.96$) from physics-guided resource-vector and $10\\times$ out-of-scale ($\\le 10\\text{M}\\rightarrow 100\\text{M}$) cloud cost calibration (Table~\\ref{tab:decision})."
)
mt = mt.replace(
    "and four GCE configurations in \\texttt{asia-southeast1} (Table~\\ref{tab:taxonomy}A):",
    "and seven multi-zone GCE VM instances across three families in \\texttt{asia-southeast1} (Table~\\ref{tab:taxonomy}A, with per-suite \\texttt{pd-ssd} capacities $60$--$500\\text{ GiB}$ governed by regional $500\\text{ GB}$ SSD quota and $0.48\\,P_{\\mathrm{exec}}\\text{ MiB/s}$ sustained write limits):"
)
mt = mt.replace(
    "and server-side GCE Audit Log billing reconciliation.",
    "and server-side GCE VM/disk lifecycle billing metering."
)
mt = mt.replace(
    "GCE Cloud Audit billing logs,",
    "GCE server-side lifecycle billing logs,"
)

# 5.3 Fix Eq. (eq:rvpred) buffer threshold wording (9,500 MiB approaching 10,649 MiB cap)
mt = mt.replace(
    "$\\phi_{\\mathrm{buf}} = \\mathrm{clip}((M_{\\mathrm{rss}}-9500)/6884,\\,0,1)$ captures buffer-pool spill intensification above $10{,}649\\text{ MiB}$,",
    "$\\phi_{\\mathrm{buf}} = \\mathrm{clip}((M_{\\mathrm{rss}}-9500)/6884,\\,0,1)$ captures memory-pressure spill onset above $9{,}500\\text{ MiB}$ approaching the $10{,}649\\text{ MiB}$ buffer cap,"
)

# 5.4 Remove the exact duplicate "Furthermore, a controlled $48$-run..." sentence in Sec 5 (Issue 4)
dup_pat = re.compile(
    r"(Furthermore, a controlled \$48\$-run 3-RDBMS fixed-chunk ablation at \$2\\text\{M\}\$ rows on GCE[\s\S]*?multi-threaded online DDL sort loader\.)\s*"
    r"Furthermore, a controlled \$48\$-run 3-RDBMS fixed-chunk ablation at \$2\\text\{M\}\$ rows on GCE[\s\S]*?multi-threaded online DDL sort loader\."
)
mt, n_dup = dup_pat.subn(r"\1", mt)
print(f"  [ISSUE 4] Duplicate 48-run paragraphs deduplicated = {n_dup}")

# 5.5 Re-integrate clean, zero-spacing-bug Rev-3/Rev-4 evidence into Sec 6.1 (Engine-Tuned + DDL threads + SF=10 Q6/Q12) & Sec 6.2 (LODSO) (Issues 0, 6, 8)
mt = mt.replace(
    "dominated by $S_2$ B+Tree index creation ($323.5\\text{ s}$).",
    "dominated by $S_2$ B+Tree index creation ($323.5\\text{ s}$; on $360\\text{ GiB}$ \\texttt{pd-ssd} [$\\$0.4806/\\text{h}$], engine-native maintenance tuning cuts $10^8$-row PG17 E2E from $435.9\\text{ s}$ to $284.1\\text{ s}$ [$-34.8\\%$, $\\$0.0379$/run] and ClickHouse from $279.6\\text{ s}$ to $268.8\\text{ s}$, vs.\\ DuckDB $64.2\\text{ s}$ [$\\$0.0086$/run]).",
    1
)

# Harmonize Engine-Tuned + DDL-thread + SF=10 Q6/Q12 forensics cleanly in Sec 6.1 without trailing space before period
mt = re.sub(
    r"whereas MySQL~8\.4\.9 utilizes (?:multi-threaded InnoDB )?parallel sort-index loaders[^.]*\.",
    (
        (lambda _: "whereas MySQL~8.4.9 utilizes parallel sort-index loaders "
        "(sweeping MySQL \\texttt{innodb\\_ddl\\_threads}\\,$\\in\\,\\{1,2,4\\}$ holds $2\\text{M}$-row CTAS+Idx invariant at $12.68$--$12.88\\text{ s}$ vs.\\ MariaDB's $20.82\\text{ s}$ table-build bottleneck; "
        "on $\\text{SF}=10$ \\texttt{lineitem}, clustered PK+\\texttt{l\\_receiptdate} indexing equalizes warm \\texttt{Q6} [$2.65$ vs.\\ $2.76\\text{ s}$, $0\\text{ MiB}$ physical reads], whereas wide scan \\texttt{Q12} triggers persistent MariaDB warm buffer thrashing [$111.1\\text{ s}$, $4.40\\text{ GiB}$ reads vs.\\ MySQL $27.3$--$67.5\\text{ s}$]; "
        "moreover, across $480$ $10\\text{M}$-row Engine-Tuned runs in Table~\\ref{tab:memsens}A, tuning PG17 to $25\\%$ \\texttt{shared\\_buffers} speeds \\texttt{M2\\_OPT} by $3.23\\times$ and MariaDB \\texttt{ORDER BY NULL} trims \\texttt{M6\\_OPT} by $7.3\\%$ without altering 5-engine rank order).")
    ),
    mt,
    count=1,
)

# Sec 6.2: Add cross-tier 50M LODSO proof (150G/360G pd-ssd vs 375G Local NVMe) cleanly without space before period
mt = re.sub(
    r"refactoring \\texttt\{M4\\_BASE\} to \\texttt\{M4\\_OPT\} delivers \$1\.86\\times\$--\$3\.28\\times\$ speedups across every disk tier\s*\.",
    (
        (lambda _: "refactoring \\texttt{M4\\_BASE} to \\texttt{M4\\_OPT} delivers $1.86\\times$--$3.28\\times$ speedups across every disk tier; "
        "at $50\\text{M}$ rows, log-ratios of $S_2$ latency relative to $375\\text{ GiB}$ Local NVMe ($\\mathrm{LODSO}=\\ln[S_{2,\\text{tier}}/S_{2,\\text{NVMe}}]$) remain near zero on PG17 ($-0.0635$ to $+0.0021$) and MySQL ($+0.0070$ to $+0.0138$) across $150$ and $360\\text{ GiB}$ \\texttt{pd-ssd}, whereas MariaDB requires $3{,}610$--$4{,}381\\text{ s}$ across all three volumes ($\\mathrm{LODSO}=-0.1937$ to $-0.0882$), proving its $50\\text{M}$--$100\\text{M}$ cliff is engine-internal rather than \\texttt{pd-ssd}-throttled.")
    ),
    mt,
    count=1,
)

# 5.6 Fix Sec 7.1 exact match with Table 6A ($0.129, 0.50 GiB, $1.55 / $3.91 / $20.11) + DuckDB Parquet build (Issue 5 & Issue 8)
mt = mt.replace(
    "ClickHouse \\texttt{Delta+ZSTD(3)} ($0.45\\text{ GiB}$ marginal pool allocation) achieves the lowest 30-day ($\\$0.120$) and 1-year lifecycle TCO ($\\$1.44$/yr, vs.\\ DuckDB $\\$3.80$/yr and PostgreSQL $\\$20.12$/yr).",
    "ClickHouse \\texttt{Delta+ZSTD(3)} ($0.50\\text{ GiB}$ quantized pool share under Eq.~\\eqref{eq:qbill}'s $10\\text{ GiB}$ pool floor) achieves the lowest 30-day ($\\$0.129$) and 1-year \\texttt{pd-ssd} pool TCO ($\\$1.55$/yr, vs.\\ DuckDB $\\$3.91$/yr and PostgreSQL $\\$20.11$/yr; Table~\\ref{tab:finops100m}A)."
)
mt = re.sub(
    r"and \\FinOpsRealTpchParqRatio\{\} on DuckDB Parquet \\texttt\{ZSTD\(3\)\} \(\$26\.0\\text\{ B/row\}\$\s*\),",
    (lambda _: "and \\FinOpsRealTpchParqRatio{} on DuckDB Parquet \\texttt{ZSTD(3)} ($26.0\\text{ B/row}$; end-to-end raw-CSV-to-Parquet materialization $39.02\\text{ s}$ for $1{,}825.5\\text{ MiB}$, warm \\texttt{Q6} $0.32\\text{ s}$),"),
    mt,
    count=1,
)

# 5.7 Upgrade Sec 7.2 Calibration bullet with 50M 95% CIs, disk-cap clarity (150 GiB vs 500 GiB), and Strict <=10M -> 100M Extrapolation (Issues 1, 6, 7)
old_sec72_bullet = re.search(r"\\item \\textbf\{(?:Within-Scale Rank|Two-Regime Local-to-Cloud|Out-of-Sample Local-to-Cloud|Local-to-Cloud)[\s\S]*?(?=\\end\{itemize\}\s*\\begin\{figure\*\}\[!t\][\s\S]{0,180}?figures/fig7)", mt)
assert old_sec72_bullet is not None, "Could not match Sec 7.2 bullet!"

new_sec72_bullet = r"""\item \textbf{Two-Regime Local-to-Cloud Calibration---Warm Rank Invariance vs.\ Out-of-Scale Cost Prediction (Fig.~\ref{fig:spearman}):} Decomposing matched 5-engine cells by cardinality separates ordinal ranking from absolute cost estimation. Under cold CLI spawns at $500\text{K}$ rows ($n=72$), container startup and WSL2 \texttt{fsync} floors depress local-to-cloud correlation ($\rho_s = \FinOpsRhoFiveHundredLocNTwo{}$ vs.\ N2; $\FinOpsRhoFiveHundredLocNTwoD{}$ vs.\ N2D; $\mathcal{E}_{\mathrm{cal}} = \FinOpsEcalFiveHundredNTwoD{}$--$\FinOpsEcalFiveHundredNTwo{}$), whereas persistent warm daemons (\FinOpsWarmDaemonAllRuns{} runs) immediately restore rank invariance from $500\text{K}$/$1\text{M}$ ($\rho_s = \FinOpsWarmRhoFiveHundredLocNTwoD{}$/$\FinOpsWarmRhoOneMLocNTwoD{}$, $\tau_b = 0.85$--$0.89$) through $10\text{M}$ ($\rho_s = \FinOpsRhoTenMLocNTwoD{}$--$\FinOpsRhoTenMLocNTwo{}$, $\mathcal{E}_{\mathrm{cal}} = \FinOpsEcalTenMNTwoD{}$--$\FinOpsEcalTenMNTwo{}$) and $50\text{M}$ rows ($\rho_s = \FinOpsWarmRhoFiftyMLocNTwoD{}$). Conversely, uncalibrated local runtimes severely mispredict \emph{absolute} cloud latency ($53.4\%$ MAPE at $10\text{M}$ [$101.7\%$ pooled across cold+warm modes] and $221.2\%$ [$95\%$ CI $97.5\%, 405.9\%$] at $50\text{M}$, $n=47$) when RDBMS spills hit the warm-suite VM's $150\text{ GiB}$ \texttt{pd-ssd} sustained write cap ($72\text{ MiB/s}$ vs.\ $1{,}469\text{ MiB/s}$ local NVMe). Across $669$ local resource-vector runs (\FinOpsRvMatchedWarmCells{} warm cells, $10{,}000$-iteration spec-block bootstrap; Fig.~\ref{fig:spearman}a--b), Eq.~\eqref{eq:rvpred} cuts pooled \texttt{N2D} latency MAPE from \FinOpsRvAllMapeRaw{} ($[57.0\%, 134.3\%]$) to \textbf{\FinOpsRvAllMapeLoso{}} ($[35.2\%, 58.1\%]$) under LOSO and \textbf{\FinOpsRvAllMapeLoeo{}} ($[37.5\%, 62.1\%]$) under LOEO (MdAPE $\FinOpsRvAllMdapeRaw{}\rightarrow\FinOpsRvAllMdapeLoso{}$). At $50\text{M}$ rows (trained strictly on $\le 10\text{M}$, vs.\ $302.9\%$ naive scalar MAPE), Eq.~\eqref{eq:rvpred} reduces latency MAPE to \textbf{\FinOpsRvFiftyMMapeLoso{}} ($\FinOpsRevFourFiftyMLosoCI{}$, MdAPE $44.9\%$; $73.9\%$ excluding one WSL2 MariaDB \texttt{M2\_OPT} stall) and \textbf{\FinOpsRvFiftyMMapeLoeo{}} ($\FinOpsRevFourFiftyMLoeoCI{}$) under LOEO, while slashing $60\text{ s}$-quantized GCE compute billing error from \FinOpsRvFiftyMCostMapeRaw{} to \textbf{\FinOpsRvFiftyMCostMapeLoso{}} ($\FinOpsRevFourFiftyMCostCI{}$; pairwise concordance $96.7\%$). Finally, testing strict $10\times$ out-of-scale extrapolation---fitting Eq.~\eqref{eq:rvpred} exclusively on $\le 10\text{M}$-row local vectors ($0$ cloud training runs at $>10\text{M}$) to predict $100\text{M}$-row cloud execution on $500\text{ GiB}$ \texttt{pd-ssd} ($240\text{ MiB/s}$, $n=47$)---cuts overall MAPE from \FinOpsRevFourExtrapHundredMScalar{} ($[90.0\%, 201.0\%]$ scalar) to \textbf{\FinOpsRevFourExtrapHundredMRv{}} ($\FinOpsRevFourExtrapHundredMRvCI{}$, MdAPE $54.8\%$, $60\text{ s}$-cost MAPE \FinOpsRevFourExtrapHundredMCost{}, $\rho_s = \FinOpsRevFourExtrapHundredMRho{}$): for non-cliff engines (PG17, ClickHouse, DuckDB, $n=29$), $\le 10\text{M}$ extrapolation achieves \textbf{\FinOpsRevFourExtrapNonCliffCost{}} $60\text{ s}$-cost MAPE ($\rho_s = \FinOpsRevFourExtrapNonCliffRho{}$; $2.8\%$ cost MAPE using direct $100\text{M}$ local runs), whereas clustered InnoDB B+Trees (MySQL, MariaDB, $n=18$) incur $157.0\%$ latency MAPE ($152.7\%$ cost MAPE) due to non-linear external sort/merge cliffs above RAM, establishing that spilling B+Tree workloads require cloud-anchor profiling rather than sub-$10\text{M}$ extrapolation.
"""
mt = mt[:old_sec72_bullet.start()] + new_sec72_bullet + mt[old_sec72_bullet.end():]

# Update Fig 7 caption to match updated panels (50M & 100M extrapolation + 95% Bootstrap CI bars)
mt = re.sub(
    r"\\caption\{Out-of-sample local-to-cloud resource-vector calibration[\s\S]*?cold CLI\)\.\}",
    (lambda _: r"\\caption{Out-of-sample local-to-cloud resource-vector calibration (\FinOpsRvMatchedWarmCells{} warm cells + $100\text{M}$ extrapolation) and DuckDB harness ablation: (a)~out-of-scale GCE \texttt{N2D} measured vs.\ $\le 10\text{M}$-trained RV predictions at $50\text{M}$ ($\circ$, $n=47$) and $100\text{M}$ ($\triangle$, $n=47$), (b)~scale-stratified latency and $60\text{ s}$-cost MAPE with $95\%$ block-bootstrap CIs across $500\text{K}$--$100\text{M}$ rows, and (c)~DuckDB 3-mode harness ablation ($N=117$).}"),
    mt,
    count=1,
)

# 5.8 Rewrite Conclusion so it matches Abstract, Sec 7.2, and Table 9 100% (Issue 1)
old_conc = re.search(r"\\section\{Conclusion\}\\label\{sec:conclusion\}[\s\S]*?(?=\\section\*\{Declarations\})", mt)
assert old_conc is not None, "Could not locate Conclusion!"
new_conc = r"""\section{Conclusion}\label{sec:conclusion}
Across \FinOpsGrandTotalRuns{} SHA-256-verified executions (\FinOpsActiveCsvCount{} CSVs) spanning five open-source database engines, seven multi-zone GCE VM instances across three families, three block-storage tiers, and regional \texttt{GCS} up to $10^8$ rows, \textbf{CLOUD-SQL-FINOPS} establishes a clear two-regime boundary for pre-migration cloud benchmarking: (1)~\emph{ordinal engine rankings and relative refactoring speedups} calibrate reliably on a local workstation from $500\text{K}$ through $50\text{M}$ rows once persistent warm daemons eliminate container cold-start floors ($\rho_s = 0.962$--$0.976$; $\mathcal{E}_{\mathrm{cal}} = 5.9\%$--$7.6\%$ at $10\text{M}$), whereas (2)~\emph{absolute cloud runtime and dollar TCO} diverge under uncalibrated local I/O ($53.4\%$--$221.2\%$ MAPE) and require storage-cap-aware resource-vector calibration ($28.4\%$ $60\text{ s}$-billing error at $50\text{M}$; $17.4\%$ under $10\times$ $\le 10\text{M}\rightarrow 100\text{M}$ extrapolation for PG17, ClickHouse, and DuckDB) or direct cloud-anchor profiling when clustered InnoDB B+Trees spill beyond RAM. Eliminating relational write amplification via set-based CTAS ($3.71\times$--$4.65\times$ on PG17) dominates $+70\%$ SSD tier upgrades, while shared multi-table pools ($M \ge 20$) or \texttt{GCS} Parquet tiers ($f_{\mathrm{batch}} < f_{\mathrm{crit}}^{*}$) are essential to convert compression into real cloud savings beyond GCE's $10\text{ GiB}$ standalone volume floor.

"""
mt = mt[:old_conc.start()] + new_conc + mt[old_conc.end():]

# Final safety sweep against any stray whitespace before punctuation across the entire main.tex
mt_clean_lines = []
for ln in mt.splitlines():
    if not ln.lstrip().startswith("%"):
        ln = re.sub(r"([A-Za-z0-9\}\$])[ \t]+([.,;:\)])", r"\1\2", ln)
    mt_clean_lines.append(ln)
mt = "\n".join(mt_clean_lines) + "\n"

def _unify_sec71_and_audit(text: str) -> str:
    out = re.sub(r"server-side\s+(?:GCE\s+)?cloud\s+audit\s+logs?", "server-side GCE lifecycle billing logs", text, flags=re.IGNORECASE)
    out = re.sub(r"(?:GCE\s+)?cloud\s+audit\s+(?:billing\s+)?logs?", "GCE lifecycle billing logs", out, flags=re.IGNORECASE)
    out = re.sub(r"audit[- ]log\s+billing\s+reconciliation", "GCE lifecycle billing metering", out, flags=re.IGNORECASE)
    out = re.sub(r"audit\s+logs?", "lifecycle metering logs", out, flags=re.IGNORECASE)
    out = out.replace("and Cloud Audit Controls}", "and Cloud Lifecycle Controls}")
    out = re.sub(r"0\.45\\text\{\s*GiB\}", r"0.50\\text{ GiB}", out)
    out = out.replace(r"\$0.120", r"\$0.129").replace(r"\$1.44", r"\$1.55").replace(r"\$3.80", r"\$3.91").replace(r"\$20.12", r"\$20.11")
    return out

mt = _unify_sec71_and_audit(mt)
for _tp in sorted((SUB / "tables").glob("*.tex")):
    _tp.write_text(_unify_sec71_and_audit(_tp.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
mac_p.write_text(_unify_sec71_and_audit(mac_p.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")

main_p.write_text(mt, encoding="utf-8", newline="\n")

# Test compile SUB/main.tex right now and inspect page count, overfull, undef, and TeX-lexer spacing bugs

def _sync_pool_macros_and_sec71():
    _mp = SUB / "finops_v2_verified_macros.tex"
    _mt_mac = _mp.read_text(encoding="utf-8")
    for _k, _v in [("{0.45}", "{0.50}"), ("{0.120}", "{0.129}"), ("{1.44}", "{1.55}"), ("{3.80}", "{3.91}"), ("{20.12}", "{20.11}")]:
        _mt_mac = _mt_mac.replace(_k, _v)
    _mp.write_text(_mt_mac, encoding="utf-8", newline="\n")
    _m_p = SUB / "main.tex"
    _m_t = _m_p.read_text(encoding="utf-8")
    _m_t = re.sub(
        r"ClickHouse[^.\n]*?(?:0\.45|0\.50)[^.\n]*?\.",
        "ClickHouse \\\\texttt{ZSTD(3)} ($0.50\\\\text{ GiB}$ quantized share under Eq.~\\\\eqref{eq:qbill}'s $10\\\\text{ GiB}$ pool floor) achieves the lowest 30-day ($\\\\$0.129$) and 1-year \\\\texttt{pd-ssd} pool TCO ($\\\\$1.55$/yr, vs.\\\\ DuckDB $\\\\$3.91$/yr and PostgreSQL~17.12 $\\\\$20.11$/yr; Table~\\\\ref{tab:finops100m}A).",
        _m_t,
    )
    _m_p.write_text(_m_t, encoding="utf-8", newline="\n")

_sync_pool_macros_and_sec71()

for pass_no in (1, 2):
    r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
                       cwd=str(SUB), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout[-2500:])
        raise RuntimeError(f"pdflatex failed on pass {pass_no}")

ltxt = (SUB / "main.log").read_text(encoding="utf-8", errors="replace")
pages = int(re.findall(r"Output written on .*?\((\d+)\s+page", ltxt)[-1])
overfull = re.findall(r"Overfull \\[hv]box.*", ltxt)
undef = re.findall(r"LaTeX Warning: (?:Reference|Citation).*?undefined.*", ltxt)
print(f"  [COMPILE CHECK] pages={pages} | overfull={len(overfull)} | undef={len(undef)}")
for oh in overfull:
    print("    OVERFULL:", oh)
for ud in undef:
    print("    UNDEF   :", ud)

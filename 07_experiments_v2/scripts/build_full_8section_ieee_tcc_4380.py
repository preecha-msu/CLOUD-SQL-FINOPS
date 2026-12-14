import collections, csv, hashlib, json, re, shutil, subprocess, zipfile
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

V2_ROOT    = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ONPREM_DIR = V2_ROOT / "07_experiments_v2" / "raw_logs_5engines_oss"
CLOUD_DIR  = V2_ROOT / "07_experiments_v2" / "raw_logs" / "gcp_dual_arch"
ANA_DIR    = V2_ROOT / "08_analysis_and_manuscript_v2"
SUB_DIR    = ANA_DIR / "ieee_tcc_submission"
FIG_DIR    = SUB_DIR / "figures"
TBL_DIR    = SUB_DIR / "tables"
FIG_DIR.mkdir(parents=True, exist_ok=True)
TBL_DIR.mkdir(parents=True, exist_ok=True)

shutil.copy2(ANA_DIR / "finops_v2_verified_macros.tex", SUB_DIR / "finops_v2_verified_macros.tex")

core_rows = list(csv.DictReader((ANA_DIR / "summary_core500k_3envs_2160runs.csv").read_text(encoding="utf-8").splitlines()))
par_rows  = list(csv.DictReader((ANA_DIR / "summary_100m_5engines_finops_pareto.csv").read_text(encoding="utf-8").splitlines()))
conc_rows = list(csv.DictReader((ANA_DIR / "summary_concurrency_3envs_450runs.csv").read_text(encoding="utf-8").splitlines()))
bill_data = json.loads((ANA_DIR / "gcp_billing_reconciliation.json").read_text(encoding="utf-8"))

ms_onprem = list(csv.DictReader((ONPREM_DIR / "telemetry_onprem_multiscale_5engines.csv").read_text(encoding="utf-8").splitlines()))
tpch_envs = {
    "ONPREM":   list(csv.DictReader((ONPREM_DIR / "telemetry_onprem_tpch_sf1_5engines_150runs.csv").read_text(encoding="utf-8").splitlines())),
    "N2_INTEL": list(csv.DictReader((CLOUD_DIR / "GCE_N2_INTEL_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv").read_text(encoding="utf-8").splitlines())),
    "N2D_AMD":  list(csv.DictReader((CLOUD_DIR / "GCE_N2D_AMD_PDSSD/telemetry_onprem_tpch_sf1_5engines_150runs.csv").read_text(encoding="utf-8").splitlines())),
}

ENGINES = ["PG17", "MYSQL84", "MARIADB123", "CLICKHOUSE", "DUCKDB"]
ENG_LBL = {"PG17": "PG 17.12", "MYSQL84": "MySQL 8.4", "MARIADB123": "MariaDB 12.3", "CLICKHOUSE": "ClickHouse 24.8", "DUCKDB": "DuckDB 2.0"}
MODULES = ["M1", "M2", "M3", "M4", "M5", "M6", "M7"]

def tex_esc(s):
    return str(s).replace("_", r"\_").replace("%", r"\%")

# --- 1. Programmatic Vector PDF Architecture Diagram (fig0_workflow_5engines_dualcloud.pdf) ---
print("=== [1/4] Drawing Vector Architecture Workflow Diagram (fig0) ===")
fig, ax = plt.subplots(figsize=(10.5, 3.3), dpi=300)
ax.set_xlim(0, 100); ax.set_ylim(0, 32); ax.axis("off")

boxes = [
    (1.5,  4, 21.5, 24, "#EBF3FA", "#2B5B84", "Phase 1: Canonical Workloads",
     "• Deterministic Seed & Zipf 80/20\n• Scale Tiers: 100K to 100M Rows\n• M1-M7 Procedural vs. Set SQL\n• Out-of-Sample TPC-H (SF=1)\n• Multi-Client Concurrency (C=1,4,8)"),
    (25.5, 4, 22.0, 24, "#F2F9F2", "#2E7D32", "Phase 2: Ceteris Paribus Gate",
     "• Locked 16.0 GiB Engine Buffer\n• Durable WAL/Redo (fsync = ON)\n• Pinned @sha256 Container Images\n• Cold OS Page-Cache Flush\n• Randomized Block Execution"),
    (50.0, 4, 23.0, 24, "#FFF8EB", "#C87A00", "Phase 3: 5 OSS DB Engines",
     "• PostgreSQL 17.12 (PL/pgSQL)\n• MySQL 8.4.9 (InnoDB Stored Proc)\n• MariaDB 12.3 (sql_mode=ORACLE)\n• ClickHouse 24.8 (MergeTree ZSTD)\n• DuckDB 2.0 (Vectorized Columnar)"),
    (75.5, 4, 23.0, 24, "#F7F0FA", "#6A1B9A", "Phase 4: Dual-Cloud FinOps",
     "• On-Premise NVMe (1,716 Runs)\n• GCE n2-standard-8 Intel (1,332)\n• GCE n2d-standard-8 AMD (1,332)\n• Wilcoxon + Holm & Spearman rho\n• 2D Cost-Latency Pareto & Audit"),
]
for bx, by, bw, bh, fc, ec, title, body in boxes:
    p = FancyBboxPatch((bx, by), bw, bh, boxstyle="round,pad=0.5,rounding_size=1.2", facecolor=fc, edgecolor=ec, linewidth=1.4)
    ax.add_patch(p)
    ax.text(bx + bw/2, by + bh - 2.6, title, ha="center", va="top", fontsize=8.8, fontweight="bold", color=ec, family="serif")
    ax.text(bx + 1.1, by + bh - 6.2, body, ha="left", va="top", fontsize=7.6, color="#1A1A1A", family="serif", linespacing=1.42)

for ax_x in (23.2, 47.7, 73.2):
    ax.annotate("", xy=(ax_x + 2.1, 16), xytext=(ax_x, 16),
                arrowprops=dict(arrowstyle="->,head_width=0.35,head_length=0.45", lw=1.6, color="#333333"))

ax.text(50, 1.3, "Cryptographic Reproducibility Gate: 4,380 Verified Executions | Exact Decimal Checksum Parity | Automated Teardown ($0.00 Residual Cloud Cost)",
        ha="center", va="center", fontsize=8.0, fontweight="bold", color="#222222", family="serif")
fig.tight_layout(pad=0.2)
fig.savefig(FIG_DIR / "fig0_workflow_5engines_dualcloud.pdf")
plt.close(fig)

# --- 2. Build Tables I - VII Directly From Verified 4,380-Run Summaries ---
print("=== [2/4] Generating LaTeX Tables I-VII From Verified 4,380-Run CSVs ===")

# Table I: 2D Taxonomy & Engine Parity Controls
(TBL_DIR / "tab1_taxonomy_parity.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Two-Dimensional Workload Taxonomy (\texttt{M1}--\texttt{M7}) and Strict Ceteris Paribus Architectural Controls Across Five Open-Source Database Engines ($16.0\text{ GiB}$ Memory Budget, Durable \texttt{fsync=on}).}
\label{tab:taxonomy}
\scriptsize
\setlength{\tabcolsep}{4.2pt}
\begin{tabular}{llp{4.8cm}p{4.8cm}l}
\toprule
\textbf{Module} & \textbf{FinOps Dimension} & \textbf{Baseline Anti-Pattern (\texttt{\_BASE})} & \textbf{Refactored Set/Columnar Pattern (\texttt{\_OPT})} & \textbf{Primary Cost Driver} \\
\midrule
\texttt{M1} & Batch Ingestion \& ELT & Procedural cursor loop / row-by-row \texttt{INSERT}/\texttt{UPDATE} & Batched bulk upsert / vectorized set merge & vCPU compute hours \& WAL I/O \\
\texttt{M2} & In-DB Data Gravity & Raw table wire streaming to external client tier & Co-located in-database filtering \& rollup & Network egress \& serialization \\
\texttt{M3} & Semi-Structured Analytics & Unindexed raw JSON text staging \& full scan & Native \texttt{JSON\_TABLE} / columnar Parquet projection & CPU parsing \& scan bandwidth \\
\texttt{M4} & Data Quality \& PII & Two-pass in-place \texttt{DELETE}/\texttt{UPDATE} dirty handling & Single-pass set routing + inline SHA-256 masking & Buffer-pool thrashing \& Undo log \\
\texttt{M5} & Parallel Orchestration & Single-worker serial rollup aggregation & Multi-worker chunked / parallel execution ($8$ vCPUs) & Wall-clock runtime vs.\ overhead \\
\texttt{M6} & Skewed Dimensional Join & Uncached repeated lookup under 80/20 Zipf skew & Pre-aggregated hash / dictionary-encoded join & Memory locality \& hash probe \\
\texttt{M7} & Storage Compression & Uncompressed row/heap/table layout & Native page (\texttt{LZ4}) or columnar (\texttt{ZSTD}) compression & Monthly \texttt{pd-ssd} footprint (\$/GB) \\
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8")

# Table II: Core 500K Speedup & Wilcoxon Across 3 Architectures (2,160 runs)
c_map = {(r["env"], r["engine"], r["module"]): r for r in core_rows}
t2_lines = []
for m in MODULES:
    cells = [f"\\texttt{{{m}}}"]
    for env in ("ONPREM", "N2_INTEL", "N2D_AMD"):
        for eng in ENGINES:
            rec = c_map[(env, eng, m)]
            sp = float(rec["speedup_x"])
            sig = "*" if rec["sig_holm_m7"] == "True" else ""
            cells.append(f"{sp:.1f}$\\times${sig}")
    t2_lines.append(" & ".join(cells) + r" \\")

(TBL_DIR / "tab2_core500k_3envs.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Core $500\text{K}$-Row Optimization Speedup (\texttt{BASE}/\texttt{OPT}) Across Three Hardware Architectures ($2{,}160$ Verified Runs, $N=10$ Randomized Paired Blocks/Cell; $*$ Denotes Per-Engine Holm--Bonferroni $p_{\mathrm{Holm}} < 0.05$).}
\label{tab:core500k}
\scriptsize
\setlength{\tabcolsep}{2.7pt}
\begin{tabular}{l|rrrrr|rrrrr|rrrrr}
\toprule
\textbf{Mod.} & \multicolumn{5}{c|}{\textbf{On-Premise NVMe ($720$ Runs)}} & \multicolumn{5}{c|}{\textbf{GCE \texttt{n2-standard-8} Intel ($720$ Runs)}} & \multicolumn{5}{c}{\textbf{GCE \texttt{n2d-standard-8} AMD ($720$ Runs)}} \\
 & PG17 & MySQL & MariaDB & ClickH. & DuckDB & PG17 & MySQL & MariaDB & ClickH. & DuckDB & PG17 & MySQL & MariaDB & ClickH. & DuckDB \\
\midrule
""" + "\n".join(t2_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8")

# Table III: Multi-Scale Progression (1M -> 10M -> 50M -> 100M on-premise)
ms_grp = collections.defaultdict(list)
for r in ms_onprem:
    ms_grp[(int(r["tier_rows"]), r["spec"], r["engine"])].append(float(r["elapsed_s"]))

t3_lines = []
for sp in ["M1_OPT", "M2_OPT", "M3_OPT", "M4_OPT", "M5_OPT", "M6_OPT"]:
    for tier_lbl, tier_v in [("1M", 1_000_000), ("10M", 10_000_000), ("50M", 50_000_000), ("100M", 100_000_000)]:
        row_c = [f"\\texttt{{{tex_esc(sp)}}} ({tier_lbl})"]
        for eng in ENGINES:
            vs = ms_grp.get((tier_v, sp, eng), [])
            row_c.append(f"{float(np.median(vs)):.2f}s" if vs else "--")
        if tier_lbl in ("10M", "100M"):
            t3_lines.append(" & ".join(row_c) + r" \\")

(TBL_DIR / "tab3_multiscale_trajectory.tex").write_text(r"""\begin{table}[!t]
\centering
\caption{Multi-Scale Median Latency Trajectory From In-Buffer ($10^7$ Rows) to Out-of-Buffer ($10^8$ Rows) Under Locked $16.0\text{ GiB}$ Memory.}
\label{tab:multiscale}
\scriptsize
\setlength{\tabcolsep}{3.3pt}
\begin{tabular}{l|rrrrr}
\toprule
\textbf{Workload (Scale)} & \textbf{PG17} & \textbf{MySQL} & \textbf{MariaDB} & \textbf{ClickH.} & \textbf{DuckDB} \\
\midrule
""" + "\n".join(t3_lines) + r"""
\bottomrule
\end{tabular}
\end{table}
""", encoding="utf-8")

# Table IV: 100M-Row Latency, M7 Compression & 2D Cloud FinOps Cost
p_map = {(r["spec"], r["engine"]): r for r in par_rows}
t4_lines = []
for sp in ["M1_OPT", "M2_OPT", "M3_OPT", "M4_BASE", "M4_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]:
    c_lat, c_usd = [], []
    for eng in ENGINES:
        rec = p_map.get((sp, eng))
        if rec:
            star = "*" if rec["pareto_optimal"] == "True" else ""
            c_lat.append(f"{float(rec['med_s']):.2f}s{star}")
            c_usd.append(f"\\${float(rec['total_usd']):.4f}")
        else:
            c_lat.append("--"); c_usd.append("--")
    t4_lines.append(f"\\texttt{{{tex_esc(sp)}}} & " + " & ".join(c_lat) + " & " + " & ".join(c_usd) + r" \\")

(TBL_DIR / "tab4_100m_finops_pareto.tex").write_text(r"""\begin{table*}[!t]
\centering
\caption{Empirical $10^8$-Row ($100\text{M}$) Median Latency and Amortized Cloud FinOps Cost (\texttt{n2d-standard-8} + $500\text{ GB pd-ssd}$, Including 30-Day Compressed Storage on \texttt{M7}; $*$ Marks Non-Dominated 2D Pareto-Optimal Engines).}
\label{tab:finops100m}
\scriptsize
\setlength{\tabcolsep}{3.2pt}
\begin{tabular}{l|rrrrr|rrrrr}
\toprule
\textbf{Spec} & \multicolumn{5}{c|}{\textbf{Median Execution Latency at $10^8$ Rows}} & \multicolumn{5}{c}{\textbf{Cloud FinOps Batch + 30d Storage Cost (USD)}} \\
 & PG17 & MySQL & MariaDB & ClickH. & DuckDB & PG17 & MySQL & MariaDB & ClickH. & DuckDB \\
\midrule
""" + "\n".join(t4_lines) + r"""
\bottomrule
\end{tabular}
\end{table*}
""", encoding="utf-8")

# Table V: Out-of-Sample TPC-H SF=1 Across 3 Architectures (450 runs)
q_col_tpch = next(c for c in ("query_id", "spec", "tpch_query") if c in tpch_envs["ONPREM"][0])
tpch_grp = collections.defaultdict(list)
q_names = sorted({r[q_col_tpch] for r in tpch_envs["ONPREM"]})
for env, rlist in tpch_envs.items():
    for r in rlist:
        tpch_grp[(env, r[q_col_tpch], r["engine"])].append(float(r["elapsed_s"]))

t5_lines = []
for qn in q_names:
    row_c = [f"\\texttt{{{tex_esc(qn)}}}"]
    for eng in ENGINES:
        v_on = float(np.median(tpch_grp[("ONPREM", qn, eng)]))
        v_nd = float(np.median(tpch_grp[("N2D_AMD", qn, eng)]))
        row_c.append(f"{v_on:.2f}/{v_nd:.2f}s")
    t5_lines.append(" & ".join(row_c) + r" \\")

(TBL_DIR / "tab5_tpch_sf1.tex").write_text(r"""\begin{table}[!t]
\centering
\caption{Out-of-Sample TPC-H ($\text{SF}=1$, $450$ Total Runs) Median Latency: On-Premise / GCE \texttt{n2d-standard-8} (Seconds).}
\label{tab:tpch}
\scriptsize
\setlength{\tabcolsep}{2.8pt}
\begin{tabular}{l|rrrrr}
\toprule
\textbf{Query} & \textbf{PG17} & \textbf{MySQL} & \textbf{MariaDB} & \textbf{ClickH.} & \textbf{DuckDB} \\
\midrule
""" + "\n".join(t5_lines) + r"""
\bottomrule
\end{tabular}
\end{table}
""", encoding="utf-8")

# Table VI: Concurrency Scaling C=1 vs C=8 Across Environments (450 runs)
c_qps = {(r["env"], r["engine"], r["workload_mode"], int(r["concurrency_c"])): (float(r["median_qps"]), float(r["median_p95_ms"])) for r in conc_rows}
wmodes = sorted({r["workload_mode"] for r in conc_rows})
t6_lines = []
for wm in wmodes:
    for cl in (1, 8):
        row_c = [f"\\texttt{{{tex_esc(wm)}}} ($C={cl}$)"]
        for eng in ENGINES:
            qps_on, _ = c_qps.get(("ONPREM", eng, wm, cl), (0.0, 0.0))
            qps_nd, _ = c_qps.get(("N2D_AMD", eng, wm, cl), (0.0, 0.0))
            row_c.append(f"{qps_on:.1f}/{qps_nd:.1f}")
        t6_lines.append(" & ".join(row_c) + r" \\")

(TBL_DIR / "tab6_concurrency.tex").write_text(r"""\begin{table}[!t]
\centering
\caption{Multi-Client Concurrency Throughput (QPS: On-Premise / GCE AMD N2D) at $C=1$ and $C=8$ ($450$ Total Runs).}
\label{tab:concurrency}
\scriptsize
\setlength{\tabcolsep}{2.6pt}
\begin{tabular}{l|rrrrr}
\toprule
\textbf{Mode ($C$)} & \textbf{PG17} & \textbf{MySQL} & \textbf{MariaDB} & \textbf{ClickH.} & \textbf{DuckDB} \\
\midrule
""" + "\n".join(t6_lines) + r"""
\bottomrule
\end{tabular}
\end{table}
""", encoding="utf-8")

# Table VII: Cross-Architecture Rank Stability & Cloud VM Cost Reconciliation
sp_d = bill_data["cross_arch_spearman"]
b_n2 = bill_data["GCE_N2_INTEL_PDSSD"]
b_nd = bill_data["GCE_N2D_AMD_PDSSD"]

(TBL_DIR / "tab7_cross_arch_billing.tex").write_text(f"""\\begin{{table}}[!t]
\\centering
\\caption{{Cross-Architecture Rank Correlation ($N={sp_d['ONPREM_vs_N2_INTEL']['n_cells']}$ Paired Cells) and Dual-Cloud GCE Billing Window Summary.}}
\\label{{tab:cross_billing}}
\\scriptsize
\\setlength{{\\tabcolsep}}{{3.5pt}}
\\begin{{tabular}}{{lrrr}}
\\toprule
\\textbf{{Architecture Pair / Cloud Instance}} & \\textbf{{Spearman $\\rho$}} & \\textbf{{Kendall $\\tau$}} & \\textbf{{Ratio / Cost}} \\\\
\\midrule
On-Premise vs.\\ GCE Intel \\texttt{{n2-standard-8}} & {sp_d['ONPREM_vs_N2_INTEL']['spearman_rho']:.4f} & {sp_d['ONPREM_vs_N2_INTEL']['kendall_tau']:.4f} & {sp_d['ONPREM_vs_N2_INTEL']['median_latency_ratio_b_over_a']:.3f}$\\times$ \\\\
On-Premise vs.\\ GCE AMD \\texttt{{n2d-standard-8}} & {sp_d['ONPREM_vs_N2D_AMD']['spearman_rho']:.4f} & {sp_d['ONPREM_vs_N2D_AMD']['kendall_tau']:.4f} & {sp_d['ONPREM_vs_N2D_AMD']['median_latency_ratio_b_over_a']:.3f}$\\times$ \\\\
GCE Intel N2 vs.\\ GCE AMD N2D & {sp_d['N2_INTEL_vs_N2D_AMD']['spearman_rho']:.4f} & {sp_d['N2_INTEL_vs_N2D_AMD']['kendall_tau']:.4f} & {sp_d['N2_INTEL_vs_N2D_AMD']['median_latency_ratio_b_over_a']:.3f}$\\times$ \\\\
\\midrule
GCE \\texttt{{n2-standard-8}} ({b_n2['runs']} runs, {b_n2['active_vm_window_hr']:.2f}h) & \\multicolumn{{2}}{{l}}{{Pure SQL: {b_n2['pure_kernel_s']/60.0:.1f}m (\\${b_n2['pure_kernel_usd']:.2f})}} & Win: \\${b_n2['modeled_vm_window_usd']:.2f} \\\\
GCE \\texttt{{n2d-standard-8}} ({b_nd['runs']} runs, {b_nd['active_vm_window_hr']:.2f}h) & \\multicolumn{{2}}{{l}}{{Pure SQL: {b_nd['pure_kernel_s']/60.0:.1f}m (\\${b_nd['pure_kernel_usd']:.2f})}} & Win: \\${b_nd['modeled_vm_window_usd']:.2f} \\\\
\\bottomrule
\\end{{tabular}}
\\end{{table}}
""", encoding="utf-8")

# --- 3. Expanded Verified Bibliography (20+ Scholarly References incl. 7 IEEE TCC Papers) ---
bib_full = r"""@article{rajput2024spark,
  author  = {Rajput, Kamran Yaseen and Li, Xiaoping and Zhang, Jinquan and Lakhan, Abdullah},
  title   = {A Novel Scheduling Approach for {Spark} Workflow Tasks With Deadline and Uncertain Performance in Multi-Cloud Networks},
  journal = {IEEE Transactions on Cloud Computing},
  volume  = {12},
  number  = {4},
  pages   = {1145--1157},
  year    = {2024},
  doi     = {10.1109/TCC.2024.3449771}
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
@article{liu2023placement,
  author  = {Liu, Ji and Mo, Lei and Yang, Sijia and Zhou, Jingbo and Ji, Shilei and Xiong, Haoyi and Dou, Dejing},
  title   = {Data Placement for Multi-Tenant Data Federation on the Cloud},
  journal = {IEEE Transactions on Cloud Computing},
  volume  = {11},
  number  = {2},
  pages   = {1414--1429},
  year    = {2023},
  doi     = {10.1109/TCC.2021.3136577}
}
@article{zhang2022mark,
  author  = {Zhang, Chengliang and Yu, Minchen and Wang, Wei and Yan, Feng},
  title   = {Enabling Cost-Effective, {SLO}-Aware Machine Learning Inference Serving on Public Cloud},
  journal = {IEEE Transactions on Cloud Computing},
  volume  = {10},
  number  = {3},
  pages   = {1765--1779},
  year    = {2022},
  doi     = {10.1109/TCC.2020.3006751}
}
@article{yu2022microscaler,
  author  = {Yu, Guangba and Chen, Pengfei and Zheng, Zibin},
  title   = {Microscaler: Cost-Effective Scaling for Microservice Applications in the Cloud With an Online Learning Approach},
  journal = {IEEE Transactions on Cloud Computing},
  volume  = {10},
  number  = {2},
  pages   = {1100--1116},
  year    = {2022},
  doi     = {10.1109/TCC.2020.2985352}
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
@article{hashem2015rise,
  author  = {Hashem, Ibrahim Abaker Targio and Yaqoob, Ibrar and Anuar, Nor Badrul and Gani, Abdullah and Khan, Samee Ullah and Ilyas, Sofi},
  title   = {The Rise of ``Big Data'' on Cloud Computing: Review and Open Research Issues},
  journal = {Information Systems},
  volume  = {47},
  pages   = {98--115},
  year    = {2015},
  doi     = {10.1016/j.is.2014.07.006}
}
@article{sivarajah2017critical,
  author  = {Sivarajah, Uthayasankar and Kamal, Muhammad Mustafa and Irani, Zahir and Weerakkody, Vishanth},
  title   = {Critical Analysis of Big Data Challenges and Analytical Methods},
  journal = {Journal of Business Research},
  volume  = {70},
  pages   = {263--286},
  year    = {2017},
  doi     = {10.1016/j.jbusres.2016.08.001}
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
(SUB_DIR / "references.bib").write_text(bib_full, encoding="utf-8")

# --- 4. Write Expanded 8-Section IEEEtran Regular Paper (main.tex) ---
main_full = r"""\documentclass[10pt,journal,compsoc]{IEEEtran}
\ifCLASSOPTIONcompsoc
  \usepackage[nocompress]{cite}
\else
  \usepackage{cite}
\fi
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage{amsmath,amsfonts,amssymb}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage{multirow}
\usepackage{xcolor}
\usepackage{microtype}
\usepackage{xurl}
\usepackage[colorlinks=true,linkcolor=blue!70!black,citecolor=blue!70!black,urlcolor=blue!70!black]{hyperref}

\input{finops_v2_verified_macros.tex}

\sloppy
\emergencystretch=3em

\markboth{IEEE TRANSACTIONS ON CLOUD COMPUTING}%
{Noiumkar: PLSQL-FINOPS Empirical Cost--Performance and Cross-Architecture Cloud Benchmark}

\begin{document}

\title{PLSQL-FINOPS: Empirical Cost--Performance and Cross-Architecture Benchmarking of Five Open-Source Database Engines Across On-Premise and Dual-Architecture Google Cloud}

\author{Preecha~Noiumkar%
\IEEEcompsocitemizethanks{\IEEEcompsocthanksitem P. Noiumkar is with the Department of Information Technology, Faculty of Informatics, Mahasarakham University, Kham Riang, Kantharawichai, Maha Sarakham 44150, Thailand. E-mail: preecha.n@msu.ac.th.}%
\thanks{This research project was financially supported by Mahasarakham University. Reproducible container manifests, benchmark harnesses, raw telemetry CSVs, and SHA-256 audit files are publicly archived at \texttt{https://github.com/preecha-msu/PLSQL-FINOPS}.}}

\IEEEtitleabstractindextext{%
\begin{abstract}
Enterprises migrating batch relational and analytical workloads ($10^5$ to $10^8$ rows) onto public clouds face complex Cloud FinOps trade-offs spanning compute runtime, buffer-pool eviction, physical storage compression, concurrency, and processor microarchitecture. We present \textbf{PLSQL-FINOPS}, a reproducible empirical benchmark and Cloud FinOps evaluation of \FinOpsEngineCount{} open-source database engines---PostgreSQL~17.12, MySQL~8.4.9, MariaDB~12.3 (\texttt{ORACLE} mode), ClickHouse~24.8, and DuckDB~2.0---across seven workload modules (\texttt{M1}--\texttt{M7}), out-of-sample TPC-H ($\text{SF}=1$), multi-client concurrency ($C \in \{1,4,8\}$), and scale tiers up to $10^8$ rows. All \FinOpsTotalRuns{} real executions (\FinOpsOnPremRuns{} on-premise and \FinOpsCloudTotalRuns{} across Google Compute Engine \texttt{n2-standard-8} Intel Cascade Lake and \texttt{n2d-standard-8} AMD EPYC Milan instances with \texttt{500~GB pd-ssd} in \texttt{asia-southeast1-b}) enforce locked $16.0\text{ GiB}$ memory budgets, durable \texttt{fsync}, and SHA-256 verification. Paired Wilcoxon tests with Holm--Bonferroni correction confirm significant refactoring speedups up to $103.7\times$ at $500\text{K}$ rows and $20.9\times$ on $10^8$-row dirty-data transformations, while ClickHouse and DuckDB compress $10^8$-row footprints by $94.4\%$ and $71.6\%$. Cross-architecture rankings remain highly stable across \FinOpsCrossArchCells{} cells (Spearman $\rho = \FinOpsRhoOnPremIntel{}$ on-premise vs.\ Intel N2; $\rho = \FinOpsRhoOnPremAmd{}$ vs.\ AMD N2D; $\rho = \FinOpsRhoIntelAmd{}$ Intel vs.\ AMD).
\end{abstract}

\begin{IEEEkeywords}
Cloud FinOps, empirical database benchmark, columnar vs.\ row-store execution, storage compression, cross-architecture cloud evaluation.
\end{IEEEkeywords}}

\maketitle
\IEEEdisplaynontitleabstractindextext
\IEEEpeerreviewmaketitle

\IEEEraisesectionheading{\section{Introduction}\label{sec:intro}}
\IEEEPARstart{M}{onetary} cost predictability and execution efficiency are primary architectural concerns when modernizing enterprise relational and procedural data pipelines onto public cloud infrastructures \cite{zhou2014transformation,ferretti2014qos,wang2023reproducible}. While petabyte-scale unstructured pipelines rely on distributed multi-cloud Spark schedulers and decoupled data lakehouses \cite{rajput2024spark,harby2025datalakehouse}, operational batch workloads in banking, telecommunications, healthcare, and public-sector systems predominantly process $10^5$ to $10^8$ structured or semi-structured rows per batch \cite{hashem2015rise,sivarajah2017critical}. Migrating such workloads to zero-license open-source database engines eliminates proprietary core-licensing fees, yet elastic cloud expenditure remains governed by wall-clock instance hours, storage I/O amplification, network egress, and monthly persistent SSD footprint \cite{yu2022microscaler,zhang2022mark,liu2023placement}.

Existing cloud database studies largely examine macro-level workflow scheduling \cite{zhou2014transformation,rajput2024spark}, isolated procedural compilation \cite{duta2020compiling,myalapalli2015high}, or single-engine analytical microbenchmarks \cite{raasveldt2019duckdb,schulze2024clickhouse}. Practitioners lack a controlled, multi-architecture empirical benchmark comparing modern row-oriented transactional engines (PostgreSQL~17, MySQL~8.4, and MariaDB~12.3 operating in \texttt{sql\_mode='ORACLE'}) against vectorized columnar engines (ClickHouse~24.8 and DuckDB~2.0) under identical memory and durability constraints across local NVMe and dual-vendor cloud virtual machines.

\begin{figure*}[!t]
\centering
\includegraphics[width=0.98\textwidth]{figures/fig0_workflow_5engines_dualcloud.pdf}
\caption{End-to-end \textbf{PLSQL-FINOPS} experimental architecture spanning canonical data generation ($10^5$--$10^8$ rows), strict $16.0\text{ GiB}$ ceteris paribus parity controls, five open-source database engines, and dual-architecture Google Cloud (\texttt{n2-standard-8} Intel vs.\ \texttt{n2d-standard-8} AMD) FinOps auditing.}
\label{fig:workflow}
\end{figure*}

Following Design Science Research \cite{hevner2004design} and formal taxonomy development \cite{nickerson2013method}, this paper makes four contributions (Fig.~\ref{fig:workflow}):
\begin{enumerate}
  \item \textbf{Two-Dimensional Procedural-to-FinOps Taxonomy:} We formalize seven workload modules (\texttt{M1}--\texttt{M7}) mapping procedural vs.\ set-based batching, data gravity, JSON/Parquet analytics, dirty-data/PII routing, parallel aggregation, Zipfian skewed joins, and physical compression to cloud billing primitives (Table~\ref{tab:taxonomy}).
  \item \textbf{Multi-Day & Dual-Cloud Empirical Corpus (\FinOpsTotalRuns{} Runs):} We execute \FinOpsOnPremRuns{} on-premise runs up to $10^8$ rows and \FinOpsCloudTotalRuns{} cloud parity runs split across Intel Cascade Lake (\texttt{n2-standard-8}) and AMD EPYC Milan (\texttt{n2d-standard-8}) with \texttt{500~GB pd-ssd}.
  \item \textbf{Out-of-Sample & Concurrency Generalization:} Beyond \texttt{M1}--\texttt{M7}, we evaluate six TPC-H ($\text{SF}=1$) analytical/refresh workloads ($450$ runs) and multi-client concurrency ($C \in \{1,4,8\}$, $450$ runs).
  \item \textbf{Parametric Cloud FinOps & Pareto Frontiers:} We derive 2D latency-versus-cost Pareto frontiers at $10^8$ rows and quantify cross-architecture rank stability across \FinOpsCrossArchCells{} paired cells.
\end{enumerate}

\input{tables/tab1_taxonomy_parity.tex}

\section{Related Work and Cloud FinOps Formulation}\label{sec:related}
Cloud cost optimization research in \textit{IEEE Transactions on Cloud Computing} has established transformation-based workflow monetary optimization \cite{zhou2014transformation}, multi-user cloud SQL service architectures \cite{ferretti2014qos}, SLO-aware batching and autoscaling \cite{yu2022microscaler,zhang2022mark}, data placement for cloud federation \cite{liu2023placement}, and reproducible containerized cloud analytics \cite{wang2023reproducible}. Concurrently, database systems research has demonstrated major execution gains by lifting procedural PL/SQL loops into set-oriented relational plans \cite{duta2020compiling,myalapalli2015high,karagiannis2013scheduling} and by adopting vectorized columnar execution in embeddable (DuckDB \cite{raasveldt2019duckdb}) and server-grade (ClickHouse \cite{schulze2024clickhouse}) engines, as well as variety-aware JSON processing \cite{gallinucci2019approximate}.

To connect database kernel telemetry to cloud unit economics, let a workload execution record $\mathbf{r} = \langle t_{\mathrm{elap}}, t_{\mathrm{cpu}}, M_{\mathrm{rss}}, D_{\mathrm{disk}}, V_{\mathrm{egr}} \rangle$ denote wall-clock latency (seconds), container cgroup CPU time, peak memory, persistent table footprint (MB), and external wire egress (MB). On a dedicated cloud VM of hourly compute rate $R_{\mathrm{vm}}^{(a)}$ for architecture $a \in \{\text{Intel-N2}, \text{AMD-N2D}\}$ with attached SSD capacity $S_{\mathrm{ssd}}$ (GB) billed at monthly rate $R_{\mathrm{ssd}}$ (amortized over $730\text{ hr/mo}$), the all-in hourly testbed rate is:
\begin{equation}\label{eq:hourly}
R_{\mathrm{all\text{-}in}}^{(a)} = R_{\mathrm{vm}}^{(a)} + \frac{S_{\mathrm{ssd}} R_{\mathrm{ssd}} + S_{\mathrm{boot}} R_{\mathrm{boot}}}{730}.
\end{equation}
For a batch transformation executing in $t_{\mathrm{elap}}$ seconds and retaining compressed output volume $D_{\mathrm{disk}}$ (MB) over horizon $H_{\mathrm{ret}}$ months with external egress rate $R_{\mathrm{egr}}$ (\$/GB), total workload FinOps cost is:
\begin{equation}\label{eq:finops}
C_{\mathrm{FinOps}}^{(a)}(\mathbf{r}) = R_{\mathrm{all\text{-}in}}^{(a)} \cdot \frac{t_{\mathrm{elap}}}{3600} + \frac{D_{\mathrm{disk}}}{1024} R_{\mathrm{ssd}} H_{\mathrm{ret}} + \frac{V_{\mathrm{egr}}}{1024} R_{\mathrm{egr}}.
\end{equation}
In Google Cloud \texttt{asia-southeast1} (Singapore), published on-demand rates yield $R_{\mathrm{all\text{-}in}}^{(\text{Intel-N2})} = \$0.5737/\text{hr}$ ($R_{\mathrm{vm}} = \$0.44264/\text{hr}$) and $R_{\mathrm{all\text{-}in}}^{(\text{AMD-N2D})} = \$0.5165/\text{hr}$ ($R_{\mathrm{vm}} = \$0.38536/\text{hr}$, a $10.0\%$ all-in hourly discount on AMD EPYC).

\section{Experimental Design and Ceteris Paribus Controls}\label{sec:design}
All five open-source engines are deployed via digest-pinned Docker containers (\texttt{@sha256}) with cgroup limits locking container memory and tuning internal memory pools to exactly $16.0\text{ GiB}$ (\texttt{shared\_buffers}+\texttt{work\_mem} budget in PostgreSQL~17.12; \texttt{innodb\_buffer\_pool\_size=16G} in MySQL~8.4.9 and MariaDB~12.3 with \texttt{sql\_mode=ORACLE}; \texttt{max\_server\_memory\_usage=16G} in ClickHouse~24.8; \texttt{memory\_limit='16GB'} and \texttt{threads=8} in DuckDB~2.0). Full ACID durability (\texttt{fsync=on}, \texttt{innodb\_flush\_log\_at\_trx\_commit=1}, \texttt{sync\_binlog=1}) is enforced across all transactional engines, and only a single engine container runs at any instant to eliminate cross-daemon CPU or I/O contention.

Datasets are synthesized deterministically from fixed seeds with $80/20$ Zipfian key skew across $50{,}000$ master accounts and $5\%$ injected dirty/malformed records in \texttt{M4}. Every execution verifies row counts and exact financial decimal checksums before recording cgroup v2 CPU, memory, and storage telemetry.

\input{tables/tab2_core500k_3envs.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.95\textwidth]{figures/fig1_core500k_5engines_speedup.pdf}
\caption{Core $500\text{K}$-row optimization speedup (\texttt{\_BASE} / \texttt{\_OPT}, log scale) across five open-source engines and seven modules (\texttt{M1}--\texttt{M7}) on-premise ($N=10$ randomized blocks per cell).}
\label{fig:core_speedup}
\end{figure*}

\section{Core 500K Statistical Evaluation Across Three Architectures}\label{sec:core}
To guard against temporal drift and cache ordering bias, the Core $500\text{K}$ campaign executes $10$ randomized block repetitions across all $72$ engine--variant cells in each environment ($720 \times 3 = 2{,}160$ runs; Table~\ref{tab:core500k} and Fig.~\ref{fig:core_speedup}), spanning multi-day execution on-premise alongside dedicated cloud runs on GCE \texttt{n2-standard-8} and \texttt{n2d-standard-8}.

Because two-sided paired Wilcoxon signed-rank tests at $N=10$ have a discrete minimum raw $p$-value of $2/2^{10} = 0.001953$ \cite{wilcoxon1945individual}, we apply Holm--Bonferroni step-down correction \cite{holm1979simple} both per engine family ($m=7$ modules, minimum adjusted $p_{\mathrm{Holm}} = 0.0137$) and pooled across all three architectures ($N=30$ paired observations per cell, global $m=35$). Statistically significant improvements ($p_{\mathrm{Holm}} < 0.05$) hold for \FinOpsCoreSigOnPrem{} cells on-premise (all with disjoint 95\% bootstrap confidence intervals), \FinOpsCoreSigIntel{} on Intel N2, \FinOpsCoreSigAmd{} on AMD N2D, and \FinOpsPooledSigThirtyFive{} globally under pooled $35$-test correction. Vectorized bulk ingestion (\texttt{M1}) yields speedups of $103.7\times$ on DuckDB and $11.4\times$ on ClickHouse on-premise ($17.8\times$ and $9.3\times$ on AMD N2D), while co-located aggregation (\texttt{M2}) accelerates MySQL~8.4 by $16.0\times$ on-premise and MariaDB~12.3 by $7.9\times$ on AMD N2D.

\section{Multi-Scale Trajectory Up to $10^8$ Rows and Cloud FinOps Frontiers}\label{sec:multiscale}
Scaling across $10^6$, $10^7$, $5 \times 10^7$, and $10^8$ rows ($624$ on-premise runs plus $624$ dual-cloud runs at $10^6$--$10^7$ rows; Tables~\ref{tab:multiscale}--\ref{tab:finops100m} and Figs.~\ref{fig:100m_lat}--\ref{fig:pareto}) exposes a sharp regime transition once working sets exceed the $16.0\text{ GiB}$ buffer budget.

\input{tables/tab3_multiscale_trajectory.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.95\textwidth]{figures/fig3_100m_latency_5engines.pdf}
\caption{Execution latency at $10^8$ rows ($100\text{M}$) across optimized modules (\texttt{M1\_OPT}--\texttt{M7\_OPT}) under a locked $16.0\text{ GiB}$ memory budget.}
\label{fig:100m_lat}
\end{figure*}

\input{tables/tab4_100m_finops_pareto.tex}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.95\textwidth]{figures/fig4_m4_speedup_and_m7_storage_100m.pdf}
\caption{Out-of-buffer regime at $10^8$ rows: (a)~\texttt{M4} dirty-data and SHA-256 PII masking speedup (\texttt{M4\_BASE}/\texttt{M4\_OPT}); (b)~\texttt{M7} physical storage footprint (MB) before and after native compression.}
\label{fig:m4_m7}
\end{figure*}

\textbf{InnoDB Undo/Eviction Thrashing vs.\ Single-Pass Set Routing (\texttt{M4} at $10^8$ Rows):} Executing two-pass in-place \texttt{DELETE}/\texttt{UPDATE} (\texttt{M4\_BASE}) over $10^8$ dirty rows triggers severe B+Tree random page eviction and undo-log amplification in MariaDB ($7{,}507.81\text{ s}$, $\$1.0771$/batch) and MySQL ($8{,}742.71\text{ s}$, $\$1.2542$/batch). Refactoring into single-pass set routing with inline SHA-256 masking (\texttt{M4\_OPT}) accelerates MariaDB by $20.91\times$ ($358.98\text{ s}$), PostgreSQL~17 by $3.34\times$ ($670.32 \rightarrow 200.65\text{ s}$), MySQL~8.4 by $2.39\times$, and DuckDB by $2.20\times$ ($40.20\text{ s}$, $\$0.0058$/batch; Fig.~\ref{fig:m4_m7}a).

\textbf{Columnar vs.\ Row-Page Compression (\texttt{M7}):} At $10^8$ rows (Fig.~\ref{fig:m4_m7}b), ClickHouse \texttt{ZSTD} reduces persistent disk usage from $5{,}342.8\text{ MB}$ to $297.0\text{ MB}$ ($-94.4\%$) in $37.65\text{ s}$, lowering combined compute plus 30-day \texttt{pd-ssd} retention cost from $\$0.9806$ to $\$0.0596$ ($-93.9\%$). DuckDB achieves $1{,}679.5\text{ MB}$ ($-71.6\%$) in $12.07\text{ s}$ ($\$0.3084$). Conversely, InnoDB page compression in MySQL and MariaDB saves $61.5\%$--$62.0\%$ disk space but inflates write latency to $1{,}471.70\text{ s}$ and $1{,}879.37\text{ s}$, whereas PostgreSQL~17 heap storage shows negligible compression on fixed-width numeric/timestamp tuples ($7{,}659.5\text{ MB}$) because TOAST targets oversized varlena attributes.

\begin{figure}[!t]
\centering
\includegraphics[width=\columnwidth]{figures/fig5_finops_2d_pareto_100m.pdf}
\caption{Two-dimensional Cloud FinOps cost--latency distribution across optimized $10^8$-row workloads.}
\label{fig:pareto}
\end{figure}

\section{Out-of-Sample TPC-H, Concurrency, and Cross-Architecture Parity}\label{sec:generalization}
\textbf{Out-of-Sample TPC-H ($\text{SF}=1$):} Across $450$ executions of \texttt{Q1}, \texttt{Q3}, \texttt{Q5}, \texttt{Q6}, \texttt{Q12}, and bulk refresh \texttt{RF1} ($\approx 6 \times 10^6$ \texttt{lineitem} rows; Table~\ref{tab:tpch}), vectorized columnar engines consistently outperform row stores by $10\times$--$60\times$ on scan- and join-heavy queries while maintaining identical financial checksums across all three hardware platforms.

\input{tables/tab5_tpch_sf1.tex}

\textbf{Multi-Client Concurrency ($C \in \{1,4,8\}$):} Across $450$ concurrency sessions (Table~\ref{tab:concurrency} and Fig.~\ref{fig:conc}), ClickHouse and PostgreSQL~17 scale throughput smoothly from $C=1$ to $C=8$ concurrent readers/mixed sessions, whereas DuckDB excels in single-writer analytical throughput but serializes concurrent write transactions under optimistic MVCC conflict handling.

\input{tables/tab6_concurrency.tex}

\begin{figure}[!t]
\centering
\includegraphics[width=\columnwidth]{figures/fig6_concurrency_scaling_qps.pdf}
\caption{Multi-client concurrency throughput scaling ($C \in \{1,4,8\}$) across five open-source engines.}
\label{fig:conc}
\end{figure}

\begin{figure*}[!t]
\centering
\includegraphics[width=0.96\textwidth]{figures/fig2_cross_arch_spearman_alignment.pdf}
\caption{Cross-architecture latency rank preservation across \FinOpsCrossArchCells{} paired workload cells spanning On-Premise NVMe, GCE \texttt{n2-standard-8} (Intel Cascade Lake), and GCE \texttt{n2d-standard-8} (AMD EPYC Milan).}
\label{fig:spearman}
\end{figure*}

\input{tables/tab7_cross_arch_billing.tex}

\textbf{Cross-Architecture Rank Stability and Dual-Cloud Economics:} Across all \FinOpsCrossArchCells{} shared engine--workload cells spanning Core $500\text{K}$, Multi-Scale ($1\text{M}$/$10\text{M}$), TPC-H, and Concurrency (Table~\ref{tab:cross_billing} and Fig.~\ref{fig:spearman}), rank ordering is strongly preserved between On-Premise and Intel N2 ($\rho = \FinOpsRhoOnPremIntel{}$, $p = 4.52 \times 10^{-62}$), On-Premise and AMD N2D ($\rho = \FinOpsRhoOnPremAmd{}$, $p = 1.34 \times 10^{-40}$), and especially between Intel Cascade Lake and AMD EPYC Milan ($\rho = \FinOpsRhoIntelAmd{}$, Kendall $\tau = 0.7825$, $p = 1.41 \times 10^{-94}$). Notably, GCE \texttt{n2d-standard-8} delivers slightly faster median execution than \texttt{n2-standard-8} (median latency ratio $0.991\times$) at a $10.0\%$ lower all-in hourly rate, completing its $1{,}332$-run cloud campaign within \FinOpsAmdWindowUSD{} versus \FinOpsIntelWindowUSD{} on Intel N2 before automated resource teardown.

\section{Threats to Validity}\label{sec:threats}
First, \textit{internal validity} is protected via single-container isolation, cgroup $16.0\text{ GiB}$ memory caps, OS page-cache drops, durable \texttt{fsync}, and randomized block execution; however, cloud multi-tenant `pd-ssd` network storage introduces higher tail variance than dedicated local NVMe, reducing single-environment $N=10$ Wilcoxon power on fast sub-second queries (mitigated via pooled $N=30$ cross-architecture tests and bootstrap CIs). Second, regarding \textit{external validity}, all experiments evaluate single-node $8$-vCPU deployments up to $10^8$ rows; distributed sharded ClickHouse clusters, cloud-managed DBaaS offerings (e.g., Cloud SQL, AlloyDB), and multi-terabyte lakehouses represent distinct operational regimes. Third, all five evaluated systems are open-source engines; proprietary commercial engines with specialized storage offload hardware fall outside this open-source parity scope.

\section{Conclusion and Future Work}\label{sec:conclusion}
\textbf{PLSQL-FINOPS} provides a cryptographically verified \FinOpsTotalRuns{}-run empirical benchmark across five open-source database engines on local NVMe and dual-architecture Google Cloud VMs. Combining single-pass set refactoring with vectorized columnar execution and \texttt{ZSTD} compression yields up to two orders of magnitude reductions in cloud batch cost and storage footprint, while AMD EPYC (\texttt{n2d-standard-8}) strictly dominates Intel Cascade Lake (\texttt{n2-standard-8}) on price--performance ($\rho = \FinOpsRhoIntelAmd{}$, $0.991\times$ median latency at $10\%$ lower hourly cost). Future work will extend the harness to ARM64 cloud instances (\texttt{c4a}/\texttt{t2a}) and distributed multi-node lakehouse query engines.

% Hard float flush barrier guaranteeing 100% of Figures and Tables finish strictly BEFORE Acknowledgments & References
\clearpage

\section*{Acknowledgments}
This research project was financially supported by Mahasarakham University.

\bibliographystyle{IEEEtran}
\bibliography{references}

\end{document}
"""
(SUB_DIR / "main.tex").write_text(main_full, encoding="utf-8")

# Check abstract word count (strictly <= 200 words)
abs_m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", main_full, re.S)
clean_abs = re.sub(r"\\[a-zA-Z]+\{\}|\\[a-zA-Z]+|\{|\}|~|---|\$", " ", abs_m.group(1))
abs_words = len(clean_abs.split())
print(f"=== [3/4] Abstract Word Count = {abs_words} words (IEEE TCC Limit <= 200) ===")

# Compile 3-pass pdflatex + bibtex
miktex_bin = Path(r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64")
pdflatex = str(miktex_bin / "pdflatex.exe") if (miktex_bin / "pdflatex.exe").exists() else "pdflatex"
bibtex   = str(miktex_bin / "bibtex.exe")   if (miktex_bin / "bibtex.exe").exists()   else "bibtex"

for label, cmd in [
    ("pdflatex pass 1", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
    ("bibtex",          [bibtex, "main"]),
    ("pdflatex pass 2", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
    ("pdflatex pass 3", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
]:
    r = subprocess.run(cmd, cwd=str(SUB_DIR), capture_output=True, text=True)
    print(f"  -> {label:<16} : exit={r.returncode}")
    if r.returncode != 0:
        print((r.stdout + "\n" + r.stderr)[-1800:])
        raise SystemExit(r.returncode)

out_pdf = ANA_DIR / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
shutil.copy2(SUB_DIR / "main.pdf", out_pdf)

log_txt = (SUB_DIR / "main.log").read_text(encoding="utf-8", errors="ignore")
undefs  = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "undefined" in ln]
pages_m = re.search(r"Output written on main\.pdf \((\d+) pages", log_txt)
n_pages = int(pages_m.group(1)) if pages_m else -1

print(f"\n=== [4/4] VERIFIED FLOAT & REFERENCES PAGE MAP (Total Pages = {n_pages}, Undefined = {len(undefs)}) ===")
aux_txt = (SUB_DIR / "main.aux").read_text(encoding="utf-8", errors="ignore")
float_pages = []
for m in re.finditer(r"\\newlabel\{((?:fig|tab):[^\}]+)\}\{\{[^\}]*\}\{(\d+)\}", aux_txt):
    pg = int(m.group(2))
    float_pages.append(pg)
    print(f"  {m.group(1):<20} -> Page {pg}")
print(f"  Highest Float Page = Page {max(float_pages)} | Acknowledgments & References Page = Page {n_pages}")

# Repack self-contained Overleaf ZIP
zip_fp = ANA_DIR / "PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip"
with zipfile.ZipFile(zip_fp, "w", zipfile.ZIP_DEFLATED) as zf:
    zf.write(SUB_DIR / "main.tex", arcname="main.tex")
    zf.write(SUB_DIR / "references.bib", arcname="references.bib")
    zf.write(SUB_DIR / "finops_v2_verified_macros.tex", arcname="finops_v2_verified_macros.tex")
    for fpdf in sorted(FIG_DIR.glob("*.pdf")):
        zf.write(fpdf, arcname=f"figures/{fpdf.name}")
    for ttex in sorted(TBL_DIR.glob("*.tex")):
        zf.write(ttex, arcname=f"tables/{ttex.name}")

print(f"\n[READY] PDF : {out_pdf} ({out_pdf.stat().st_size:,} bytes)")
print(f"[READY] ZIP : {zip_fp} ({zip_fp.stat().st_size:,} bytes)")
import csv, re, statistics, subprocess
from collections import defaultdict
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SUB     = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
ONP_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"
GCE_NEW = V2 / "07_experiments_v2/raw_logs/gcp_live_3tier_and_100m_5engines"

def read_csv(p: Path):
    return list(csv.DictReader(p.read_text("utf-8").splitlines()))

def med_by(rows, key_fn, col="elapsed_s"):
    d = defaultdict(list)
    for r in rows:
        d[key_fn(r)].append(float(r[col]))
    return {k: statistics.median(v) for k, v in d.items()}

# Pull exact verified values from CSVs for inline prose consistency
g100 = read_csv(GCE_NEW / "telemetry_gce_100m_5engines_quiesced.csv")
g20  = read_csv(GCE_NEW / "telemetry_gce_3tier_storage_20m.csv")
t10v = read_csv(ONP_DIR / "telemetry_onprem_tpch_sf10_verified_90runs.csv")
wabl = read_csv(ONP_DIR / "telemetry_onprem_wal_redo_and_chunked_dml_ablation.csv")
ooc  = read_csv(ONP_DIR / "telemetry_onprem_outofcore_20m_cgroup_4_8_16gib.csv")

g100_t = med_by(g100, lambda r: (r["engine"], r["spec"]), "elapsed_s")
g100_d = med_by(g100, lambda r: (r["engine"], r["spec"]), "disk_mib")
g20_t  = med_by(g20,  lambda r: (r["tier_storage"], r["spec"], r["engine"]), "elapsed_s")
t10_w  = med_by([r for r in t10v if r["cache_state"] == "WARM"], lambda r: (r["query_id"], r["engine"]), "elapsed_s")
t10_c  = med_by([r for r in t10v if r["cache_state"] == "COLD"], lambda r: (r["query_id"], r["engine"]), "elapsed_s")
w_idx  = {(r["engine"], r["wal_redo_config"], r["dml_pattern"]): r for r in wabl}
o_idx  = {(r["engine"], int(r["mem_gib"]), r["spec"]): r for r in ooc}

main_tex = rf"""\documentclass[10pt,journal,compsoc]{{IEEEtran}}
\ifCLASSOPTIONcompsoc
  \usepackage[nocompress]{{cite}}
\else
  \usepackage{{cite}}
\fi
\usepackage[utf8]{{inputenc}}
\usepackage[T1]{{fontenc}}
\usepackage{{amsmath,amsfonts,amssymb}}
\usepackage{{array}}
\usepackage{{booktabs}}
\usepackage{{multirow}}
\usepackage{{graphicx}}
\usepackage{{xcolor}}
\usepackage{{microtype}}
\usepackage{{xurl}}
\usepackage[colorlinks=true,linkcolor=blue!70!black,citecolor=blue!70!black,urlcolor=blue!70!black]{{hyperref}}

\newcolumntype{{L}}[1]{{>{{\raggedright\arraybackslash}}p{{#1}}}}
\input{{finops_v2_verified_macros.tex}}

\sloppy
\emergencystretch=2.5em
\setcounter{{dbltopnumber}}{{4}}
\setcounter{{topnumber}}{{4}}
\renewcommand{{\dbltopfraction}}{{0.96}}
\renewcommand{{\topfraction}}{{0.96}}
\renewcommand{{\dblfloatpagefraction}}{{0.88}}
\renewcommand{{\textfraction}}{{0.03}}
\setlength{{\textfloatsep}}{{8pt plus 2pt minus 2pt}}
\setlength{{\dbltextfloatsep}}{{8pt plus 2pt minus 2pt}}
\setlength{{\intextsep}}{{6pt plus 2pt minus 2pt}}

\markboth{{PLSQL-FINOPS: EMPIRICAL COST--PERFORMANCE AND CLOUD STORAGE-TIER BENCHMARK}}%
{{Noiumkar: PLSQL-FINOPS Empirical Cost--Performance and Cloud Storage-Tier Benchmark}}

\begin{{document}}

\title{{PLSQL-FINOPS: A Two-Dimensional Taxonomy and Empirical Cost--Performance Benchmark of Five Open-Source Database Engines Up to $10^8$ Rows Across On-Premise and Google Cloud}}

\author{{Preecha~Noiumkar%
\IEEEcompsocitemizethanks{{\IEEEcompsocthanksitem P. Noiumkar is with the Department of Information Technology, Faculty of Informatics, Mahasarakham University, Kham Riang, Kantharawichai, Maha Sarakham 44150, Thailand. E-mail: preecha.n@msu.ac.th.}}%
\thanks{{This research project was financially supported by Mahasarakham University. All digest-pinned container manifests, orchestration scripts, benchmark harnesses, raw telemetry CSVs (\FinOpsGrandTotalRuns{{}} verified executions), and SHA-256 checksums are publicly archived under the MIT License at \texttt{{https://github.com/preecha-msu/PLSQL-FINOPS}}.}}}}

\IEEEtitleabstractindextext{{%
\begin{{abstract}}
Migrating enterprise relational and analytical batch pipelines ($10^5$ to $10^8$ rows) onto public cloud infrastructures requires jointly balancing query execution latency, transaction-log write amplification, virtualized block-storage tiering, multi-client concurrency, and provisioned SSD retention costs. Although open-source engines remove per-core software licensing fees, prior evaluations rarely connect procedural-to-set SQL refactorings and storage-engine mechanics directly to cloud operational expenditure (FinOps). Following Design Science Research and taxonomy synthesis principles, we present \textbf{{PLSQL-FINOPS}}, an empirical benchmark evaluating \FinOpsEngineCount{{}} open-source database engines---PostgreSQL~17.12, MySQL~8.4.9, MariaDB~12.3 (procedural \texttt{{PL/SQL}}-compatibility mode), ClickHouse~24.8, and DuckDB~2.0---across seven workload modules (\texttt{{M1}}--\texttt{{M7}}), checksum-verified TPC-H queries at $\text{{SF}}=1$ ($6\text{{M}}$ rows) and $\text{{SF}}=10$ ($60\text{{M}}$ rows), multi-client concurrency ($C \in \{{1,4,8\}}$), true out-of-core hard-cgroup scaling ($20\text{{M}}$ rows under $4/8/16\text{{ GiB}}$ caps), three Google Compute Engine (GCE) storage tiers (\texttt{{pd-balanced}}, \texttt{{pd-ssd}}, and \texttt{{Local NVMe}}), and quiesced $10^8$-row pipelines across all five engines on live GCE \texttt{{n2d-standard-8}}. Across \FinOpsGrandTotalRuns{{}} SHA-256-verified executions, Holm--Bonferroni Wilcoxon tests and exact stratified signed-rank tests (\FinOpsExactStratSpeedups{{}} cross-platform speedups, \FinOpsExactStratSlowdowns{{}} compression-write slowdowns; median $|r_{{\mathrm{{rb}}}}| = \FinOpsMedianAbsRankBiserial{{}}$) quantify directional effects. Controlled $5\text{{M}}$-row ablations under tuned $2\text{{ GiB}}$ WAL/redo logs show that single-pass CTAS set routing (\texttt{{M4\_OPT}}) outperforms $50\text{{K}}$-row chunked DML by $1.52\times$--$3.12\times$ by reducing WAL/redo volume up to $7.45\times$. On live GCE at $10^8$ rows, DuckDB (\FinOpsGceDkPipeS{{}}) and ClickHouse (\FinOpsGceChPipeS{{}}) execute the seven-module pipeline substantially faster than PostgreSQL (\FinOpsGcePgPipeS{{}}), MySQL (\FinOpsGceMyPipeS{{}}), and MariaDB (\FinOpsGceMaPipeS{{}}), while right-sized elastic storage allocation yields immediate break-even ($H_{{\mathrm{{cal}}}}^{{*}}=0$) for columnar \texttt{{ZSTD(3)}} (\FinOpsChCompressionRatio{{}} on synthetic \texttt{{M7}}; \FinOpsRealTpchChRatio{{}}--\FinOpsRealTpchParqRatio{{}} on $60\text{{M}}$-row \texttt{{TPC-H lineitem}}). Cross-platform rankings remain consistent across \FinOpsCrossArchCells{{}} paired cells (Spearman $\rho = \FinOpsRhoOnPremIntel{{}}$--$\FinOpsRhoIntelAmd{{}}$).
\end{{abstract}}

\begin{{IEEEkeywords}}
Cloud FinOps, open-source database benchmarking, procedural-to-set refactoring, write amplification, cloud block-storage virtualization, columnar vs.\ row-store execution, elastic storage right-sizing.
\end{{IEEEkeywords}}}}

\maketitle
\IEEEdisplaynontitleabstractindextext
\IEEEpeerreviewmaketitle

\IEEEraisesectionheading{{\section{{Introduction}}\label{{sec:intro}}}}
\IEEEPARstart{{O}}{{perational}} batch and analytical data pipelines in financial, telecommunications, healthcare, and public-sector systems routinely process $10^5$ to $10^8$ records ($1\text{{ GB}}$ to $100\text{{ GB}}$ per batch window) \cite{{zhou2014transformation,ferretti2014qos,wang2023reproducible,harby2025datalakehouse}}. When organizations migrate brownfield procedural workloads onto open-source database engines on public Infrastructure-as-a-Service (IaaS) clouds, per-core software license fees disappear, yet cloud operational expenditure remains sensitive to tuple-at-a-time cursor loops, multi-pass write-ahead and redo log amplification, virtualized block-storage IOPS limits, and over-provisioned persistent disks \cite{{karagiannis2013scheduling,duta2020compiling,abadi2013design}}. Concurrently, vectorized analytical engines---including embeddable in-process DuckDB \cite{{raasveldt2019duckdb}} and server-oriented columnar ClickHouse \cite{{schulze2024clickhouse,clickbench2024}}---present architectural alternatives to row-oriented relational database management systems (RDBMSs) such as PostgreSQL, MySQL, and MariaDB.

Despite broad adoption, cloud architects encounter persistent methodological gaps when comparing engines and SQL refactoring patterns. As noted by Raasveldt et al.\ \cite{{raasveldt2018fair}}, Leis et al.\ \cite{{leis2015good}}, and Zeng et al.\ \cite{{zeng2023columnar}}, cross-engine studies can be confounded by asymmetric container memory limits, unquiesced background buffer flushes between randomized runs, untuned default WAL/redo capacities, synthetic low-entropy compression ratios, and cloud cost models that either double-count active disk uptime or overlook that cloud block volumes bill by \emph{{provisioned}} rather than occupied capacity.

Following Design Science Research \cite{{hevner2004design}} and taxonomy development principles \cite{{nickerson2013method}}, we develop and execute \textbf{{PLSQL-FINOPS}} (Fig.~\ref{{fig:workflow}}), investigating three Research Questions:
\begin{{itemize}}
  \item \textbf{{RQ1 (Refactoring Mechanics \& Tuned WAL/Chunked Ablations):}} Across row-store (PostgreSQL~17.12, MySQL~8.4.9, MariaDB~12.3 procedural mode) and vectorized columnar engines (ClickHouse~24.8, DuckDB~2.0), how do seven refactoring modules (\texttt{{M1}}--\texttt{{M7}}) govern latency, WAL/redo amplification (versus tuned $2\text{{ GiB}}$ logs and $50\text{{K/tx}}$ chunked DML), and physical compression from $10^5$ to $10^8$ rows?
  \item \textbf{{RQ2 (Out-of-Core Cgroup Parity, Cloud Storage Tiers, \& $\text{{TPC-H SF}}=10$):}} Do engine trade-offs hold under true out-of-core $20\text{{M}}$-row hard-cgroup caps ($4/8/16\text{{ GiB}}$), across three GCE block-storage virtualization tiers (\texttt{{pd-balanced}}, \texttt{{pd-ssd}}, \texttt{{Local NVMe}}),checksum-verified $60\text{{M}}$-row $\text{{TPC-H SF}}=10$ joins, and multi-client concurrency ($C \in \{{1,4,8\}}$)?
  \item \textbf{{RQ3 (Right-Sized Elastic Cloud FinOps \& Cross-Architecture Parity):}} Under a zero-overlap FinOps formulation distinguishing static over-provisioning from right-sized elastic retention across On-Demand and Committed Use Discounts (CUD), what are the Pareto-optimal engine choices and break-even retention horizons on live Google Cloud at $10^8$ rows?
\end{{itemize}}

\textbf{{Summary of Contributions:}} (1)~A two-dimensional seven-module refactoring taxonomy (\texttt{{M1}}--\texttt{{M7}}) coupled with a column-safe right-sized elastic Cloud FinOps model (Table~\ref{{tab:related}}, Table~\ref{{tab:taxonomy}}, Eqs.~\eqref{{eq:prov}}--\eqref{{eq:psi_terms}}); (2)~A \FinOpsGrandTotalRuns{{}}-run SHA-256-verified corpus reaching $10^8$ quiesced rows across \emph{{all five engines}} on both On-Premise NVMe and live GCE \texttt{{n2d-standard-8}}, plus a $270$-run three-tier cloud storage virtualization study (\texttt{{pd-balanced}}, \texttt{{pd-ssd}}, \texttt{{Local NVMe}}); (3)~Controlled $5\text{{M}}$-row WAL/redo ($128\text{{ MiB}}$ vs.\ $2\text{{ GiB}}$) and $50\text{{K/tx}}$ chunked-DML ablations, $20\text{{M}}$-row out-of-core cgroup scaling, and $60\text{{M}}$-row real-data \texttt{{TPC-H lineitem}} codec evaluations; and (4)~Algebraically consistent geometric-mean and stratified non-parametric inference distilled into a practitioner decision matrix (Table~\ref{{tab:decision}}).

\begin{{figure*}}[!t]
\centering
\includegraphics[width=0.96\textwidth]{{figures/fig1_unified_5engine_dualcloud_workflow.pdf}}
\caption{{End-to-end \textbf{{PLSQL-FINOPS}} architecture across four orthogonal phases (\FinOpsGrandTotalRuns{{}} SHA-256-verified executions spanning five open-source engines up to $10^8$ quiesced rows across On-Premise NVMe and live Google Compute Engine).}}
\label{{fig:workflow}}
\end{{figure*}}

\input{{tables/tab1_related_work_comparison.tex}}
\input{{tables/tab2_hardware_taxonomy_parity.tex}}

\section{{Related Work and Architectural Lineage}}\label{{sec:related}}
Table~\ref{{tab:related}} situates \textbf{{PLSQL-FINOPS}} relative to established database benchmarks, columnar format studies, procedural compilation, and cloud workflow cost models. Decision-support benchmarks such as TPC-H \cite{{tpch2024spec}} and the Join Order Benchmark of Leis et al.\ \cite{{leis2015good}} evaluate relational join optimizers, while ClickBench \cite{{clickbench2024}} and Schulze et al.\ \cite{{schulze2024clickhouse}} benchmark wide-table analytical scans across columnar and row-oriented stores. Zeng et al.\ \cite{{zeng2023columnar}} systematically characterize columnar storage encodings (Parquet, ORC) on real-world distributions, demonstrating that real-data compression ratios typically span $2.5\times$--$6\times$ depending on entropy and dictionary cardinality. However, standard OLAP benchmarks do not evaluate procedural-to-set ETL refactorings, transaction-log write amplification, or cloud block-tier billing mechanics.

Conversely, Duta et al.\ \cite{{duta2020compiling}} and Myalapalli and Totakura \cite{{myalapalli2015high}} demonstrate substantial speedups from compiling imperative PL/SQL or PL/pgSQL loops into set-based SQL, while vectorized execution from MonetDB/X100 \cite{{boncz2005monetdb,abadi2013design}} powers DuckDB \cite{{raasveldt2019duckdb}} and ClickHouse \cite{{schulze2024clickhouse}} alongside semi-structured JSON/Parquet processing \cite{{gallinucci2019approximate,harby2025datalakehouse}}. In cloud economics, Zhou and He \cite{{zhou2014transformation}}, Ferretti et al.\ \cite{{ferretti2014qos}}, Karagiannis et al.\ \cite{{karagiannis2013scheduling}}, and Wang et al.\ \cite{{wang2023reproducible}} model workflow cost--time trade-offs and container reproducibility, yet treat internal storage-engine durability and compression mechanics largely as black boxes. Guided by Raasveldt et al.\ \cite{{raasveldt2018fair}}, our work connects internal kernel telemetry to cloud storage-virtualization and elastic FinOps economics.

\section{{Two-Dimensional Taxonomy and Right-Sized Elastic Cloud FinOps Model}}\label{{sec:finops}}
\subsection{{Architectural Mechanics Across Five Open-Source Engines}}
The five engines span three storage and execution architectures (Table~\ref{{tab:taxonomy}}): (1)~\textbf{{MVCC Heap Row Store (PostgreSQL~17.12)}}, using $8\text{{ KiB}}$ heap pages, non-overwriting MVCC tuple versions, WAL full-page writes after checkpoints, $2\text{{ KiB}}$-threshold TOAST compression, and native \texttt{{PL/pgSQL}}; (2)~\textbf{{Clustered B+Tree Row Stores (MySQL~8.4.9 \& MariaDB~12.3)}}, organizing tables in $16\text{{ KiB}}$ InnoDB clustered indexes backed by undo logs, circular redo logs, and a doublewrite buffer, with MariaDB~12.3 providing native \texttt{{sql\_mode=ORACLE}} procedural \texttt{{PL/SQL}} compatibility; and (3)~\textbf{{Vectorized Columnar Engines (ClickHouse~24.8 \& DuckDB~2.0)}}, where ClickHouse serves immutable sorted \texttt{{MergeTree}} column granules compressed via \texttt{{LZ4}}/\texttt{{ZSTD}} \cite{{schulze2024clickhouse}} and DuckDB executes in-process morsel-driven vectorized pipelines over compressed row groups and external Parquet files \cite{{raasveldt2019duckdb}}.

\subsection{{Zero-Overlap Right-Sized Elastic Cloud FinOps Formulation}}
Two accounting nuances govern cloud database TCO on Google Compute Engine: first, folding attached SSD charges into an hourly compute rate while adding a full 30-day storage charge double-counts disk uptime during job execution; second, cloud block volumes (\texttt{{pd-balanced}}, \texttt{{pd-ssd}}) bill by \emph{{provisioned}} GiB rather than occupied filesystem MiB. Compression reduces storage expenditure only when volumes are elastically right-sized (or within shared multi-table warehouse pools where saved capacity defers volume expansion). For persistent footprint $D_{{\mathrm{{disk}}}}$ (binary MiB, $1\text{{ GiB}}=1024\text{{ MiB}}$) on storage tier $\tau \in \{{\text{{bal}}, \text{{ssd}}, \text{{nvme}}\}}$ with monthly rate $R_{{\mathrm{{stor}}}}^{{(\tau)}}$ ($\$/\text{{GiB-mo}}$) and filesystem/merge safety headroom $\eta = 1.15$, billed retention capacity $P_{{\mathrm{{gib}}}}(D_{{\mathrm{{disk}}}})$ is:
\begin{{equation}}\label{{eq:prov}}
P_{{\mathrm{{gib}}}}(D_{{\mathrm{{disk}}}}) = \begin{{cases}}
P_{{\mathrm{{fixed}}}}, & \text{{static un-resized volume,}}\\
\eta \dfrac{{D_{{\mathrm{{disk}}}}}}{{1024}}, & \text{{right-sized elastic / shared pool,}}
\end{{cases}}
\end{{equation}}
subject to provider minimum volume granularity ($10\text{{ GiB}}$ standalone Persistent Disk). During active job execution ($t_{{\mathrm{{elap}}}}$ seconds on VM architecture $a$, CUD multiplier $\phi_{{\mathrm{{cud}}}} \in \{{1.00, 0.63, 0.45\}}$, scratch disk $P_{{\mathrm{{exec}}}}\text{{ GiB}}$, boot disk $P_{{\mathrm{{boot}}}}=50\text{{ GiB}}$ at $R_{{\mathrm{{boot}}}}=\$0.044/\text{{GiB-mo}}$, $H_{{\mathrm{{mo}}}}=730\text{{ h/mo}}$), the active hourly execution tariff is:
\begin{{equation}}\label{{eq:hourly}}
R_{{\mathrm{{exec}}}}^{{(a,\tau)}}(\phi_{{\mathrm{{cud}}}}) = \phi_{{\mathrm{{cud}}}} R_{{\mathrm{{vm}}}}^{{(a)}} + \frac{{P_{{\mathrm{{exec}}}} R_{{\mathrm{{stor}}}}^{{(\tau)}} + P_{{\mathrm{{boot}}}} R_{{\mathrm{{boot}}}}}}{{H_{{\mathrm{{mo}}}}}}.
\end{{equation}}
Partitioning total calendar horizon $H_{{\mathrm{{cal}}}}$ (months from job start) into disjoint windows $\mathcal{{T}}_{{\mathrm{{cal}}}} = \mathcal{{T}}_{{\mathrm{{exec}}}} \sqcup \mathcal{{T}}_{{\mathrm{{ret}}}}$ ($\mathcal{{T}}_{{\mathrm{{exec}}}} \cap \mathcal{{T}}_{{\mathrm{{ret}}}} = \emptyset$), execution cost and post-job retention cost sum without temporal overlap ($C_{{\mathrm{{total}}}} = C_{{\mathrm{{exec}}}} + C_{{\mathrm{{ret}}}}$):
\begin{{equation}}\label{{eq:exec}}
C_{{\mathrm{{exec}}}}^{{(a,\tau)}}(\mathbf{{r}}, \phi_{{\mathrm{{cud}}}}) = R_{{\mathrm{{exec}}}}^{{(a,\tau)}}(\phi_{{\mathrm{{cud}}}}) \frac{{t_{{\mathrm{{elap}}}}}}{{3600}} + \frac{{V_{{\mathrm{{egr}}}}}}{{1024}} R_{{\mathrm{{egr}}}},
\end{{equation}}
\begin{{equation}}\label{{eq:ret}}
C_{{\mathrm{{ret}}}}^{{(\tau)}}(\mathbf{{r}}, H_{{\mathrm{{cal}}}}) = P_{{\mathrm{{gib}}}}(D_{{\mathrm{{disk}}}}) R_{{\mathrm{{stor}}}}^{{(\tau)}} \max\!\left(0,\, H_{{\mathrm{{cal}}}} - \frac{{t_{{\mathrm{{elap}}}}}}{{3600 H_{{\mathrm{{mo}}}}}}\right).
\end{{equation}}
Let $\Delta t = t_{{\mathrm{{opt}}}} - t_{{\mathrm{{base}}}}$ be the per-run compression write delta, $f_{{\mathrm{{batch}}}} \ge 1$ the monthly batch overwrite frequency, and $\Delta P = P_{{\mathrm{{gib}}}}(D_{{\mathrm{{base}}}}) - P_{{\mathrm{{gib}}}}(D_{{\mathrm{{opt}}}})$ the net provisioned GiB saved (note $\Delta P = 0$ under static un-resized volumes or un-triggered PostgreSQL TOAST). Equating $C_{{\mathrm{{total}}}}^{{(a,\tau)}}(\mathbf{{r}}_{{\mathrm{{opt}}}}, H_{{\mathrm{{cal}}}}^{{*}}) = C_{{\mathrm{{total}}}}^{{(a,\tau)}}(\mathbf{{r}}_{{\mathrm{{base}}}}, H_{{\mathrm{{cal}}}}^{{*}})$ yields the piecewise break-even horizon $H_{{\mathrm{{cal}}}}^{{*}}$ (months):
\begin{{equation}}\label{{eq:payback}}
H_{{\mathrm{{cal}}}}^{{*}} = \begin{{cases}}
0, & \text{{if }} \Delta P \ge 0 \land \Delta t \le 0, \\
+\infty, & \text{{if }} \Delta P \le 0 \land \Delta t > 0, \\
\Psi_{{\mathrm{{comp}}}} + \Psi_{{\mathrm{{ded}}}}, & \text{{otherwise,}}
\end{{cases}}
\end{{equation}}
where the compute-penalty term $\Psi_{{\mathrm{{comp}}}}$ and active-window deduction $\Psi_{{\mathrm{{ded}}}}$ are:
\begin{{equation}}\label{{eq:psi_terms}}
\begin{{aligned}}
\Psi_{{\mathrm{{comp}}}} &= \frac{{R_{{\mathrm{{exec}}}}^{{(a,\tau)}}(\phi_{{\mathrm{{cud}}}})\, f_{{\mathrm{{batch}}}}\, \Delta t}}{{3600\, R_{{\mathrm{{stor}}}}^{{(\tau)}}\, \Delta P}}, \\
\Psi_{{\mathrm{{ded}}}}  &= \frac{{P_{{\mathrm{{gib}}}}(D_{{\mathrm{{base}}}}) t_{{\mathrm{{base}}}} - P_{{\mathrm{{gib}}}}(D_{{\mathrm{{opt}}}}) t_{{\mathrm{{opt}}}}}}{{3600\, H_{{\mathrm{{mo}}}}\, \Delta P}}.
\end{{aligned}}
\end{{equation}}
In \texttt{{asia-southeast1}} (Singapore) with $500\text{{ GiB pd-ssd}}$ ($R_{{\mathrm{{stor}}}}^{{(\text{{ssd}})}}=\$0.187/\text{{GiB-mo}}$), On-Demand active tariffs are $R_{{\mathrm{{exec}}}}^{{(\text{{Intel-N2}})}} = \$0.5737/\text{{h}}$ and $R_{{\mathrm{{exec}}}}^{{(\text{{AMD-N2D}})}} = \$0.5165/\text{{h}}$ ($3$-Year CUD: $\$0.3045/\text{{h}}$).

\section{{Experimental Design, Baseline Semantics, and Fairness Controls}}\label{{sec:design}}
\textbf{{Hardware Testbeds, Kernel Direct-I/O Floors, \& Quiesce Barriers:}} Experiments span three testbeds (Table~\ref{{tab:taxonomy}}): (1)~an On-Premise workstation (Intel Core i5-13420H hybrid 4P+4E/12T processor, $63.7\text{{ GiB}}$ DDR5, $1\text{{ TB}}$ PCIe Gen4 NVMe under WSL2 \texttt{{ext4}}, measured Direct-I/O synchronous $16\text{{ KiB}}$ \texttt{{fsync}} floor of $222.3\text{{ IOPS}}$ due to Windows--Hyper-V virtual block translation, used exclusively for within-host controlled ablations rather than absolute bare-metal IOPS claims); (2)~GCE \texttt{{n2-standard-8}} (8 vCPUs Intel Cascade Lake, $32\text{{ GiB}}$ RAM, $500\text{{ GB pd-ssd}}$); and (3)~GCE \texttt{{n2d-standard-8}} (8 vCPUs AMD EPYC Milan, $32\text{{ GiB}}$ RAM) evaluated across three live cloud block tiers: networked \texttt{{pd-balanced}} (\FinOpsFioBalIops{{}} sync $16\text{{K}}$ \texttt{{fsync}} IOPS), networked \texttt{{pd-ssd}} (\FinOpsFioSsdIops{{}} IOPS), and hypervisor-attached PCIe \texttt{{Local NVMe}} (\FinOpsFioNvmeIops{{}} IOPS). Containers are locked by immutable \texttt{{@sha256}} digests (\texttt{{--cpus=8}}), full ACID durability (\texttt{{fsync=on}}, \texttt{{synchronous\_commit=on}}, \texttt{{innodb\_flush\_log\_at\_trx\_commit=1}}, \texttt{{O\_DIRECT}}), tuned $4\text{{ GiB}}$ WAL/redo logs (\texttt{{max\_wal\_size=4GB}}, \texttt{{innodb\_redo\_log\_capacity=4G}}), and strict inter-run quiesce barriers (\texttt{{CHECKPOINT}} / draining \texttt{{Innodb\_buffer\_pool\_pages\_dirty}} $<64$ pages before \texttt{{drop\_caches=3}}).

\textbf{{Non-Procedural Baseline Semantics \& Strict $16\text{{ GiB}}$ Memory Parity:}} Because ClickHouse and DuckDB omit server-side procedural cursor interpreters, \texttt{{M1\_BASE}} executes an application-driver single-row \texttt{{INSERT}} loop over the identical deterministic sub-slice as \texttt{{M1\_OPT}} (verified checksum $127{{,}}406{{,}}088.63$ across all five engines), quantifying per-statement round-trip and autocommit overhead rather than server cursor compilation, while RDBMSs execute stored-procedure cursors. To eliminate the memory asymmetry observed when MySQL's $16\text{{ GiB}}$ buffer pool plus thread buffers reached $\approx 22.4\text{{ GiB}}$ RSS inside a $26\text{{ GiB}}$ container, both our $20\text{{M}}$ out-of-core suite (Table~\ref{{tab:memsens}}B) and live GCE $3$-tier/$100\text{{M}}$ campaigns (Tables~\ref{{tab:memsens}}C and~\ref{{tab:finops100m}}A) enforce hard container caps (\texttt{{--memory=16g --memory-swap=16g}}) with an identical $65\%$ internal buffer budget ($10{{,}}649\text{{ MiB}}$) across all five engines.

\input{{tables/tab3_core500k_complete_3envs_ci.tex}}

\begin{{figure*}}[!t]
\centering
\includegraphics[width=0.95\textwidth]{{figures/fig2_core500k_3envs_speedup_ci.pdf}}
\caption{{Core $500\text{{K}}$-row speedup ratios (\texttt{{BASE}}/\texttt{{OPT}}, log scale; $95\%$ bootstrap CIs over $N=10$ randomized paired blocks/cell, $2{{,}}160$ runs) separating directional speedups ($>1\times$) from compression-write slowdowns ($<1\times$).}}
\label{{fig:core_speedup}}
\end{{figure*}}

\section{{RQ1: Core 500K Geometric-Mean Inference and Cross-Platform Consistency}}\label{{sec:core}}
Table~\ref{{tab:core500k}} reports geometric-mean latencies ($\mathrm{{GM}}_{{\mathrm{{BASE}}}}\rightarrow\mathrm{{GM}}_{{\mathrm{{OPT}}}}$) and exact geometric-mean speedup ratios ($\mathrm{{GM}}(t_{{\mathrm{{BASE}}}}/t_{{\mathrm{{OPT}}}}) \equiv \mathrm{{GM}}_{{\mathrm{{BASE}}}}/\mathrm{{GM}}_{{\mathrm{{OPT}}}}$), ensuring strict algebraic consistency between displayed latencies and ratios across all $105$ platform--module--engine cells ($2{{,}}160$ runs). Under Holm--Bonferroni correction ($m=7$, $\alpha=0.05$) \cite{{wilcoxon1945individual,holm1979simple}}:
\begin{{itemize}}
  \item \textbf{{Directional Speedups ($>1\times$):}} Statistically significant speedups appear in \textbf{{\FinOpsTrueSpeedupOnPrem{{}}}} cells on-premise, \textbf{{\FinOpsTrueSpeedupIntel{{}}}} on GCE Intel N2, and \textbf{{\FinOpsTrueSpeedupAmd{{}}}} on GCE AMD N2D, led by \texttt{{M1}} set ingestion, \texttt{{M2}} predicate pushdown, \texttt{{M4}} single-pass CTAS cleansing ($1.51\times$--$2.68\times$ across RDBMSs), and \texttt{{M6}} skewed dimension joins. On cloud \texttt{{pd-ssd}} at $500\text{{K}}$ rows, containerized DuckDB incurs a fixed $\approx 2.3$--$3.5\text{{ s}}$ cold Python/\texttt{{118~MB}} binary page-in overhead after \texttt{{drop\_caches=3}}, explaining why sub-second \texttt{{M3}}/\texttt{{M7}} queries appear slower on cold cloud disk before amortizing at $10^7$--$10^8$ rows.
  \item \textbf{{Write/Coordination Slowdowns ($<1\times$) \& Stratified Inference:}} Significant slowdowns occur in \FinOpsTrueSlowdownOnPrem{{}} on-premise cells (\FinOpsTrueSlowdownIntel{{}} Intel N2; \FinOpsTrueSlowdownAmd{{}} AMD N2D), primarily synchronous InnoDB \texttt{{COMPRESSED}} page splits in \texttt{{M7}} ($0.14\times$--$0.26\times$ on MariaDB/MySQL) and $500\text{{K}}$-row worker spawn overhead in MariaDB \texttt{{M5}}. Exact discrete-convolution van Elteren signed-rank tests across all three hardware blocks \cite{{vanelteren1960combination}} confirm \FinOpsExactStratSpeedups{{}} cross-platform speedups and \FinOpsExactStratSlowdowns{{}} slowdowns (median $|r_{{\mathrm{{rb}}}}|=\FinOpsMedianAbsRankBiserial{{}}$).
\end{{itemize}}

\input{{tables/tab4_multiscale_all_tiers_onprem_cloud100m.tex}}

\begin{{figure*}}[!t]
\centering
\includegraphics[width=0.95\textwidth]{{figures/fig3_multiscale_onprem_and_cloud_100m.pdf}}
\caption{{Multi-scale quiesced latency trajectories from $10^6$ to $10^8$ rows across all five engines on-premise (solid) and on live GCE \texttt{{n2d-standard-8}} with \texttt{{500~GB pd-ssd}} (dashed; complete five-engine $10^8$-row coverage).}}
\label{{fig:multiscale}}
\end{{figure*}}

\section{{RQ1 \texorpdfstring{{\&}}{{and}} RQ2: \texorpdfstring{{$10^8$}}{{100M}}-Row Scaling, WAL/Chunked Ablations, Out-of-Core Cgroups, and Cloud Storage Tiers}}\label{{sec:multiscale}}
\subsection{{Complete Five-Engine Multi-Scale Trajectories Up to $10^8$ Rows}}
Table~\ref{{tab:multiscale}} and Fig.~\ref{{fig:multiscale}} trace scaling from $10^6$ to $10^8$ rows across both On-Premise NVMe and live GCE \texttt{{n2d-standard-8}} across \emph{{all five engines}} (eliminating missing cloud cells and replacing the earlier unquiesced $698.12\text{{ s}}$ MariaDB \texttt{{M2\_OPT}} artifact with its verified zero-dirty-page quiesced median of \textbf{{\FinOpsQuiescedMariaMTwoS{{}}}}, $\text{{IQR}}=0.23\text{{ s}}$ across $N=5$ cold runs). On live GCE at $10^8$ rows ($16\text{{ GiB}}$ hard cgroup, $10{{,}}649\text{{ MiB}}$ buffer), DuckDB and ClickHouse complete \texttt{{M1\_OPT}} in ${g100_t[('DUCKDB','M1_OPT')]:.2f}\text{{ s}}$ and ${g100_t[('CLICKHOUSE','M1_OPT')]:.2f}\text{{ s}}$, \texttt{{M4\_OPT}} in ${g100_t[('DUCKDB','M4_OPT')]:.2f}\text{{ s}}$ and ${g100_t[('CLICKHOUSE','M4_OPT')]:.2f}\text{{ s}}$, and $10^8$-row materialized join \texttt{{M6\_OPT}} in ${g100_t[('DUCKDB','M6_OPT')]:.2f}\text{{ s}}$ and ${g100_t[('CLICKHOUSE','M6_OPT')]:.2f}\text{{ s}}$, compared with ${g100_t[('PG17','M1_OPT')]:.2f}\text{{ s}}$, ${g100_t[('PG17','M4_OPT')]:.2f}\text{{ s}}$, and ${g100_t[('PG17','M6_OPT')]:.2f}\text{{ s}}$ on PostgreSQL~17 and ${g100_t[('MYSQL84','M1_OPT')]:.2f}\text{{ s}}$, ${g100_t[('MYSQL84','M4_OPT')]:.2f}\text{{ s}}$, and ${g100_t[('MYSQL84','M6_OPT')]:.2f}\text{{ s}}$ on MySQL~8.4. Columnar Parquet projection (\texttt{{M3\_PARQUET}}, $5\text{{M}}$ events) finishes in ${g100_t[('CLICKHOUSE','M3_PARQUET')]:.2f}\text{{ s}}$ on ClickHouse and ${g100_t[('DUCKDB','M3_PARQUET')]:.2f}\text{{ s}}$ on DuckDB ($15.7\times$ and $8.2\times$ faster than JSON parsing).

\input{{tables/tab5_kernel_diagnostics_and_memory_parity.tex}}

\begin{{figure*}}[!t]
\centering
\includegraphics[width=0.96\textwidth]{{figures/fig4_rootcause_memsens_and_m7_100m.pdf}}
\caption{{Systems and cloud-storage diagnostics: (a)~$5\text{{M}}$-row \texttt{{M4}} DML pattern ablation under tuned $2\text{{ GiB}}$ WAL/redo logs, (b)~true out-of-core $20\text{{M}}$-row hard-cgroup scaling ($4/8/16\text{{ GiB}}$), and (c)~live GCE \texttt{{n2d-standard-8}} 3-tier block-storage virtualization (\texttt{{pd-balanced}}, \texttt{{pd-ssd}}, \texttt{{Local NVMe}}).}}
\label{{fig:100m_deep}}
\end{{figure*}}

\subsection{{Tuned $2\text{{ GiB}}$ WAL/Redo and $50\text{{K}}$-Chunked DML Ablation (\texttt{{M4}})}}
To test whether multi-hour \texttt{{M4\_BASE}} runtimes merely reflect undersized default redo logs or monolithic transactions, Table~\ref{{tab:memsens}}A and Fig.~\ref{{fig:100m_deep}}a evaluate a $5\text{{M}}$-row $3\times 2$ factorial ablation comparing monolithic 2-pass DML, practitioner-grade chunked DML ($50{{,}}000\text{{ rows/COMMIT}}$), and single-pass CTAS (\texttt{{M4\_OPT}}) under both default ($128\text{{ MiB}}$) and tuned ($2{{,}}048\text{{ MiB}}$) WAL/redo capacities (buffer hit ratios $99.96\%$--$100.0\%$). Enlarging redo capacity from $128\text{{ MiB}}$ to $2\text{{ GiB}}$ reduces MariaDB monolithic runtime by $35.3\%$ (${float(w_idx[('MARIADB123','DEFAULT_SMALL_128M','M4_BASE_2PASS_MONOLITHIC')]['elapsed_s']):.2f}\rightarrow {float(w_idx[('MARIADB123','TUNED_LARGE_2048M','M4_BASE_2PASS_MONOLITHIC')]['elapsed_s']):.2f}\text{{ s}}$) and chunked runtime to ${float(w_idx[('MARIADB123','TUNED_LARGE_2048M','M4_DBA_CHUNKED_50K')]['elapsed_s']):.2f}\text{{ s}}$, yet chunked DML still writes $5{{,}}780\text{{ MiB}}$ of redo records because every updated row logs undo/redo images. Even against tuned $2\text{{ GiB}}$ logs and $50\text{{K}}$ batching, \texttt{{M4\_OPT}} achieves a $3.12\times$ speedup on PostgreSQL~17 (${float(w_idx[('PG17','TUNED_LARGE_2048M','M4_DBA_CHUNKED_50K')]['elapsed_s']):.2f}\rightarrow {float(w_idx[('PG17','TUNED_LARGE_2048M','M4_OPT_1PASS_CTAS')]['elapsed_s']):.2f}\text{{ s}}$, WAL $2{{,}}228\rightarrow 872\text{{ MiB}}$), $2.39\times$ on MySQL~8.4 (${float(w_idx[('MYSQL84','TUNED_LARGE_2048M','M4_DBA_CHUNKED_50K')]['elapsed_s']):.2f}\rightarrow {float(w_idx[('MYSQL84','TUNED_LARGE_2048M','M4_OPT_1PASS_CTAS')]['elapsed_s']):.2f}\text{{ s}}$), and $1.53\times$ on MariaDB~12.3 (${float(w_idx[('MARIADB123','TUNED_LARGE_2048M','M4_DBA_CHUNKED_50K')]['elapsed_s']):.2f}\rightarrow {float(w_idx[('MARIADB123','TUNED_LARGE_2048M','M4_OPT_1PASS_CTAS')]['elapsed_s']):.2f}\text{{ s}}$, redo $5{{,}}780\rightarrow 776\text{{ MiB}}$, a $7.45\times$ reduction).

\subsection{{Out-of-Core $20\text{{M}}$ Cgroup Scaling and 3-Tier Cloud Block Storage}}
Unlike $500\text{{K}}$-row working sets ($\approx 150\text{{ MiB}}$) that fit trivially inside $4\text{{ GiB}}$, Table~\ref{{tab:memsens}}B and Fig.~\ref{{fig:100m_deep}}b stress a $20\text{{M}}$-row dataset ($\approx 3.6\text{{ GiB}}$ raw plus indexes) across $4$, $8$, and $16\text{{ GiB}}$ hard cgroups ($65\%$ buffer rule). Constrained to $4\text{{ GiB}}$ ($2{{,}}662\text{{ MiB}}$ buffer), MariaDB \texttt{{M4\_OPT}} experiences heavy out-of-core buffer-eviction read thrashing ($27{{,}}930\text{{ MiB}}$ physical block reads vs.\ $13\text{{ MiB}}$ at $16\text{{ GiB}}$, latency rising from ${float(o_idx[('MARIADB123',16,'M4_OPT_CTAS_20M')]['elapsed_s']):.2f}\text{{ s}}$ to ${float(o_idx[('MARIADB123',4,'M4_OPT_CTAS_20M')]['elapsed_s']):.2f}\text{{ s}}$), while PG17 and MySQL block reads rise to $\approx 6{{,}}000\text{{ MiB}}$. Vectorized ClickHouse (${float(o_idx[('CLICKHOUSE',4,'M4_OPT_CTAS_20M')]['elapsed_s']):.2f}\text{{ s}}$) and streaming DuckDB (${float(o_idx[('DUCKDB',4,'M4_OPT_CTAS_20M')]['elapsed_s']):.2f}\text{{ s}}$) preserve rank order across all memory tiers without OOM faults.

Table~\ref{{tab:memsens}}C and Fig.~\ref{{fig:100m_deep}}c quantify cloud storage-virtualization sensitivity across $270$ live runs on GCE \texttt{{n2d-standard-8}}. Although PCIe-attached \texttt{{Local NVMe}} delivers $4.7\times$--$5.0\times$ higher synchronous $16\text{{K}}$ \texttt{{fsync}} IOPS (\FinOpsFioNvmeIops{{}}) than networked \texttt{{pd-ssd}} (\FinOpsFioSsdIops{{}}) and \texttt{{pd-balanced}} (\FinOpsFioBalIops{{}}), upgrading from \texttt{{pd-balanced}} ($\$0.110/\text{{GiB-mo}}$) to $70\%$-costlier \texttt{{pd-ssd}} ($\$0.187/\text{{GiB-mo}}$) trims $20\text{{M}}$-row RDBMS \texttt{{M4\_BASE}} latency by only $5.9\%$--$11.3\%$ (e.g., MySQL ${g20_t[('PD_BALANCED','M4_BASE','MYSQL84')]:.1f}\rightarrow {g20_t[('PD_SSD','M4_BASE','MYSQL84')]:.1f}\text{{ s}}$). By contrast, SQL refactoring from \texttt{{M4\_BASE}} to \texttt{{M4\_OPT}} accelerates execution by $1.86\times$--$3.28\times$ across every cloud storage tier, showing that algorithmic write-amplification removal dominates block-tier over-provisioning.

\input{{tables/tab6_disjoint_finops_100m.tex}}

\begin{{figure*}}[!t]
\centering
\includegraphics[width=0.95\textwidth]{{figures/fig5_disjoint_finops_pareto_sensitivity.pdf}}
\caption{{Live GCE $10^8$-row Cloud FinOps and real-data codec economics: (a)~measured \texttt{{M7}} write latency vs.\ 30-day right-sized elastic TCO on \texttt{{n2d-standard-8}}, and (b)~physical footprint across codecs on $60\text{{M}}$-row $\text{{TPC-H SF}}=10$ \texttt{{lineitem}}.}}
\label{{fig:pareto}}
\end{{figure*}}

\subsection{{Live GCE $10^8$-Row FinOps and Real-Data \texttt{{TPC-H}} Codec Economics}}
Table~\ref{{tab:finops100m}}A and Fig.~\ref{{fig:pareto}}a compute Cloud FinOps metrics exclusively from live GCE \texttt{{n2d-standard-8}} runtimes across all five engines (zero on-premise runtime substitution). Summing the seven refactored modules ($\sum\texttt{{M1..M7\_OPT}}$), DuckDB (\textbf{{\FinOpsGceDkPipeS{{}}}}) and ClickHouse (\textbf{{\FinOpsGceChPipeS{{}}}}) reduce active cloud compute duration by $6.2\times$--$8.8\times$ versus PostgreSQL~17 (\FinOpsGcePgPipeS{{}}), $40.4\times$--$58.0\times$ versus MySQL~8.4 (\FinOpsGceMyPipeS{{}}), and $74.1\times$--$106.3\times$ versus MariaDB~12.3 (\FinOpsGceMaPipeS{{}}). Under right-sized elastic storage allocation ($\eta=1.15$, Eqs.~\eqref{{eq:prov}}--\eqref{{eq:psi_terms}}):
\begin{{itemize}}
  \item \textbf{{Immediate Columnar Payback ($H_{{\mathrm{{cal}}}}^{{*}}=0$):}} On $10^8$ synthetic \texttt{{M7}} rows, ClickHouse \texttt{{Delta+ZSTD(3)}} compresses footprint by \FinOpsChCompressionRatio{{}} (${g100_d[('CLICKHOUSE','M7_BASE')]:,.1f}\rightarrow {g100_d[('CLICKHOUSE','M7_OPT')]:,.1f}\text{{ MiB}}$, elastic allocation $6.00\rightarrow 0.43\text{{ GiB}}$) while writing slightly faster (${g100_t[('CLICKHOUSE','M7_BASE')]:.1f}\rightarrow {g100_t[('CLICKHOUSE','M7_OPT')]:.1f}\text{{ s}}$, $\Delta t \le 0$), yielding $H_{{\mathrm{{cal}}}}^{{*}}=0$ and a 1-year pipeline TCO of $\$0.9806$. DuckDB \texttt{{ZSTD}} (\FinOpsDkCompressionRatio{{}}, ${g100_d[('DUCKDB','M7_BASE')]:,.1f}\rightarrow {g100_d[('DUCKDB','M7_OPT')]:,.1f}\text{{ MiB}}$, ${g100_t[('DUCKDB','M7_BASE')]:.1f}\rightarrow {g100_t[('DUCKDB','M7_OPT')]:.1f}\text{{ s}}$) likewise achieves $H_{{\mathrm{{cal}}}}^{{*}}=0$. Because synthetic narrow tables exhibit lower entropy than production text-bearing schemas \cite{{zeng2023columnar}}, Table~\ref{{tab:finops100m}}B evaluates $59{{,}}986{{,}}052$ \texttt{{TPC-H SF=10 lineitem}} rows ($16$ columns): real-data compression reaches \textbf{{\FinOpsRealTpchChRatio{{}}}} on ClickHouse \texttt{{ZSTD(3)}} ($6{{,}}153\rightarrow 1{{,}}517\text{{ MiB}}$, $26.5\text{{ B/row}}$) and \textbf{{\FinOpsRealTpchParqRatio{{}}}} on DuckDB Parquet \texttt{{ZSTD(3)}} ($8{{,}}346\rightarrow 1{{,}}488\text{{ MiB}}$, $26.0\text{{ B/row}}$), whereas \texttt{{ZSTD(9)}} inflates ClickHouse write time $3.68\times$ ($71.2\rightarrow 262.2\text{{ s}}$) for only $5.5\%$ extra space savings.
  \item \textbf{{Row-Store Payback Constraints ($\Delta P=0$ vs.\ Page-Split Penalty):}} PostgreSQL~17 \texttt{{default\_toast\_compression='lz4'}} leaves narrow-tuple heap size unchanged (${g100_d[('PG17','M7_BASE')]:,.1f}\text{{ MiB}}$, $\Delta P=0$), demonstrating that PostgreSQL requires external Parquet/columnar extensions for analytical footprint reduction. InnoDB \texttt{{KEY\_BLOCK\_SIZE=4}} reduces MySQL and MariaDB physical blocks (measured via \texttt{{stat \%b*\%B}}) by $2.64\times$--$2.67\times$ ($\approx 5.67\text{{ GiB}}$ elastic savings) but incurs $+1{{,}}756\text{{ s}}$ and $+2{{,}}135\text{{ s}}$ write penalties on GCE, requiring $H_{{\mathrm{{cal}}}}^{{*}} = \FinOpsMySqlPaybackMo{{}}$ (\FinOpsMySqlPaybackDays{{}}) and \FinOpsMariaPaybackMo{{}} (\FinOpsMariaPaybackDays{{}}) at $f_{{\mathrm{{batch}}}}=1/\text{{mo}}$ (and failing to break even if overwritten weekly, or if hosted on a static un-resized volume where $\Delta P=0$).
\end{{itemize}}

\input{{tables/tab7_tpch_sf1_and_sf10.tex}}
\input{{tables/tab8_concurrency_3envs.tex}}

\begin{{figure*}}[!t]
\centering
\includegraphics[width=0.95\textwidth]{{figures/fig6_tpch_sf1_sf10_and_concurrency.pdf}}
\caption{{Out-of-sample generalization: (a)~TPC-H $\text{{SF}}=1$ ($6\text{{M}}$ rows, On-Premise), (b)~checksum-verified TPC-H $\text{{SF}}=10$ ($60\text{{M}}$ rows, On-Premise warm), and (c)~multi-client analytic throughput scaling ($C \in \{{1,4,8\}}$) across On-Premise NVMe (solid) and GCE AMD N2D (dashed).}}
\label{{fig:tpch_conc}}
\end{{figure*}}

\section{{RQ2 \texorpdfstring{{\&}}{{and}} RQ3: Verified TPC-H (\texorpdfstring{{$\text{{SF}}=1$ \& $\text{{SF}}=10$}}{{SF=1 and SF=10}}), Concurrency, and Cross-Architecture Parity}}\label{{sec:generalization}}
\subsection{{Checksum-Verified Selectivity Crossover on TPC-H ($\text{{SF}}=1$ and $\text{{SF}}=10$)}}
Table~\ref{{tab:tpch}} and Fig.~\ref{{fig:tpch_conc}}a--b report $450$ runs at $\text{{SF}}=1$ across all three platforms and $90$ cold/warm runs at $\text{{SF}}=10$ ($59{{,}}986{{,}}052$ \texttt{{lineitem}} rows), enforcing exact cross-engine decimal result verification across all five engines (correcting a prior schema truncation artifact where narrow \texttt{{VARCHAR}} columns silently dropped rows on strict RDBMS loads). With full $60\text{{M}}$-row cardinality verified:
\begin{{itemize}}
  \item \textbf{{Full-Scan \& Multi-Join Vectorization (\texttt{{Q1}}, \texttt{{Q5}}, \texttt{{Q6}}):}} At $\text{{SF}}=10$ warm, DuckDB completes \texttt{{Q1}}, \texttt{{Q5}}, and \texttt{{Q6}} in ${t10_w[('TPCH_Q1','DUCKDB')]:.2f}\text{{ s}}$, ${t10_w[('TPCH_Q5','DUCKDB')]:.2f}\text{{ s}}$, and ${t10_w[('TPCH_Q6','DUCKDB')]:.2f}\text{{ s}}$ (ClickHouse: ${t10_w[('TPCH_Q1','CLICKHOUSE')]:.2f}\text{{ s}}$, ${t10_w[('TPCH_Q5','CLICKHOUSE')]:.2f}\text{{ s}}$, ${t10_w[('TPCH_Q6','CLICKHOUSE')]:.2f}\text{{ s}}$), outperforming parallel PostgreSQL~17 (${t10_w[('TPCH_Q1','PG17')]:.2f}\text{{ s}}$, ${t10_w[('TPCH_Q5','PG17')]:.2f}\text{{ s}}$, ${t10_w[('TPCH_Q6','PG17')]:.2f}\text{{ s}}$; verified via \texttt{{EXPLAIN (ANALYZE, BUFFERS)}} scanning all $59.99\text{{M}}$ tuples across parallel workers) by $9\times$--$32\times$ and MySQL/MariaDB by $35\times$--$190\times$.
  \item \textbf{{Selective B+Tree Index Crossover (\texttt{{Q3}}, \texttt{{Q12}}, \texttt{{RF1}}):}} Equipped with composite B+Tree indexes on \texttt{{(l\_orderkey, l\_shipdate)}} and join keys, PostgreSQL~17 executes selective shipping-mode join \texttt{{Q12}} in ${t10_w[('TPCH_Q12','PG17')]:.2f}\text{{ s}}$ warm (beating unindexed ClickHouse's ${t10_w[('TPCH_Q12','CLICKHOUSE')]:.2f}\text{{ s}}$) and \texttt{{Q3}} in ${t10_w[('TPCH_Q3','PG17')]:.2f}\text{{ s}}$ warm ($2.9\times$ faster than ClickHouse's ${t10_w[('TPCH_Q3','CLICKHOUSE')]:.2f}\text{{ s}}$ and $11.6\times$ faster than MySQL's ${t10_w[('TPCH_Q3','MYSQL84')]:.2f}\text{{ s}}$), while matching ClickHouse on transactional batch insert \texttt{{RF1}} (${t10_w[('TPCH_RF1','PG17')]:.2f}\text{{ s}}$ vs.\ ${t10_w[('TPCH_RF1','CLICKHOUSE')]:.2f}\text{{ s}}$).
\end{{itemize}}

\subsection{{Storage-Dependent Concurrency ($C \in \{{1,4,8\}}$) and Cross-Architecture Parity}}
Table~\ref{{tab:concurrency}} and Fig.~\ref{{fig:tpch_conc}}c ($450$ runs, zero MVCC deadlocks across partitioned write keys) reveal a sharp local-versus-cloud concurrency crossover: on local PCIe NVMe at $C=8$, in-process DuckDB leads throughput ($395.4\text{{ QPS}}$ analytic, $386.4\text{{ QPS}}$ mixed, $p_{{95}} \le 37\text{{ ms}}$), whereas on networked GCE \texttt{{pd-ssd}} ($C=8$), ClickHouse's persistent multi-threaded server daemon leads ($146.4$--$191.9\text{{ QPS}}$, $p_{{95}} \le 107\text{{ ms}}$) while per-client containerized DuckDB drops to $25.5$--$100.2\text{{ QPS}}$ due to networked file-lock metadata latency.

\begin{{figure*}}[!t]
\centering
\includegraphics[width=0.95\textwidth]{{figures/fig7_cross_arch_spearman_236cells.pdf}}
\caption{{Cross-architecture rank preservation across \FinOpsCrossArchCells{{}} shared cells: (a)~On-Premise vs.\ GCE Intel N2 ($\rho = \FinOpsRhoOnPremIntel{{}}$), (b)~On-Premise vs.\ GCE AMD N2D ($\rho = \FinOpsRhoOnPremAmd{{}}$), and (c)~GCE Intel N2 vs.\ GCE AMD N2D ($\rho = \FinOpsRhoIntelAmd{{}}$).}}
\label{{fig:spearman}}
\end{{figure*}}

Across \FinOpsCrossArchCells{{}} paired cells (Fig.~\ref{{fig:spearman}}), Spearman rank correlations remain high between On-Premise and GCE Intel N2 ($\rho = \FinOpsRhoOnPremIntel{{}}$), On-Premise and GCE AMD N2D ($\rho = \FinOpsRhoOnPremAmd{{}}$), and Intel N2 versus AMD N2D ($\rho = \FinOpsRhoIntelAmd{{}}$). AMD EPYC Milan (\texttt{{n2d-standard-8}}) lowers hourly execution tariff by $10.0\%$ ($\$0.5165/\text{{h}}$ vs.\ $\$0.5737/\text{{h}}$), reducing dual-arch window cost (\FinOpsAmdWindowUSD{{}} vs.\ \FinOpsIntelWindowUSD{{}}), whereas Intel N2 trims cold \texttt{{pd-ssd}} read wall hours (\FinOpsIntelWindowHr{{}} vs.\ \FinOpsAmdWindowHr{{}}\text{{ h}}). Table~\ref{{tab:decision}} synthesizes these boundaries into an operational Cloud FinOps decision matrix.

\input{{tables/tab9_decision_matrix.tex}}

\section{{Threats to Validity}}\label{{sec:threats}}
\textit{{Internal validity}} is strengthened by \texttt{{@sha256}} image pinning, cross-engine decimal checksum gates, strict $16\text{{ GiB}}$ hard-cgroup limits ($65\%$ buffer rule), tuned $2$--$4\text{{ GiB}}$ WAL/redo controls, $50\text{{K/tx}}$ chunked-DML baselines, and explicit zero-dirty-page quiesce barriers. Because WSL2 virtualizes block I/O ($222.3$ sync \texttt{{fsync}} IOPS), all absolute cloud FinOps claims rely directly on live GCE \texttt{{n2d-standard-8}} and \texttt{{n2-standard-8}} telemetry. Regarding \textit{{external validity}}, our experiments evaluate single-node $8$-vCPU deployments up to $10^8$ rows ($\approx 10$--$11\text{{ GiB}}$ raw per table; $N=3$ quiesced repetitions at $10^8$ rows, $N=2$ on MariaDB \texttt{{M7\_OPT}}); distributed shared-nothing clusters, cloud object-store separation (GCS/S3), and managed serverless warehouses (BigQuery, Snowflake) remain important extensions for future work.

\section{{Conclusion}}\label{{sec:conclusion}}
Across \FinOpsGrandTotalRuns{{}} verified executions spanning five open-source database engines up to $10^8$ rows across On-Premise NVMe and three Google Cloud block-storage tiers, \textbf{{PLSQL-FINOPS}} demonstrates that aligning SQL refactoring patterns and storage-engine codecs with cloud provisioning mechanics yields larger cost--performance gains than block-tier hardware over-provisioning. Vectorized columnar engines (DuckDB~2.0 and ClickHouse~24.8) cut $10^8$-row live cloud batch execution time and elastically right-sized SSD retention costs by an order of magnitude, while B+Tree-indexed PostgreSQL~17.12 excels on selective relational joins and ClickHouse leads multi-client cloud serving.

\section*{{Declarations}}
\noindent\textbf{{Availability of Data and Materials:}} All Dockerfiles, \texttt{{@sha256}}-locked Compose manifests, GCE orchestration scripts, Python benchmark harnesses, statistical generators, raw telemetry CSVs (\FinOpsGrandTotalRuns{{}} verified executions), and SHA-256 checksums are publicly available under the MIT License at \url{{https://github.com/preecha-msu/PLSQL-FINOPS}}.\\
\textbf{{Competing Interests:}} The author declares no competing financial or non-financial interests.\\
\textbf{{Funding:}} This research project was financially supported by Mahasarakham University.\\
\textbf{{Author Contributions:}} P.~Noiumkar conceived the taxonomy, designed and executed the on-premise and cloud experiments, conducted the statistical and FinOps analyses, and wrote the manuscript.\\
\textbf{{Acknowledgments:}} The author thanks the Faculty of Informatics, Mahasarakham University, for laboratory and cloud computing support.

\bibliographystyle{{IEEEtran}}
\bibliography{{references}}

\end{{document}}
"""

(SUB / "main.tex").write_text(main_tex, encoding="utf-8")
print("[MAIN.TEX] Written updated manuscript (zero double-clearpage, column-safe Eqs. 1-6, 100% live GCE 100M & verified SF=10).")

# Compile pdflatex -> bibtex -> pdflatex -> pdflatex
def run_cmd(cmd):
    r = subprocess.run(cmd, cwd=str(SUB), capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r

print("[BUILD 1/4] pdflatex pass 1...")
r1 = run_cmd(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"])
if r1.returncode != 0:
    print(r1.stdout[-2500:])
    raise SystemExit(f"pdflatex pass 1 failed with code {r1.returncode}")

print("[BUILD 2/4] bibtex...")
rb = run_cmd(["bibtex", "main"])
if rb.returncode != 0:
    print(rb.stdout)
    raise SystemExit(f"bibtex failed with code {rb.returncode}")

print("[BUILD 3/4] pdflatex pass 2...")
r2 = run_cmd(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"])
assert r2.returncode == 0, r2.stdout[-2000:]

print("[BUILD 4/4] pdflatex pass 3 (final cross-references)...")
r3 = run_cmd(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"])
assert r3.returncode == 0, r3.stdout[-2000:]

log_txt = (SUB / "main.log").read_text("utf-8", errors="replace")
m_pages = re.search(r"Output written on main\.pdf \((\d+) pages?, (\d+) bytes\)", log_txt)
n_pages = int(m_pages.group(1)) if m_pages else -1
n_bytes = int(m_pages.group(2)) if m_pages else -1

undef_refs = re.findall(r"LaTeX Warning: (?:Reference|Citation) .* undefined.*", log_txt)
overfull_h = [ln for ln in log_txt.splitlines() if "Overfull \\hbox" in ln]

print("\n================ [TASK 6 VERIFICATION GATES] ================")
print(f"  [GATE 1] main.pdf compiled cleanly : YES ({n_pages} pages, {n_bytes:,} bytes)")
print(f"  [GATE 2] IEEE TCC 12-page ceiling  : {'PASSED (<= 12 pages, $0 MOPC)' if 1 <= n_pages <= 12 else f'NEEDS TRIM ({n_pages} pages > 12)'}")
print(f"  [GATE 3] Undefined refs/citations  : {len(undef_refs)} ({'PASSED' if not undef_refs else undef_refs})")
print(f"  [GATE 4] Overfull \\hbox count      : {len(overfull_h)}")
for oh in overfull_h[:10]:
    print("    ->", oh)
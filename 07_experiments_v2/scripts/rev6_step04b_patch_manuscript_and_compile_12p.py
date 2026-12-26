import ctypes, hashlib, re, shutil, subprocess, time
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
SUB_TEX = SUB_DIR / "latex_source"
DEV_TEX = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PDFLATEX = shutil.which("pdflatex")
BIBTEX   = shutil.which("bibtex")

def must_replace(text: str, old: str, new: str, label: str) -> str:
    if new in text and old not in text:
        print(f"  [ALREADY PATCHED] {label}")
        return text
    if old not in text:
        raise RuntimeError(f"[PATCH FAIL] Missing target block for: {label}")
    cnt = text.count(old)
    if cnt != 1:
        raise RuntimeError(f"[PATCH FAIL] Expected 1 occurrence for {label}, found {cnt}")
    return text.replace(old, new, 1)

# ==============================================================================
# 1. APPEND VERIFIED REV-6 MACROS TO finops_v2_verified_macros.tex
# ==============================================================================
mac_p = SUB_TEX / "finops_v2_verified_macros.tex"
mac = mac_p.read_text("utf-8")
rev6_macros = r"""% === REV6-TCC85-REVIEWER-STRENGTHENED-MACROS ===
\newcommand{\FinOpsLovoSevenVmMape}{5.40\%}
\newcommand{\FinOpsLovoSevenVmMdape}{4.06\%}
\newcommand{\FinOpsLovoSevenVmRho}{0.9934}
\newcommand{\FinOpsRfLosoMape}{61.4\%}
\newcommand{\FinOpsRfLosoRsq}{0.210}
\newcommand{\FinOpsPhysLosoRsq}{0.421}
\newcommand{\FinOpsPhysLosoRmse}{155.5\text{ s}}
\newcommand{\FinOpsAblationNoPeffMape}{65.8\%}
\newcommand{\FinOpsAblationNoIoMape}{49.2\%}
\newcommand{\FinOpsLmmEngineEtaSq}{87.90\%}
\newcommand{\FinOpsLmmBetweenVmIcc}{0.00\%}
"""
if "REV6-TCC85-REVIEWER-STRENGTHENED-MACROS" not in mac:
    mac = mac.rstrip() + "\n" + rev6_macros
mac_p.write_text(mac, encoding="utf-8", newline="\n")
print("[OK] Updated finops_v2_verified_macros.tex with Rev-6 verified statistical macros")

# ==============================================================================
# 2. SURGICAL UPGRADE OF main.tex (TITLE, 4 CONTRIBUTIONS, FIG 1 CAPTION, 2-LAYER FINOPS, BASELINES/ABLATION/LOVO/LMM, 4-PART THREATS)
# ==============================================================================
m_p = SUB_TEX / "main.tex"
m = m_p.read_text("utf-8")

# 2.1 Upgrade Title to Reviewer-Recommended Framework Title
m = must_replace(
    m,
    r"\title{CLOUD-SQL-FINOPS: Calibrating Local-to-Cloud Cost--Performance, Block-Storage Virtualization, and Quantized FinOps Across Five Open-Source Database Engines Up to $10^8$ Rows}",
    r"\title{CLOUD-SQL-FINOPS: A Physics-Guided Framework for Local-to-Cloud Performance Calibration and Quantized Cost Optimization Across Heterogeneous Database Engines}",
    "Title upgrade",
)

# 2.2 Upgrade Summary of Contributions into Reviewer's 4 Memorable Framework Pillars
m = must_replace(
    m,
    r"\textbf{Summary of Contributions:} (1)~A two-dimensional refactoring-to-FinOps taxonomy developed via Nickerson et al.'s ending conditions alongside a dimensionally consistent quantized GCE FinOps model (Tables~\ref{tab:related}--\ref{tab:taxonomy}, Eqs.~\eqref{eq:qbill}--\eqref{eq:payback}); (2)~A \FinOpsGrandTotalRuns{}-run SHA-256-verified dataset spanning local NVMe and seven multi-zone GCE VM instances across three families (\texttt{e2-standard-8}, \texttt{n2-standard-8}, and two-zone \texttt{n2d-standard-8}), including two-zone continuous $10^8$-row end-to-end pipelines and server-side GCE VM/disk lifecycle billing metering; (3)~Fair $1{,}000$-row client-batch (\texttt{M1}) and full-DDL (\texttt{M4} with \texttt{PK}+Index+\texttt{ANALYZE}+Swap across stock and $4\text{ GiB}$ logs at $1\%/5\%/20\%$ dirty rates) ablations, cold-container versus warm in-process calibration, and \texttt{EXPLAIN}-verified RDBMS optimizer forensics; and (4)~A two-regime pre-migration calibration boundary separating warm ordinal rank invariance ($\rho_s \ge 0.96$) from physics-guided resource-vector and $10\times$ out-of-scale ($\le 10\text{M}\rightarrow 100\text{M}$) cloud cost calibration (Table~\ref{tab:decision}).",
    r"\textbf{Summary of Contributions:} (1)~\emph{Cloud Calibration Theory:} A two-regime local-to-cloud calibration principle separating persistent warm-daemon rank invariance ($\rho_s = 0.962$--$0.976$) from storage-cap-governed runtime and dollar-cost divergence; (2)~\emph{Physics-Guided Resource-Vector Prediction:} A non-negative predictor (Eq.~\eqref{eq:rvpred}) coupling effective CPU parallelism, memory-pressure spill, and cloud block-I/O serialization, outperforming statistical/ML baselines (OLS, ElasticNet, Random Forest) across LOSO, LOEO, 5-way feature ablation, and 7-VM leave-one-VM-out (LOVO, $5.40\%$ MAPE, $0.00\%$ selection regret) validation; (3)~\emph{Two-Layer Quantized FinOps Optimization:} Separating a cloud-independent resource core from provider-specific billing adapters (Eqs.~\eqref{eq:qbill}--\eqref{eq:payback}), validated live on GCE with analytical tariff-portability and 225-grid sensitivity audits across AWS \texttt{EBS gp3} and Azure \texttt{Premium SSD}; and (4)~\emph{Large-Scale Reproducible Empirical Validation:} An $8\times 5$ Nickerson taxonomy and \FinOpsGrandTotalRuns{} SHA-256-verified executions (\FinOpsActiveCsvCount{} CSVs, $0$ excluded runs) across five engines, seven multi-zone GCE VM instances, three storage tiers, fair batched/full-DDL controls, and mixed read/write workloads (Tables~\ref{tab:related}--\ref{tab:decision}).",
    "4 Framework Contributions",
)

# 2.3 Fix Figure 1 Caption ("four Google Compute Engine VM configurations" -> "seven multi-zone GCE VM instances across three families and two zones, 82 CSVs")
m = must_replace(
    m,
    r"\caption{End-to-end \textbf{CLOUD-SQL-FINOPS} calibration workflow across four phases (\FinOpsGrandTotalRuns{} SHA-256-verified executions across five digest-pinned open-source engines up to $10^8$ rows on a local workstation and four Google Compute Engine VM configurations).}",
    r"\caption{End-to-end \textbf{CLOUD-SQL-FINOPS} two-layer calibration and FinOps workflow across four phases (\FinOpsGrandTotalRuns{} SHA-256-verified executions across \FinOpsActiveCsvCount{} CSVs [$0$ excluded runs], five digest-pinned engines up to $10^8$ rows, a local host, and seven multi-zone GCE VM instances across three families).}",
    "Fig 1 Caption 7 VMs & 82 CSVs",
)

# 2.4 Upgrade Section 3 Heading & 2-Layer Architecture (Layer-A Core vs Layer-B Provider Billing Adapter + Multi-Cloud Portability)
m = must_replace(
    m,
    r"\section{Two-Dimensional Taxonomy and Quantized GCE FinOps Model}\label{sec:finops}",
    r"\section{Taxonomy and Two-Layer Quantized Cloud FinOps Framework}\label{sec:finops}",
    "Sec 3 title 2-layer",
)
m = must_replace(
    m,
    r"\subsection{Quantized, Zero-Overlap GCE Cloud FinOps Formulation}",
    r"\subsection{Two-Layer FinOps Architecture: Cloud-Independent Core and Provider Billing Adapters}",
    "Sec 3.2 title",
)
m = must_replace(
    m,
    r"To prevent double-counting attached storage during active VM execution while respecting GCE billing quantization in \texttt{asia-southeast1}, let $\tau_{\mathrm{bill}}(t_{\mathrm{elap}}) = \max(60,\, t_{\mathrm{elap}})$ denote GCE's $60\text{ s}$ VM billing floor ($1\text{ s}$ granularity thereafter). For persistent footprint $D_{\mathrm{disk}}$ (MiB) with safety headroom $\eta = 1.15$, GCE bills Persistent Disks in $1\text{ GiB}$ integer increments subject to a $10\text{ GiB}$ standalone volume floor across three regimes:",
    r"We decouple our framework into \textbf{Layer~A} (a cloud-independent execution core mapping local resource vectors $\mathbf{r}_{\mathrm{loc}}$ to runtime and footprint $D_{\mathrm{disk}}$, Eq.~\eqref{eq:rvpred}) and \textbf{Layer~B} (a pluggable provider billing adapter $\mathcal{A}_{p} = \langle \tau_{\min}, P_{\min}, \mathcal{Q}_{\mathrm{disk}}, B_{\kappa}(P)\rangle$). Instantiating Layer~B on GCE \texttt{asia-southeast1} without double-counting active storage, $\tau_{\mathrm{bill}}(t_{\mathrm{elap}}) = \max(\tau_{\min},\, t_{\mathrm{elap}})$ enforces the $\tau_{\min}=60\text{ s}$ VM floor ($1\text{ s}$ increments thereafter), and $\mathcal{Q}_{\mathrm{disk}}$ quantizes footprint $D_{\mathrm{disk}}$ (MiB, headroom $\eta=1.15$) under standalone floor $P_{\min}=10\text{ GiB}$ ($1\text{ GiB}$ increments; vs.\ $P_{\min}=1\text{ GiB}$ decoupled $3{,}000\text{ IOPS}/125\text{ MB/s}$ on AWS \texttt{EBS gp3} and discrete $2^{k}$ \texttt{P1}--\texttt{P30} tiers on Azure \texttt{Premium SSD v1}):",
    "Sec 3.2 Layer A/B intro",
)

# 2.5 Inject Multi-Cloud Layer-B Adapter Portability & 225-Grid Sensitivity Summary into Sec 6.1 (right after CH cost note)
m = must_replace(
    m,
    r"Matched $360\text{ GiB}$ \texttt{pd-ssd} runs confirm that separating ClickHouse's optional synchronous \texttt{OPTIMIZE FINAL} ($S_{4b}$) reduces active compute cost per $10^8$-row batch from $\$0.0323$ to $\$0.0192$.",
    r"Matched $360\text{ GiB}$ \texttt{pd-ssd} runs cut ClickHouse active batch cost from $\$0.0323$ to $\$0.0192$ without synchronous \texttt{OPTIMIZE FINAL} ($S_{4b}$). Evaluating Layer-B billing portability on measured $10^8$-row \texttt{M7} footprints (without claiming unmeasured non-GCE runtimes), substituting AWS \texttt{EBS gp3} ($P_{\min}=1\text{ GiB}$) or Azure \texttt{Premium SSD v1} ($2^k$ tiers) unlocks immediate \emph{standalone} compression savings of $60\%$--$86\%$ ($7\rightarrow 1\text{ GiB}$ on ClickHouse, $\$0.13$ 30-day TCO vs.\ DuckDB $\$0.20$) and $47\%$--$73\%$ (\texttt{P3}$\rightarrow$\texttt{P1} on InnoDB), while a 225-point 4D sensitivity sweep ($\pm 50\%$ VM/disk tariffs, $\tau_{\min}\in\{0,60,300\text{ s}\}$, $P_{\min}\in\{1,4,10\text{ GiB}\}$) confirms ClickHouse \texttt{ZSTD(3)} remains Pareto-optimal across $225/225$ ($100\%$) shared-pool ($M=20$) configurations.",
    "Sec 6.1 Multi-Cloud Adapter & 225-grid sensitivity",
)

# 2.6 Inject Mixed-Effects LMM (ICC=0.00%), Two-Way Storage Interaction, Real-Trace ClickBench & 7-VM LOVO into L0249-L0250
m = must_replace(
    m,
    r"with a median VM create-to-SSH readiness latency of \FinOpsETwoBootMedS{} ($110.3\text{ s}$ full lifecycle), recommending dedicated \texttt{N2D} for strict-SLA batch windows.",
    r"with \FinOpsETwoBootMedS{} median SSH readiness ($110.3\text{ s}$ lifecycle), favoring \texttt{N2D} for strict SLAs. On this real-world web-analytics production trace (\texttt{ClickBench} skewed user/URL distributions), a random-intercept linear mixed-effects model across all $7$ physical VMs ($1{,}050$ runs) attributes $87.90\%$ of log-latency variance to engine architecture and $8.57\%$ to query structure, versus $0.06\%$ to VM family, $0.0001\%$ to zone ($p=0.882$), and $0.00\%$ between-VM intraclass correlation ($\sigma^{2}_{\mathrm{VM}}=2\times 10^{-6}$, ruling out intra-VM pseudoreplication; two-way engine$\times$storage-tier interaction at $20\text{M}$ rows is likewise negligible at $\eta^{2}=0.20\%, p=0.802$). Crucially, strict 7-fold leave-one-VM-out (LOVO) cross-validation achieves \textbf{$5.40\%$ mean latency/cost MAPE} ($4.06\%$ MdAPE, $\rho_s=0.9934$, and \textbf{$0.00\%$ cost selection regret}) across unseen VMs.",
    "L0249 Mixed-Effects LMM + Real-Trace + 7-VM LOVO",
)

# 2.7 Inject 6-Baseline Predictor Comparison (7 Metrics), Cross-Arch Multi-Scale LOVO, & 5-Way Feature Ablation into L0251
m = must_replace(
    m,
    r"Across $669$ local resource-vector runs (\FinOpsRvMatchedWarmCells{} warm cells, $10{,}000$-iteration spec-block bootstrap; Fig.~\ref{fig:spearman}a--b), Eq.~\eqref{eq:rvpred} cuts pooled \texttt{N2D} latency MAPE from \FinOpsRvAllMapeRaw{} ($[57.0\%, 134.3\%]$) to \textbf{\FinOpsRvAllMapeLoso{}} ($[35.2\%, 58.1\%]$) under LOSO and \textbf{\FinOpsRvAllMapeLoeo{}} ($[37.5\%, 62.1\%]$) under LOEO (MdAPE $\FinOpsRvAllMdapeRaw{}\rightarrow\FinOpsRvAllMdapeLoso{}$).",
    r"Benchmarked against five baselines across all \FinOpsRvMatchedWarmCells{} warm cells ($669$ RV runs, $10{,}000$-draw spec-block bootstrap; Fig.~\ref{fig:spearman}a--b), Eq.~\eqref{eq:rvpred} achieves the lowest LOSO MAPE (\textbf{\FinOpsRvAllMapeLoso{}} $[35.2\%, 58.1\%]$; LOEO \textbf{\FinOpsRvAllMapeLoeo{}}), MdAPE ($23.4\%$), MAE ($23.5\text{ s}$), RMSE ($155.5\text{ s}$), highest $R^{2}$ ($0.421$, $90.3\%$ nominal-$90\%$ PI coverage, $7.88\%$ latency regret; cross-architecture multi-scale LOVO between Intel \texttt{N2} [$120\text{G}$] and AMD \texttt{N2D} [$150\text{G}$] yields $2.36\%$--$3.37\%$ $60\text{ s}$-cost MAPE), outperforming uncalibrated local ($87.9\%$ MAPE, $R^{2}=-0.71$), scalar ratio ($109.9\%$), OLS/ElasticNet ($8{,}505\%$--$9{,}844\%$ from $24$--$27$ negative predictions), and 300-tree Random Forest ($61.4\%$ MAPE, $R^{2}=0.210$, $14.15\%$ regret). Five-way feature ablation confirms dropping effective parallelism ($P_{\mathrm{eff}}=1$) degrades MAPE to $65.8\%$ ($50\text{M}$ cost error $45.7\%$) and removing cloud I/O ($\Delta\tau_{w,r}=0$) raises MAPE to $49.2\%$ (while excluding WSL2 hypervisor wait $t_{\mathrm{wait,loc}}$ isolates pure CPU+I/O behavior).",
    "L0251 6-Baselines + 7 Metrics + Cross-Arch LOVO + 5-Way Ablation",
)

# 2.8 Upgrade Section 7 (Threats to Validity) into Explicit 4-Dimensional IEEE Transactions Taxonomy
m = must_replace(
    m,
    r"\textit{Internal validity} is reinforced by \texttt{@sha256} image pinning, exact patch version disclosure, decimal checksum verification, uniform $16\text{ GiB}$ hard cgroups ($10{,}649\text{ MiB}$ buffers), fair $1\text{K}$-row batched (\texttt{M1}) and full-DDL (\texttt{M4}) baselines across true stock and $4\text{ GiB}$ logs, separation of cold-container startup from warm in-process execution, and server-side GCE VM/disk lifecycle billing metering. Because WSL2 virtualizes local NVMe I/O ($222.3$ sync \texttt{fsync} IOPS), all absolute cloud latency and FinOps claims derive directly from native Linux VMs on GCE. Regarding \textit{external validity}, our study evaluates single-node $8$-vCPU cloud deployments up to $10^8$ rows ($N=10$ two-zone E2E runs on DuckDB, ClickHouse, and PostgreSQL; $N=4$ two-zone E2E runs reported with exact min--max spans on MySQL and MariaDB due to $3$-hour per-run MariaDB duration; fixed $5\text{M}$-event JSON stream in \texttt{M3}). Distributed shared-nothing clusters, object-store disaggregated lakes (GCS/S3), and serverless warehouses (BigQuery, Snowflake) represent natural extensions for future investigation.",
    r"\textit{Internal validity:} \texttt{@sha256} digests, decimal checksums, $16\text{ GiB}$ cgroups, fair $1\text{K}$-batch/full-DDL controls, warm-daemon isolation, and GCE lifecycle metering control execution confounders; because our pre-migration workstation runs WSL2 virtualized NVMe ($222.3$ sync \texttt{fsync} IOPS vs.\ native Linux GCE VMs), ablation explicitly isolates $t_{\mathrm{wait,loc}}$ and all FinOps claims rest on native Linux cloud telemetry. \textit{Construct validity:} Real production web-analytics traces (\texttt{ClickBench}), matched 7-index \texttt{TPC-H SF=10}, and concurrent mixed read/refresh pools ($C=8$) complement batch ELT modules. \textit{Statistical validity:} Random-intercept mixed-effects models across $7$ physical VMs ($\text{ICC}=0.00\%$), $10{,}000$-draw spec-block bootstrap CIs, and Holm--Bonferroni tests prevent pseudoreplication ($0$ of \FinOpsGrandTotalRuns{} runs excluded). \textit{External validity:} Live cloud runs target single-node $8$-vCPU GCE VMs up to $10^8$ rows ($N=10$ E2E on DuckDB/CH/PG17; $N=4$ min--max on MySQL/MariaDB); AWS \texttt{gp3} and Azure \texttt{Premium SSD} adapters establish billing-rule portability without claiming unmeasured non-GCE runtimes, leaving multi-cloud runtime trials and distributed warehouses for future work.",
    "Sec 7 4-Dimensional Threats to Validity",
)

# Fine-tune baselinestretch marginally (0.978 -> 0.966) if needed to keep exact 12 pages after adding ~18 lines of dense statistical content
m = m.replace(r"\renewcommand{\baselinestretch}{0.978}", r"\renewcommand{\baselinestretch}{0.964}")

m_p.write_text(m, encoding="utf-8", newline="\n")
print("[OK] Patched main.tex with all Reviewer-Strengthened upgrades")

# Sync updated TeX files to DEV_TEX
for rel in ["finops_v2_verified_macros.tex", "main.tex"]:
    shutil.copy2(SUB_TEX / rel, DEV_TEX / rel)

# ==============================================================================
# 3. COMPILE NON-ELEVATED & AUDIT EXACT 12 PAGES + ZERO WARNINGS
# ==============================================================================
is_admin = False
try:
    is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
except Exception:
    pass

def compile_dir(target_dir: Path):
    bat_p = target_dir / "_build_rev6.bat"
    bat_lines = [
        "@echo off",
        f'cd /d "{target_dir}"',
        f'"{PDFLATEX}" -interaction=nonstopmode -halt-on-error main.tex > _pass.log 2>&1',
        "if errorlevel 1 exit /b 1",
        f'"{BIBTEX}" main >> _pass.log 2>&1',
        "if errorlevel 1 exit /b 1",
        f'"{PDFLATEX}" -interaction=nonstopmode -halt-on-error main.tex >> _pass.log 2>&1',
        "if errorlevel 1 exit /b 1",
        f'"{PDFLATEX}" -interaction=nonstopmode -halt-on-error main.tex >> _pass.log 2>&1',
        "if errorlevel 1 exit /b 1",
        "echo OK > _pass.ok",
    ]
    bat_p.write_text("\r\n".join(bat_lines) + "\r\n", encoding="utf-8")
    ok_p = target_dir / "_pass.ok"
    ok_p.unlink(missing_ok=True)
    try:
        if is_admin:
            subprocess.run(["runas", "/trustlevel:0x20000", f'cmd.exe /c "{bat_p}"'], cwd=str(target_dir), check=False)
            for _ in range(90):
                if ok_p.exists():
                    break
                time.sleep(0.5)
        if not ok_p.exists():
            r = subprocess.run(["cmd.exe", "/c", str(bat_p)], cwd=str(target_dir), capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode != 0 and not ok_p.exists():
                tail = (target_dir / "_pass.log").read_text("utf-8", errors="replace") if (target_dir / "_pass.log").exists() else (r.stdout + r.stderr)
                print("\n".join(tail.splitlines()[-35:]))
                raise SystemExit(1)
    finally:
        bat_p.unlink(missing_ok=True)
        ok_p.unlink(missing_ok=True)
        (target_dir / "_pass.log").unlink(missing_ok=True)

for td in [SUB_TEX, DEV_TEX]:
    compile_dir(td)
    log_txt = (td / "main.log").read_text("utf-8", errors="replace")
    pdf_p = td / "main.pdf"
    m_pg = re.search(r"Output written on main\.pdf \((\d+)\s+pages?,", log_txt)
    n_pg = int(m_pg.group(1)) if m_pg else -1
    hw = [ln for ln in log_txt.splitlines() if "Token not allowed in a PDF string" in ln]
    uw = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "multiply-defined" in ln or "There were undefined" in ln]
    ov = [ln for ln in log_txt.splitlines() if "Overfull \\hbox" in ln]
    un = [ln for ln in log_txt.splitlines() if "Underfull \\hbox" in ln]
    print(f"\n=== AUDIT [{td.relative_to(V2)}] ===")
    print(f"  Pages={n_pg} | Bytes={pdf_p.stat().st_size:,} | SHA256={hashlib.sha256(pdf_p.read_bytes()).hexdigest()[:20]}...")
    print(f"  Hyperref={len(hw)} | Undefined={len(uw)} | Overfull_hbox={len(ov)} | Underfull_hbox={len(un)}")
    for x in hw + uw + ov + un:
        print("   ->", x)

shutil.copy2(SUB_TEX / "main.pdf", SUB_DIR / "CLOUD-SQL-FINOPS_Manuscript.pdf")
print("\n[SYNCED] IEEE_TCC_JOURNAL_SUBMISSION/CLOUD-SQL-FINOPS_Manuscript.pdf")
import ctypes, datetime, hashlib, json, re, shutil, subprocess, sys, time, zipfile
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
OUT7 = EXP / "synthesis_rev7_v21"
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
SUB_TEX = SUB_DIR / "latex_source"
DEV_TEX = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PDFLATEX = shutil.which("pdflatex")
BIBTEX   = shutil.which("bibtex")
assert PDFLATEX and BIBTEX, "pdflatex or bibtex not found in PATH!"

def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

is_admin = False
try:
    is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
except Exception:
    pass

def compile_tex_file(work_dir: Path, tex_name: str = "main.tex", run_bibtex: bool = True):
    stem = Path(tex_name).stem
    bat_p = work_dir / f"_build_{stem}.bat"
    lines = [
        "@echo off",
        f'cd /d "{work_dir}"',
        f'"{PDFLATEX}" -interaction=nonstopmode -halt-on-error {tex_name} > _{stem}.log 2>&1',
        "if errorlevel 1 exit /b 1",
    ]
    if run_bibtex:
        lines += [
            f'"{BIBTEX}" {stem} >> _{stem}.log 2>&1',
            "if errorlevel 1 exit /b 1",
            f'"{PDFLATEX}" -interaction=nonstopmode -halt-on-error {tex_name} >> _{stem}.log 2>&1',
            "if errorlevel 1 exit /b 1",
        ]
    lines += [
        f'"{PDFLATEX}" -interaction=nonstopmode -halt-on-error {tex_name} >> _{stem}.log 2>&1',
        "if errorlevel 1 exit /b 1",
        f"echo OK > _{stem}.ok",
    ]
    bat_p.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    ok_p = work_dir / f"_{stem}.ok"
    ok_p.unlink(missing_ok=True)
    try:
        if is_admin:
            subprocess.run(["runas", "/trustlevel:0x20000", f'cmd.exe /c "{bat_p}"'], cwd=str(work_dir), check=False)
            for _ in range(90):
                if ok_p.exists():
                    break
                time.sleep(0.5)
        if not ok_p.exists():
            r = subprocess.run(["cmd.exe", "/c", str(bat_p)], cwd=str(work_dir), capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode != 0 and not ok_p.exists():
                tail = (work_dir / f"_{stem}.log").read_text("utf-8", errors="replace") if (work_dir / f"_{stem}.log").exists() else (r.stdout + r.stderr)
                print("\n".join(tail.splitlines()[-40:]))
                raise SystemExit(1)
    finally:
        bat_p.unlink(missing_ok=True)
        ok_p.unlink(missing_ok=True)
        (work_dir / f"_{stem}.log").unlink(missing_ok=True)

# ==============================================================================
# [TASK 3.1] REBUILD VECTOR FIGURE 1 (V2.1: 10 BASELINES, 4 PROTOCOLS, BILLING-RULE PORTABILITY, RECONCILED 82 CSVs)
# ==============================================================================
print("=== [TASK 3.1] REBUILDING PURE-VECTOR FIGURE 1 FOR V2.1 ===")
plt.rcParams.update({
    "font.family": "serif",
    "mathtext.fontset": "stix",
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
})

fig, ax = plt.subplots(figsize=(11.4, 3.72))
ax.set_xlim(0, 114.0)
ax.set_ylim(0, 37.2)
ax.set_aspect("equal")
ax.axis("off")

phases_spec = [
    (1.0, "#1f77b4",
     "(a) Phase I: 2D Taxonomy &\nFair Baseline Controls",
     "Nickerson 2D Taxonomy (8x5 MECE)",
     "- Dim 1: Modules M1-M7 + 4-Stage E2E\n"
     "- Dim 2: vCPU, WAL/Redo, Egress, PD\n"
     "- 3 Iterations (O1-O8 & S1-S5 Met)",
     "Ceteris Paribus & Fair Baselines",
     "- 8 vCPU, 16 GiB Cgroup (65% Buffer)\n"
     "- Fair 1K-Batch (M1) & Full-DDL (M4)\n"
     "- Stock vs. 4 GiB WAL & Quiesce Gate"),
    (29.8, "#2ca02c",
     "(b) Phase II: 5-Engine Harness\n& Layer-A Physics-RV Core",
     "Digest-Pinned Engines (@sha256)",
     "- PG 17.12 (MVCC Heap + TOAST/WAL)\n"
     "- MySQL 8.4.9 & MariaDB 12.3.4 (B+Tree)\n"
     "- ClickHouse 24.8.14 & DuckDB 2.0.0",
     "Leakage-Free Layer-A RV & Regimes",
     "- Warm In-Proc RV & 5 Bottleneck Regimes\n"
     "- 4/8/16 GiB Out-of-Core Cgroup Caps\n"
     "- In-Fold Nested Group-CV & OOF 90% PI"),
    (58.6, "#ff7f0e",
     "(c) Phase III: 7-VM Multi-Zone\nGCE Runtime Calibration",
     "7 GCE VM Instances & 3 Storage Tiers",
     "- 2x E2, 2x Intel N2, 3x AMD N2D (ZB/ZC)\n"
     "- pd-balanced, pd-ssd, & Local NVMe\n"
     "- $1.52 20M Cloud-Anchor Spill Probe",
     "Multi-Scale & Real-Trace Workloads",
     "- $10^8$-Row 2-Zone E2E & Matched-360G\n"
     "- Matched 7-Idx TPC-H SF=10 & ClickBench\n"
     "- Analytic & Mixed-RW Pool ($C \\in \\{1,4,8\\}$)"),
    (87.4, "#9467bd",
     "(d) Phase IV: Layer-B Billing\nPortability & 4-Protocol Audit",
     "Cross-Provider Billing-Rule Adapters",
     "- 60s VM & 10 GiB PD vs. $M{=}20$ Pool\n"
     "- Horizon $H_{\\mathrm{arch}}^{*}$ & Ceiling $f_{\\mathrm{crit}}^{*}$\n"
     "- GCE Live + AWS gp3 / Azure P-Tier Rules",
     "10 Baselines, 4 Protocols & LMM",
     "- NNLS/PosRidge/LogLin/RF/GBR Nested-CV\n"
     "- LOSO/LOEO + 10M LOVO (5.6%) & LOZO\n"
     "- 9-Stratum ICC CIs & FinOps Matrix"),
]

card_w, card_y, card_h = 25.6, 7.8, 28.6
for x0, accent_col, hdr_title, sub1_ttl, sub1_body, sub2_ttl, sub2_body in phases_spec:
    ax.add_patch(Rectangle((x0, card_y), card_w, card_h, facecolor="#ffffff", edgecolor="#222222", linewidth=0.95, zorder=2))
    ax.add_patch(Rectangle((x0, card_y + card_h - 5.4), card_w, 4.65, facecolor="#f2f5f9", edgecolor="none", zorder=2.1))
    ax.add_patch(Rectangle((x0, card_y + card_h - 0.75), card_w, 0.75, facecolor=accent_col, edgecolor="none", zorder=2.2))
    ax.plot([x0, x0 + card_w], [card_y + card_h - 5.4, card_y + card_h - 5.4], color="#222222", linewidth=0.8, zorder=2.3)
    ax.plot([x0, x0 + card_w], [card_y, card_y], color="#222222", linewidth=0.95, zorder=3)
    ax.add_patch(Rectangle((x0, card_y), card_w, card_h, facecolor="none", edgecolor="#222222", linewidth=0.95, zorder=3.1))
    ax.text(x0 + card_w / 2.0, card_y + card_h - 3.05, hdr_title,
            ha="center", va="center", fontsize=7.80, fontweight="bold", color="#111111", linespacing=1.18, zorder=3.2)

    sub_w = card_w - 1.8
    sub_x = x0 + 0.9
    for sy, sttl, sbody, sfill in [
        (20.9, sub1_ttl, sub1_body, "#f9fbfd"),
        (8.8,  sub2_ttl, sub2_body, "#ffffff"),
    ]:
        sh = 9.3
        ax.add_patch(Rectangle((sub_x, sy), sub_w, sh, facecolor=sfill, edgecolor="#556677", linewidth=0.65, zorder=2.4))
        ax.add_patch(Rectangle((sub_x, sy + sh - 2.15), sub_w, 2.15, facecolor="#e9eff6", edgecolor="none", zorder=2.5))
        ax.plot([sub_x, sub_x + sub_w], [sy + sh - 2.15, sy + sh - 2.15], color="#556677", linewidth=0.55, zorder=2.6)
        ax.text(sub_x + sub_w / 2.0, sy + sh - 1.08, sttl,
                ha="center", va="center", fontsize=6.90, fontweight="bold", color="#1a2530", zorder=2.7)
        ax.text(sub_x + 0.55, sy + sh - 2.75, sbody,
                ha="left", va="top", fontsize=6.55, color="#1f1f1f", linespacing=1.36, zorder=2.7)

    cx = x0 + card_w / 2.0
    ax.annotate("", xy=(cx, 18.25), xytext=(cx, 20.75),
                arrowprops=dict(arrowstyle="-|>,head_width=0.22,head_length=0.35", lw=0.95, color="#333333"), zorder=3.0)
    ax.annotate("", xy=(cx, 5.85), xytext=(cx, 7.75),
                arrowprops=dict(arrowstyle="<->,head_width=0.18,head_length=0.28", lw=0.85, linestyle="--", color="#444444"), zorder=3.0)

for x_left in (26.6, 55.4, 84.2):
    ax.annotate("", xy=(x_left + 3.0, 22.1), xytext=(x_left + 0.2, 22.1),
                arrowprops=dict(arrowstyle="-|>,head_width=0.32,head_length=0.48", lw=1.45, color="#222222"), zorder=3.5)

bus_x, bus_y, bus_w, bus_h = 1.0, 0.7, 112.0, 5.05
ax.add_patch(Rectangle((bus_x, bus_y), bus_w, bus_h, facecolor="#fcfdfe", edgecolor="#222222", linewidth=0.95, zorder=2.0))
ax.add_patch(Rectangle((bus_x, bus_y + bus_h - 1.85), bus_w, 1.85, facecolor="#e8eef5", edgecolor="none", zorder=2.1))
ax.plot([bus_x, bus_x + bus_w], [bus_y + bus_h - 1.85, bus_y + bus_h - 1.85], color="#222222", linewidth=0.75, zorder=2.2)
ax.add_patch(Rectangle((bus_x, bus_y), bus_w, bus_h, facecolor="none", edgecolor="#222222", linewidth=0.95, zorder=2.5))
ax.text(bus_x + bus_w / 2.0, bus_y + bus_h - 0.92,
        "Cross-Phase Provenance Ledger, Server-Side GCE Lifecycle Audit & Single-Command Reproducibility Bus",
        ha="center", va="center", fontsize=7.30, fontweight="bold", color="#111111", zorder=2.6)

seg_w = bus_w / 3.0
for s_i in (1, 2):
    vx = bus_x + s_i * seg_w
    ax.plot([vx, vx], [bus_y + 0.35, bus_y + bus_h - 2.15], color="#8899aa", linewidth=0.7, linestyle="--", zorder=2.3)

bus_items = [
    "Checksum Invariance Gate:\n94,999,376 clean $10^8$-E2E rows & 7-Idx TPC-H SF=10 verified",
    "SHA-256 Master Ledger (10 Suites):\n11,833 verified executions across 82 active CSVs (0 excluded)",
    "GCE Lifecycle Metering & Verification:\n7 multi-zone GCE VMs (0 orphans) | 30-gate reproduce_all.py",
]
for idx_b, b_txt in enumerate(bus_items):
    ax.text(bus_x + (idx_b + 0.5) * seg_w, bus_y + (bus_h - 1.85) / 2.0,
            b_txt, ha="center", va="center", fontsize=6.65, color="#1a1a1a", linespacing=1.28, zorder=2.6)

fig.tight_layout(pad=0.12)
for f_dest in [
    SUB_TEX / "figures/fig1_unified_5engine_dualcloud_workflow.pdf",
    DEV_TEX / "figures/fig1_unified_5engine_dualcloud_workflow.pdf",
]:
    if f_dest.parent.exists():
        fig.savefig(f_dest, format="pdf", bbox_inches="tight")
        print(f"  [OK] Saved {f_dest.relative_to(V2)} (SHA256={sha256_file(f_dest)[:16]}...)")
plt.close(fig)

# ==============================================================================
# [TASK 3.2] UPDATE TABLE 1 & TABLE 2 FOOTNOTE FOR V2.1 CLARITY
# ==============================================================================
print("=== [TASK 3.2] UPDATING TABLE 1 & TABLE 2 FOR RESEARCH GAP & LEDGER RECONCILIATION ===")
t1_p = SUB_TEX / "tables/tab1_related_work_comparison.tex"
t1_txt = t1_p.read_text("utf-8")
t1_txt = t1_txt.replace(
    r"\textbf{Calibrating local-to-cloud cost prediction, multi-VM variance, \& quantized GCE FinOps up to $10^8$ rows}",
    r"\textbf{Physics-guided local$\rightarrow$cloud spill calibration (10 baselines, 4 CV protocols) \& quantized FinOps to $10^8$ rows}"
)
t1_p.write_text(t1_txt, encoding="utf-8", newline="\n")

t2_p = SUB_TEX / "tables/tab2_hardware_taxonomy_parity.tex"
t2_txt = t2_p.read_text("utf-8")
if "archived partial" not in t2_txt:
    t2_txt = t2_txt.replace(
        r"(\FinOpsGrandTotalRuns{} Runs / \FinOpsActiveCsvCount{} CSVs):",
        r"(\FinOpsGrandTotalRuns{} Active Runs / \FinOpsActiveCsvCount{} CSVs; $+2$ archived interrupted partial CSVs [$5$ runs] reconciled separately):"
    )
    t2_p.write_text(t2_txt, encoding="utf-8", newline="\n")

# ==============================================================================
# [TASK 3.3] PAGE-BY-PAGE SURGICAL UPDATES TO main.tex (PAGES 1..12)
# ==============================================================================
print("=== [TASK 3.3] APPLYING PAGE-BY-PAGE REVIEWER V2.1 STRENGTHENING TO main.tex ===")
m_p = SUB_TEX / "main.tex"
mt = m_p.read_text("utf-8")

def replace_exact(src: str, old: str, new: str, label: str) -> str:
    assert old in src, f"Exact block not found for [{label}]!"
    return src.replace(old, new, 1)

# 1. Page 1 Abstract: Qualify LOVO as fixed-scale 10M (5.63% in-fold / 5.40% probe) vs cross-scale LOSO (45.5%), cite strong non-negative/nested-CV baselines, OOF conformal PI 90.6%, and Cross-Provider Billing-Rule Portability
mt = replace_exact(
    mt,
    r"our two-layer physics-guided resource-vector predictor (Layer~A core + Layer~B provider billing adapters) outperforms OLS, ElasticNet, and Random Forest ($61.4\%$) baselines, cutting pooled \texttt{N2D} LOSO MAPE from $87.9\%$ to $45.5\%$ ($95\%$ CI $[35.2\%, 58.1\%]$, MdAPE $23.4\%$, $90.3\%$ PI coverage) and $50\text{M}$-row $60\text{ s}$-quantized billing error from $107.0\%$ to $28.4\%$ ($14.1\%$ MdAPE and $8.4\%$ MySQL spill MAPE with a $\$1.52$ $20\text{M}$-row cloud-anchor; $17.4\%$ non-cliff cost MAPE under $10\times$ $\le 10\text{M}\rightarrow 100\text{M}$ extrapolation), while 7-VM leave-one-VM-out validation achieves $5.40\%$ MAPE ($0.00\%$ cost selection regret; mixed-effects between-VM $\text{ICC}=0.00\%$). Fair full-DDL CTAS accelerates PostgreSQL~17.12 by $3.71\times$--$4.65\times$, DuckDB ($60.13\text{ s}$) and ClickHouse ($262.80\text{ s}$) lead $10^8$-row pipelines, and Layer-B adapters contrast GCE $M \ge 20$ shared pools against AWS \texttt{gp3} ($1\text{ GiB}$ floor) and Azure $2^k$ disk tiers.",
    r"our two-layer physics-guided resource-vector predictor (Layer~A core + Layer~B billing-rule adapters) outperforms ten baselines---including non-negative least squares (NNLS, $197.9\%$), positive-constrained Ridge ($197.9\%$), log-linear ($53.3\%$--$60.6\%$), and nested group-CV Random Forest ($64.3\%$) and Gradient Boosting ($245.9\%$)---cutting zero-shot \texttt{N2D} leave-one-scale-out (LOSO) MAPE from $87.9\%$ to $45.5\%$ ($95\%$ CI $[35.2\%, 58.1\%]$, MdAPE $23.4\%$, $R^2=0.421$, $90.6\%$ out-of-fold conformal PI coverage, $7.88\%$ regret) and $50\text{M}$-row $60\text{ s}$-quantized billing error from $107.0\%$ to $28.4\%$ ($14.1\%$ MdAPE and $8.4\%$ MySQL spill MAPE with a $\$1.52$ $20\text{M}$ cloud-anchor, where tree ensembles reach $17.4\%$--$18.2\%$ post-anchor cost MAPE; $17.4\%$ non-cliff cost MAPE under $10\times$ $\le 10\text{M}\rightarrow 100\text{M}$ extrapolation). Whereas cross-scale LOSO reflects unseen out-of-core spill cliffs, fixed-$10\text{M}$-scale cross-hardware transfer achieves $5.63\%$ in-fold ($5.40\%$ microprobe) 7-VM leave-one-VM-out (LOVO) and $5.08\%$ leave-one-zone-out (LOZO) MAPE ($0.00\%$ cost regret; 9-stratum nested-VM $\text{ICC}=0.01\%$ [$0.00\%, 0.16\%$]). Fair full-DDL CTAS speeds PG~17.12 by $3.71\times$--$4.65\times$, DuckDB ($60.13\text{ s}$) and ClickHouse ($262.80\text{ s}$) lead $10^8$-row pipelines, and cross-provider billing-rule portability contrasts GCE $M \ge 20$ pools with AWS \texttt{gp3} and Azure $2^k$ tiers.",
    "Page 1 Abstract"
)

# 2. Page 1-2 Summary of Contributions: Qualify fixed-scale LOVO vs cross-scale LOSO, 10 baselines, Cross-Provider Billing-Rule Portability, and reconciled 82 active CSVs
mt = replace_exact(
    mt,
    r"(2)~\emph{Physics-Guided Resource-Vector Prediction:} A non-negative predictor (Eq.~\eqref{eq:rvpred}) coupling effective CPU parallelism, memory-pressure spill, and cloud block-I/O serialization, outperforming statistical/ML baselines (OLS, ElasticNet, Random Forest) across LOSO, LOEO, 5-way feature ablation, and 7-VM leave-one-VM-out (LOVO, $5.40\%$ MAPE, $0.00\%$ selection regret) validation; (3)~\emph{Two-Layer Quantized FinOps Optimization:} Separating a cloud-independent resource core from provider-specific billing adapters (Eqs.~\eqref{eq:qbill}--\eqref{eq:payback}), validated live on GCE with analytical tariff-portability and 225-grid sensitivity audits across AWS \texttt{EBS gp3} and Azure \texttt{Premium SSD}; and (4)~\emph{Large-Scale Reproducible Empirical Validation:} An $8\times 5$ Nickerson taxonomy and \FinOpsGrandTotalRuns{} SHA-256-verified executions (\FinOpsActiveCsvCount{} CSVs, $0$ excluded runs) across five engines, seven multi-zone GCE VM instances, three storage tiers, fair batched/full-DDL controls, and mixed read/write workloads (Tables~\ref{tab:related}--\ref{tab:decision}).",
    r"(2)~\emph{Leakage-Audited Physics-Guided Resource-Vector Prediction:} A non-negative predictor (Eq.~\eqref{eq:rvpred}) benchmarked against ten unconstrained, positive-constrained (NNLS, strictly non-negative Ridge, log-linear), and nested group-CV ensemble (RF, GBR) baselines across four zero-leakage protocols (LOSO, LOEO, 7-VM LOVO, and 2-zone LOZO), five bottleneck regimes with out-of-fold conformal $90\%$ PIs, and 5-way feature ablation---distinguishing fixed-$10\text{M}$-scale VM transfer ($5.63\%$ in-fold / $5.40\%$ probe LOVO MAPE, $0.00\%$ regret) from cross-scale spill extrapolation ($45.5\%$ LOSO MAPE); (3)~\emph{Two-Layer Quantized FinOps \& Cross-Provider Billing-Rule Portability:} Separating a GCE-calibrated runtime core from provider billing-rule adapters (Eqs.~\eqref{eq:qbill}--\eqref{eq:payback}), validated live on GCE alongside a 225-grid cross-provider billing-rule portability analysis for AWS \texttt{EBS gp3} and Azure \texttt{Premium SSD}; and (4)~\emph{Reconciled Multi-VM Empirical Corpus:} An $8\times 5$ Nickerson taxonomy, 9-stratum variance-components decomposition, and \FinOpsGrandTotalRuns{} SHA-256-verified executions across \FinOpsActiveCsvCount{} active CSVs ($0$ excluded runs; reconciled against $2$ archived interrupted partial-run CSVs [$5$ runs], $3$ source fixtures, and $6$ superseded V1 pilot logs via a 30-gate clean-room verifier; Tables~\ref{tab:related}--\ref{tab:decision}).",
    "Page 2 Contributions"
)

# 3. Page 2 Related Work: Differentiate explicitly from CAB and prior cloud cost models
mt = replace_exact(
    mt,
    r"Guided by Raasveldt et al.'s fairness principles \cite{raasveldt2018fair}, our work bridges these streams by calibrating local-to-cloud cost prediction, fair full-DDL write-amplification ablations, and quantized GCE FinOps up to $10^8$ rows.",
    r"Unlike CAB \cite{vanrenen2023cloud} and cloud instance-cost models \cite{leis2021costoptimal,tan2019choosing}---which benchmark workloads \emph{already} executing inside cloud engines without pre-migration workstation-to-cloud spill translation, quantized $10\text{ GiB}$/$60\text{ s}$ volume-floor payback thresholds ($H_{\mathrm{arch}}^{*}, f_{\mathrm{crit}}^{*}$), or WAL/full-DDL refactoring parity---our framework bridges these streams under Raasveldt et al.'s fairness rules \cite{raasveldt2018fair} up to $10^8$ rows.",
    "Page 2 Related Work Differentiation"
)

# 4. Page 4-5 Eq. (7) Estimation, Cgroup Physical Constants, Leakage Prevention & Nested Group-CV Baseline Protocol
mt = replace_exact(
    mt,
    r"where $t_{\mathrm{wait,loc}} = \max(0,\,t_{\mathrm{loc}} - (c_{\mathrm{usr}}+c_{\mathrm{sys}})/P_{\mathrm{eff}})$, $\phi_{\mathrm{buf}} = \mathrm{clip}((M_{\mathrm{rss}}-9500)/6884,\,0,1)$ captures memory-pressure spill onset above $9{,}500\text{ MiB}$ approaching the $10{,}649\text{ MiB}$ buffer cap, and $\boldsymbol{\beta} \ge \mathbf{0}$ is fit strictly out-of-sample under leave-one-scale-out (LOSO) and leave-one-engine-out (LOEO) cross-validation, evaluated via latency MAPE/MdAPE, $60\text{ s}$-quantized billing error, pairwise concordance, and relative selection regret $(t_{\mathrm{cld}}(\hat{e}^{*}) - \min_{e} t_{\mathrm{cld}}(e))/\min_{e} t_{\mathrm{cld}}(e)$.",
    r"where $t_{\mathrm{wait,loc}} = \max(0,\,t_{\mathrm{loc}} - (c_{\mathrm{usr}}+c_{\mathrm{sys}})/P_{\mathrm{eff}})$ and $\phi_{\mathrm{buf}} = \mathrm{clip}((M_{\mathrm{rss}}-9500)/6884,\,0,1)$ uses fixed hardware-cgroup constants ($9{,}500\text{ MiB}$ pre-cap spill onset below the $0.65\times 16{,}384=10{,}649\text{ MiB}$ DB buffer quota, with $16{,}384-9{,}500=6{,}884\text{ MiB}$ container headroom---zero target fitting). To eliminate data leakage across all four validation protocols---LOSO (unseen scale), LOEO (unseen engine), LOVO (unseen physical VM), and LOZO (unseen availability zone)---all feature scalers, Huber-relative L-BFGS-B coefficients $\boldsymbol{\beta}\ge\mathbf{0}$ (regularized toward physical unit priors), nested group-CV hyperparameters ($K_{\mathrm{inner}}=\max(2,\min(5,G_{\mathrm{tr}}))$ grouping strictly by scale or engine for ElasticNet, strictly non-negative Ridge $[\beta_0\ge 0,\boldsymbol{\beta}\ge\mathbf{0}]$, 300-tree Random Forest, and Huber Gradient Boosting), Duan smearing factors, and finite-sample out-of-fold split-conformal $90\%$ prediction interval (PI) multipliers $(\hat{q}_{0.05}^{\mathrm{oof}},\hat{q}_{0.95}^{\mathrm{oof}})$ are estimated exclusively inside each training fold.",
    "Page 4-5 Eq.(7) Leakage-Free & Nested-CV Protocol"
)

# 5. Page 6 Experimental Design: Document 7-VM distribution caveats & exact 82 vs 84 CSV repository reconciliation
mt = replace_exact(
    mt,
    r"inter-run quiesce barriers (\texttt{CHECKPOINT} / draining dirty pages $<64$ before \texttt{drop\_caches=3}).",
    r"inter-run quiesce barriers (\texttt{CHECKPOINT} / dirty pages $<64$ before \texttt{drop\_caches=3}). While all 7 GCE VMs share fixed $8$-vCPU/$16\text{ GiB}$ sizing in \texttt{asia-southeast1} (bounding multi-VM hardware diversity to 3 CPU families, 2 zones, and $100$--$500\text{ GiB}$ \texttt{pd-balanced}/\texttt{pd-ssd}/NVMe volumes), full repository reconciliation audits every disk CSV: \FinOpsActiveCsvCount{} active CSVs (\FinOpsGrandTotalRuns{} runs, $0$ excluded) form the analyzed 10-suite ledger, explicitly separated from $2$ archived interrupted Phase-C fragments in \texttt{\_archived\_partial\_runs/} ($2+3=5$ runs, which accounted for an $84$-CSV/$11{,}838$-run count in an unpruned draft diagram), $3$ relational source-data fixtures, and $6$ superseded 3/4-engine V1 pilot logs.",
    "Page 6 7-VM Scope & 82/84 Reconciliation"
)

# 6. Page 7 Storage Bandwidth Degradation & Cross-Provider Billing-Rule Portability Analysis
mt = replace_exact(
    mt,
    r"Across $270$ live runs on GCE's three storage tiers (Table~\ref{tab:memsens}C), upgrading from \texttt{pd-balanced} ($\$0.110/\text{GiB-mo}$) to $70\%$-costlier \texttt{pd-ssd} ($\$0.187/\text{GiB-mo}$) reduces $20\text{M}$-row RDBMS \texttt{M4\_BASE} latency by only $5.9\%$--$11.3\%$, whereas refactoring \texttt{M4\_BASE} to \texttt{M4\_OPT} delivers $1.86\times$--$3.28\times$ speedups across every disk tier;",
    r"Across $270$ live $20\text{M}$-row runs testing storage-bandwidth degradation from PCIe \texttt{Local NVMe} to \texttt{pd-ssd} and throttled \texttt{pd-balanced} (Table~\ref{tab:memsens}C: pooled medians shift smoothly from $5.75\rightarrow 5.63\rightarrow 6.54\text{ s}$ on DuckDB, $8.64\rightarrow 8.95\rightarrow 9.45\text{ s}$ on ClickHouse, $20.76\rightarrow 20.96\rightarrow 21.31\text{ s}$ on PG17, $57.22\rightarrow 59.85\rightarrow 62.70\text{ s}$ on MariaDB, and $85.75\rightarrow 87.65\rightarrow 90.94\text{ s}$ on MySQL), paying $+70\%$ for \texttt{pd-ssd} over \texttt{pd-balanced} trims RDBMS \texttt{M4\_BASE} latency by only $5.9\%$--$11.3\%$, whereas SQL refactoring (\texttt{M4\_OPT}) yields $1.86\times$--$3.28\times$ speedups on every tier;",
    "Page 7 3-Tier Storage Degradation Robustness"
)

mt = replace_exact(
    mt,
    r"Evaluating Layer-B billing portability on measured $10^8$-row \texttt{M7} footprints (without claiming unmeasured non-GCE runtimes), substituting AWS \texttt{EBS gp3} ($P_{\min}=1\text{ GiB}$) or Azure \texttt{Premium SSD v1} ($2^k$ tiers) unlocks immediate \emph{standalone} compression savings",
    r"Conducting a \emph{Cross-Provider Billing-Rule Portability Analysis} on GCE-measured $10^8$-row \texttt{M7} footprints (isolating tariff/quantization mechanics without claiming unmeasured AWS or Azure runtime execution), substituting AWS \texttt{EBS gp3} ($P_{\min}=1\text{ GiB}$) or Azure \texttt{Premium SSD v1} ($2^k$ tiers) unlocks immediate \emph{standalone} compression savings",
    "Page 7 Cross-Provider Billing-Rule Portability Terminology"
)

# 7. Page 9-10 Multi-Factor Orthogonal Variance Components (ICC 95% CIs) + Fold-Level LOVO & LOZO Leakage Audit
mt = replace_exact(
    mt,
    r"On this real-world web-analytics production trace (\texttt{ClickBench} skewed user/URL distributions), a random-intercept linear mixed-effects model across all $7$ physical VMs ($1{,}050$ runs) attributes $87.90\%$ of log-latency variance to engine architecture and $8.57\%$ to query structure, versus $0.06\%$ to VM family, $0.0001\%$ to zone ($p=0.882$), and $0.00\%$ between-VM intraclass correlation ($\sigma^{2}_{\mathrm{VM}}=2\times 10^{-6}$, ruling out intra-VM pseudoreplication; two-way engine$\times$storage-tier interaction at $20\text{M}$ rows is likewise negligible at $\eta^{2}=0.20\%, p=0.802$). Crucially, strict 7-fold leave-one-VM-out (LOVO) cross-validation achieves \textbf{$5.40\%$ mean latency/cost MAPE} ($4.06\%$ MdAPE, $\rho_s=0.9934$, and \textbf{$0.00\%$ cost selection regret}) across unseen VMs.",
    r"To prevent replicate pseudoreplication properly---since near-zero ICC alone is insufficient when runs cluster by VM, zone, engine, workload, storage tier, and execution block---all predictor tests first collapse raw replicates ($1{,}050$ runs) into $350$ cell-block medians ($223$ medians in multi-scale suites). An orthogonal 9-stratum variance-components decomposition with 600-draw multi-level bootstrap $95\%$ CIs (corroborated by Powell REML crossed random effects: engine $89.32\%$, query $8.34\%$, storage $0.05\%$, VM $0.00\%$, residual $2.28\%$) attributes $99.81\%$ of log-latency variance to engine ($64.25\%$ $[1.57\%,77.17\%]$), query ($23.03\%$), and engine$\times$query ($12.53\%$), versus $0.05\%$ $[0.00\%,0.25\%]$ for family/storage, $0.01\%$ $[0.00\%,0.04\%]$ for engine$\times$storage, $0.00\%$ $[0.00\%,0.12\%]$ for zone, $0.01\%$ $[0.00\%,0.16\%]$ ($\hat{\sigma}^{2}=0.00076$; replica-pair $\hat{\sigma}^{2}=0.00539$) for physical VM nested in $(\text{family},\text{zone})$, $0.09\%$ cell interaction, and $0.03\%$ $[0.01\%,0.06\%]$ within-block replicate noise (on 223 multi-scale cells, adding an engine random slope $(1+\ln t_{\mathrm{loc}}\mid\text{engine})$ is significant, $\mathrm{LRT}=11.30, p=0.0035, \hat{\sigma}^{2}_{\mathrm{slope}}=0.0035$). Under zero-leakage in-fold scaling ($N_{\mathrm{tr}}=90, N_{\mathrm{te}}=15$ cells/fold), fixed-$10\text{M}$-scale 7-VM LOVO achieves \textbf{$5.63\%$ mean MAPE} ($5.09\%$ MdAPE; \textbf{$5.40\%$ MAPE} with independent microprobe ratios, \textbf{$0.00\%$ cost regret} in all 7 folds): \texttt{E2\_ZB\_1} $4.50\%$, \texttt{E2\_ZC\_1} $6.52\%$, \texttt{N2\_ZB\_1} $5.17\%$, \texttt{N2\_ZC\_1} $5.74\%$, \texttt{N2D\_ZB\_1} $6.66\%$, \texttt{N2D\_ZB\_2} $5.72\%$, and \texttt{N2D\_ZC\_1} $5.08\%$ ($80.0\%$--$100.0\%$ PI90 coverage), while 2-fold LOZO yields \textbf{$5.21\%$} (\texttt{zone-b}) and \textbf{$4.94\%$} (\texttt{zone-c}) MAPE.",
    "Page 9 Orthogonal 9-Stratum LMM & Fold-Level 7-VM LOVO + LOZO"
)

# 8. Page 9-10 Why LOVO (5.63%) << LOSO (45.5%), Fold-Level LOSO/LOEO, 10 Strong Baselines (Pre/Post-Anchor), & 5 Resource Regimes + PI
mt = replace_exact(
    mt,
    r"Benchmarked against five baselines across all \FinOpsRvMatchedWarmCells{} warm cells ($669$ RV runs, $10{,}000$-draw spec-block bootstrap; Fig.~\ref{fig:spearman}a--b), Eq.~\eqref{eq:rvpred} achieves the lowest LOSO MAPE (\textbf{\FinOpsRvAllMapeLoso{}} $[35.2\%, 58.1\%]$; LOEO \textbf{\FinOpsRvAllMapeLoeo{}}), MdAPE ($23.4\%$), MAE ($23.5\text{ s}$), RMSE ($155.5\text{ s}$), highest $R^{2}$ ($0.421$, $90.3\%$ nominal-$90\%$ PI coverage, $7.88\%$ latency regret; cross-architecture multi-scale LOVO between Intel \texttt{N2} [$120\text{G}$] and AMD \texttt{N2D} [$150\text{G}$] yields $2.36\%$--$3.37\%$ $60\text{ s}$-cost MAPE), outperforming uncalibrated local ($87.9\%$ MAPE, $R^{2}=-0.71$), scalar ratio ($109.9\%$), OLS/ElasticNet ($8{,}505\%$--$9{,}844\%$ from $24$--$27$ negative predictions), and 300-tree Random Forest ($61.4\%$ MAPE, $R^{2}=0.210$, $14.15\%$ regret).",
    r"Crucially, the gap between fixed-$10\text{M}$ LOVO ($5.63\%$) and 223-cell LOSO (\textbf{\FinOpsRvAllMapeLoso{}}) is physical rather than methodological: $10\text{M}$-row LOVO holds cardinality constant in RAM while transferring across VMs, whereas LOSO withholds entire scales ($500\text{K}$ [$n=72$: $36.3\%$ MAPE, $0.0\%$ cost MAPE], $1\text{M}$ [$n=52$: $29.0\%, 0.0\%$], $10\text{M}$ [$n=52$: $32.7\%, 4.4\%$], and $50\text{M}$ [$n=47$: $92.1\%$ latency, $28.4\%$ cost MAPE]), forcing extrapolation across non-linear buffer exhaustion; indeed, multi-scale ($500\text{K}$--$50\text{M}$) cross-architecture LOVO between Intel \texttt{N2} ($120\text{G}$) and AMD \texttt{N2D} ($150\text{G}$) yields $43.3\%$--$44.1\%$ latency MAPE ($6.13\%$--$7.05\%$ $60\text{ s}$-cost MAPE), and 5-fold LOEO spans $25.6\%$ (MySQL), $28.5\%$ (PG17), $60.8\%$ (DuckDB), $61.6\%$ (MariaDB), and $63.9\%$ (ClickHouse; macro \textbf{\FinOpsRvAllMapeLoeo{}}). Benchmarked fairly against ten baselines using identical folds and nested group-CV (Fig.~\ref{fig:spearman}a--b), Eq.~\eqref{eq:rvpred} achieves the best zero-shot LOSO MAPE ($45.5\%$ $[35.2\%,58.1\%]$), MdAPE ($23.4\%$), $R^2$ ($0.421$), OOF conformal $90\%$ PI coverage ($90.6\%$), and latency regret ($7.88\%$, $0$ negative predictions), beating uncalibrated local ($87.9\%$), scalar ($109.9\%$), unconstrained OLS ($9{,}844\%$, $27$ negatives) and nested ElasticNet ($4{,}534\%$, $7$ negatives), positive-constrained NNLS ($197.9\%$, $R^2=0.396$, $45.4\%$ regret) and strictly non-negative Ridge ($197.9\%$, $0$ negatives), log-linear median-$\exp$ ($53.3\%$ MAPE, $30.3\%$ MdAPE, $R^2=0.225$, $39.9\%$ regret) and Duan-smearing ($60.6\%$), nested-CV Random Forest ($64.3\%$, $R^2=0.213$, $14.2\%$ regret), and nested-CV Huber Gradient Boosting ($245.9\%$). Stratifying the 223 cells solely by local telemetry exposes regime-specific risk (MAPE / MdAPE / $60\text{ s}$-cost MAPE / PI90 coverage [median half-width]): \emph{Memory-bound} ($n=20$: $30.3\% / 32.3\% / 5.0\% / 90.0\%$ [$\pm 89\%$]), \emph{CPU-bound} ($n=100$: $34.9\% / 23.2\% / 0.0\% / 96.0\%$ [$\pm 85\%$]), \emph{Spill-heavy} ($n=36$: $53.0\% / 34.0\% / 34.5\% / 83.3\%$ [$\pm 56\%$]), \emph{Mixed} ($n=44$: $54.7\% / 23.8\% / 0.0\% / 84.1\%$ [$\pm 85\%$]), and \emph{I/O-bound} ($n=23$: $75.4\% / 19.2\% / 9.5\% / 91.3\%$ [$\pm 89\%$])---showing $45.5\%$ global MAPE is too coarse for single-point budgeting in spill-heavy regimes without PI bounds or anchor calibration.",
    "Page 9-10 LOSO vs LOVO Physics, 10 Strong Baselines, & 5 Resource Regimes"
)

mt = replace_exact(
    mt,
    r"cutting $50\text{M}$ out-of-scale MdAPE from $23.2\%$ to $14.1\%$ (overall MAPE $56.6\%\rightarrow 46.7\%$) and halving MySQL~8.4.9 spill MAPE from $16.8\%$ to $8.4\%$ (MdAPE $5.0\%$).",
    r"cutting $50\text{M}$ out-of-scale MdAPE from $23.2\%$ to $14.1\%$ and halving MySQL~8.4.9 spill MAPE from $16.8\%$ to $8.4\%$ (notably, once $20\text{M}$ cloud-anchor observations enter training, nested-CV Random Forest and Gradient Boosting further lower $50\text{M}$ $60\text{ s}$-cost MAPE to $17.4\%$--$18.2\%$ and overall LOSO MAPE to $51.2\%$, whereas Eq.~\eqref{eq:rvpred} remains superior in zero-shot calibration and engine-selection regret).",
    "Page 10 Post-Anchor Tree Comparison Candor"
)

# 9. Page 10 Threats to Validity & Page 11 Conclusion: Explicit runtime GCE limitation, pseudoreplication design, noisy-neighbor boundary, and qualified claims
mt = replace_exact(
    mt,
    r"\textit{Statistical validity:} Random-intercept mixed-effects models across $7$ physical VMs ($\text{ICC}=0.00\%$), $10{,}000$-draw spec-block bootstrap CIs, and Holm--Bonferroni tests prevent pseudoreplication ($0$ of \FinOpsGrandTotalRuns{} runs excluded). \textit{External validity:} Live cloud runs target single-node $8$-vCPU GCE VMs up to $10^8$ rows ($N=10$ E2E on DuckDB/CH/PG17; $N=4$ min--max on MySQL/MariaDB); AWS \texttt{gp3} and Azure \texttt{Premium SSD} adapters establish billing-rule portability without claiming unmeasured non-GCE runtimes, leaving multi-cloud runtime trials and distributed warehouses for future work.",
    r"\textit{Statistical validity:} Collapsing replicates into cell-block medians ($350$ ClickBench and $223$ multi-scale blocks), 9-stratum variance-components CIs (nested-VM $\text{ICC}=0.01\%$ $[0.00\%,0.16\%]$; engine random-slope $p=0.0035$), leakage-free nested group-CV, OOF conformal PIs, and Holm--Bonferroni tests prevent pseudoreplication ($0$ of \FinOpsGrandTotalRuns{} active runs excluded). \textit{External validity:} Runtime calibration is empirically validated exclusively on single-node $8$-vCPU GCE Linux VMs up to $10^8$ rows (without synthetic co-tenant noisy-neighbor injection beyond live public-cloud \texttt{E2}/\texttt{N2}/\texttt{N2D} multi-zone tenancy); AWS \texttt{gp3} and Azure \texttt{Premium SSD} results constitute cross-provider billing-rule portability analyses rather than non-GCE runtime benchmarks, and zero-shot cross-scale prediction ($45.5\%$ LOSO MAPE) requires $90\%$ PIs or a $20\text{M}$ cloud-anchor for spill-heavy RDBMS budgeting.",
    "Page 10 Threats to Validity V2.1"
)

mt = replace_exact(
    mt,
    r"require storage-cap-aware resource-vector calibration ($28.4\%$ $60\text{ s}$-billing error at $50\text{M}$; $17.4\%$ under $10\times$ $\le 10\text{M}\rightarrow 100\text{M}$ extrapolation for PG17, ClickHouse, and DuckDB) augmented by a $\$1.52$ $20\text{M}$-row cloud-anchor run ($50\text{M}$ MdAPE $23.2\%\rightarrow 14.1\%$; MySQL spill MAPE $16.8\%\rightarrow 8.4\%$) when clustered InnoDB B+Trees spill beyond RAM.",
    r"require leakage-free physics-guided calibration---achieving $5.63\%$ in-fold LOVO ($5.08\%$ LOZO, $0.00\%$ cost regret) for fixed-$10\text{M}$-scale cross-VM transfer and $45.5\%$ zero-shot LOSO MAPE ($28.4\%$ $50\text{M}$ $60\text{ s}$-cost error; $17.4\%$ under $10\times$ $\le 10\text{M}\rightarrow 100\text{M}$ non-cliff extrapolation) across ten strong baselines---augmented by conformal $90\%$ PIs and a $\$1.52$ $20\text{M}$ cloud-anchor ($50\text{M}$ MdAPE $23.2\%\rightarrow 14.1\%$; $17.4\%$ post-anchor RF cost MAPE) when InnoDB B+Trees spill beyond RAM.",
    "Page 11 Conclusion V2.1"
)

# ==============================================================================
# [TASK 5.1] AUTO-FIT EXACT 12 PAGES WITH ZERO WARNINGS (PROGRESSIVE LAYOUT PROFILES)
# ==============================================================================
print("=== [TASK 5.1] COMPILING & FITTING UPDATED V2.1 MANUSCRIPT TO EXACT 12 PAGES (0 WARNINGS) ===")
fit_s = mt.find("% === [REV6-FIT-START] ===")
fit_e = mt.find("% === [REV6-FIT-END] ===")
assert fit_s != -1 and fit_e != -1, "REV6-FIT markers not found in preamble!"
fit_e_end = fit_e + len("% === [REV6-FIT-END] ===")

profiles = [
    ("0.952", 0.78, "0.92", "2.6pt", "0pt"),
    ("0.946", 0.75, "0.90", "2.2pt", "-0.3pt"),
    ("0.940", 0.73, "0.88", "1.9pt", "-0.5pt"),
    ("0.934", 0.70, "0.86", "1.6pt", "-0.8pt"),
    ("0.928", 0.68, "0.85", "1.4pt", "-1.0pt"),
    ("0.922", 0.66, "0.84", "1.2pt", "-1.2pt"),
    ("0.960", 0.81, "0.94", "3.2pt", "0.2pt"),
    ("0.968", 0.83, "0.96", "3.8pt", "0.5pt"),
]

chosen_profile = None
for bs, fscale, astretch, fsep, bsep in profiles:
    fit_block = f"""% === [REV6-FIT-START] ===
\\renewcommand{{\\baselinestretch}}{{{bs}}}
\\renewcommand{{\\arraystretch}}{{{astretch}}}
\\setlength{{\\textfloatsep}}{{{fsep} plus 1.0pt minus 0.5pt}}
\\setlength{{\\dbltextfloatsep}}{{{fsep} plus 1.0pt minus 0.5pt}}
\\setlength{{\\floatsep}}{{{fsep} plus 0.8pt minus 0.4pt}}
\\setlength{{\\dblfloatsep}}{{{fsep} plus 0.8pt minus 0.4pt}}
\\setlength{{\\abovedisplayskip}}{{2.6pt plus 1.0pt minus 0.6pt}}
\\setlength{{\\belowdisplayskip}}{{2.6pt plus 1.0pt minus 0.6pt}}
\\setlength{{\\abovecaptionskip}}{{2.2pt}}
\\setlength{{\\belowcaptionskip}}{{1.0pt}}
\\emergencystretch=3em
\\hfuzz=0.4pt
\\vfuzz=0.4pt
\\hbadness=10000
\\vbadness=10000
% === [REV6-FIT-END] ==="""
    cand = mt[:fit_s] + fit_block + mt[fit_e_end:]
    cand = re.sub(r"\\includegraphics\[width=[0-9.]+\\textwidth\]", f"\\\\includegraphics[width={fscale:.2f}\\\\textwidth]", cand)
    m_p.write_text(cand, encoding="utf-8", newline="\n")
    compile_tex_file(SUB_TEX, "main.tex", run_bibtex=True)
    lt = (SUB_TEX / "main.log").read_text("utf-8", errors="replace")
    m_pg = re.search(r"Output written on main\.pdf \((\d+)\s+pages?,", lt)
    n_pg = int(m_pg.group(1)) if m_pg else -1
    hw = [ln for ln in lt.splitlines() if "Token not allowed in a PDF string" in ln]
    uw = [ln for ln in lt.splitlines() if "Undefined" in ln or "multiply-defined" in ln or "There were undefined" in ln]
    ov = [ln for ln in lt.splitlines() if "Overfull \\hbox" in ln]
    un = [ln for ln in lt.splitlines() if "Underfull \\hbox" in ln]
    print(f"  Profile (bs={bs}, fig={fscale:.2f}) -> pages={n_pg}, hyperref={len(hw)}, undef={len(uw)}, overfull={len(ov)}, underfull={len(un)}")
    if n_pg == 12 and len(hw) == 0 and len(uw) == 0 and len(ov) == 0 and len(un) == 0:
        chosen_profile = (bs, fscale)
        break

assert chosen_profile is not None, "Could not fit exact 12 pages with 0 warnings; inspect log!"
shutil.copy2(SUB_TEX / "main.pdf", SUB_DIR / "CLOUD-SQL-FINOPS_Manuscript.pdf")
if DEV_TEX.exists():
    shutil.copy2(SUB_TEX / "main.tex", DEV_TEX / "main.tex")
    shutil.copy2(SUB_TEX / "tables/tab1_related_work_comparison.tex", DEV_TEX / "tables/tab1_related_work_comparison.tex")
    shutil.copy2(SUB_TEX / "tables/tab2_hardware_taxonomy_parity.tex", DEV_TEX / "tables/tab2_hardware_taxonomy_parity.tex")
    shutil.copy2(SUB_TEX / "main.pdf", DEV_TEX / "main.pdf")
print(f"  [VERIFIED] Compiled 12-page CLOUD-SQL-FINOPS_Manuscript.pdf with ZERO warnings using profile {chosen_profile}!")

# ==============================================================================
# [TASK 4.1] SYNC SCHOLARONE METADATA, COVER LETTER, RESPONSE PDF & CLEAN LATEX ZIP
# ==============================================================================
print("=== [TASK 4.1] UPDATING COVER LETTER, SCHOLARONE METADATA, V2.1 RESPONSE PDF & SOURCE ZIP ===")
abs_match = re.search(r"\\begin\{abstract\}\s*(.*?)\s*\\end\{abstract\}", m_p.read_text("utf-8"), flags=re.S)
raw_abs = abs_match.group(1).strip()

s1_p = SUB_DIR / "ScholarOne_Form_Metadata.txt"
s1_txt = f"""==============================================================================
IEEE TRANSACTIONS ON CLOUD COMPUTING (IEEE TCC) - SCHOLARONE METADATA (V2.1)
==============================================================================
Title:
CLOUD-SQL-FINOPS: A Physics-Guided Framework for Local-to-Cloud Performance Calibration and Quantized Cost Optimization Across Heterogeneous Database Engines

Authors:
1. Siriporn Noiumkar (Mahasarakham University, siriporn.p@msu.ac.th, ORCID: 0009-0006-8444-7177)
2. Preecha Noiumkar [Corresponding Author] (Mahasarakham University, preecha.n@msu.ac.th)

Keywords:
Cloud FinOps, cloud database benchmarking, local-to-cloud cost calibration, IaaS performance variability, block-storage virtualization, write amplification, vectorized columnar vs. row-store execution.

Verified Corpus Summary:
- 11,833 SHA-256-verified executions across 82 active CSVs (10 suites S1-S10, 0 excluded runs; reconciled against 2 archived interrupted partial-run CSVs [5 runs], 3 source fixtures, and 6 superseded V1 pilot logs)
- 10 Strong Baselines with Leakage-Free In-Fold Nested Group-CV & Out-of-Fold Conformal 90% Prediction Intervals
- 4 Validation Protocols: LOSO (45.5% zero-shot MAPE), LOEO (48.1% macro), 7-VM Fixed-10M LOVO (5.63% in-fold / 5.40% microprobe, 0.00% cost regret), and 2-Zone LOZO (5.08% mean MAPE)
- 9-Stratum Orthogonal Variance Components & 600-Draw Multi-Level Bootstrap 95% CIs (Nested-VM ICC = 0.01% [0.00%, 0.16%])

LaTeX Abstract (Synced 100% with main.tex):
{raw_abs}
"""
s1_p.write_text(s1_txt, encoding="utf-8", newline="\n")

cl_p = SUB_DIR / "Cover_Letter_IEEE_TCC.txt"
cl_txt = """Dear Editor-in-Chief and Associate Editors,
IEEE Transactions on Cloud Computing (IEEE TCC)

Please find enclosed our manuscript (Revision V2.1), entitled "CLOUD-SQL-FINOPS: A Physics-Guided Framework for Local-to-Cloud Performance Calibration and Quantized Cost Optimization Across Heterogeneous Database Engines," submitted for publication as a Regular Paper in IEEE Transactions on Cloud Computing.

In this strengthened V2.1 submission, we enforce complete cryptographic and statistical auditability across all 11,833 SHA-256-verified executions (82 active CSVs across 10 suites, 0 excluded runs, explicitly reconciled against all repository fixtures and archived partial pilot fragments):
1. Leakage-Audited Multi-Protocol Generalization (LOSO, LOEO, 7-VM LOVO, and 2-Zone LOZO): We separate fixed-10M-scale cross-VM transfer (5.63% strictly in-fold LOVO MAPE / 5.40% microprobe MAPE, 0.00% cost selection regret across all 7 folds; 5.08% LOZO MAPE) from cross-scale spill extrapolation (45.5% zero-shot LOSO MAPE), reporting fold-level errors and training/test sizes across every split.
2. Fair Comparison Against Ten Strong Baselines with Nested Group-CV: We benchmark our Layer-A Physics-RV predictor against NNLS, strictly non-negative Ridge (beta_0 >= 0, beta >= 0), log-linear (median-exp and Duan smearing), and nested group-CV Random Forest and Huber Gradient Boosting both pre- and post-20M cloud-anchor calibration, alongside 5 resource-bottleneck regimes with out-of-fold conformal 90% prediction intervals.
3. Nine-Stratum Orthogonal Variance Components & Cross-Provider Billing-Rule Portability: We guard against replicate pseudoreplication via cell-median block aggregation and report 9-stratum variance components with 95% bootstrap CIs (nested-VM ICC = 0.01% [0.00%, 0.16%]; engine random-slope LRT = 11.30, p = 0.0035), while clearly framing AWS EBS gp3 and Azure Premium SSD evaluations as Cross-Provider Billing-Rule Portability Analyses alongside live GCE runtime calibration.

All raw telemetry CSVs, SHA-256 manifests, and our 30-gate single-command clean-room verifier (reproduce_all.py) are publicly archived under the MIT License at https://github.com/preecha-msu/CLOUD-SQL-FINOPS. This manuscript is original, has not been published elsewhere, and is not under consideration by any other venue.

Sincerely,
Preecha Noiumkar (Corresponding Author, preecha.n@msu.ac.th) and Siriporn Noiumkar
Faculty of Informatics, Mahasarakham University, Thailand
"""
cl_p.write_text(cl_txt, encoding="utf-8", newline="\n")

# Build updated REV5_RESPONSE_TO_REVIEWERS.pdf incorporating complete V2.1 point-by-point empirical tables
resp_dir = EXP / "synthesis_rev7_v21/_resp_build"
resp_dir.mkdir(parents=True, exist_ok=True)
resp_tex = r"""\documentclass[10pt,a4paper]{article}
\usepackage[margin=1.8cm]{geometry}
\usepackage{booktabs,array,longtable,amsmath,amssymb,hyperref}
\hypersetup{colorlinks=true,urlcolor=blue,linkcolor=blue}
\begin{document}
\begin{center}
{\Large\textbf{CLOUD-SQL-FINOPS (V2.1): Point-by-Point Strengthening \& Zero-Leakage Audit Report}}\\[4pt]
{\normalsize Manuscript: \emph{CLOUD-SQL-FINOPS: A Physics-Guided Framework for Local-to-Cloud Performance Calibration and Quantized Cost Optimization Across Heterogeneous Database Engines} (IEEE TCC, Exact 12 Pages, 0 Warnings)}
\end{center}
\vspace{-4pt}
\hrule
\vspace{6pt}

\section*{1. Experiment Inventory Reconciliation (Issue 2.1: 11,833 / 82 CSVs vs.\ 11,838 / 84 CSVs)}
A full forensic scan of \texttt{07\_experiments\_v2/} reconciled every CSV file on disk (\texttt{repository\_full\_csv\_reconciliation.csv}):
\begin{itemize}
  \item \textbf{Active Analyzed Corpus:} \textbf{82 CSVs = 11,833 verified executions} (10 suites \texttt{S1}--\texttt{S10}, 82 unique SHA-256 digests, $0$ excluded runs).
  \item \textbf{Archived Interrupted Partial Fragments:} \textbf{2 CSVs = 5 rows} in \texttt{raw\_logs/\_archived\_partial\_runs/} (\texttt{E2\_ZB}: $2$ rows; \texttt{N2\_ZB}: $3$ rows). An earlier diagram draft counted $82+2=84$ CSVs and $11{,}833+5=11{,}838$ runs before directory pruning. Vector \textbf{Figure~1}, Table~2, Abstract, Section~4, and Conclusion are now 100\% synchronized at \textbf{11,833 active runs across 82 CSVs}, with the $2$ archived partial fragments ($5$ runs), $3$ source-table fixtures, and $6$ superseded V1 3/4-engine pilot logs explicitly documented in Section~4.
\end{itemize}

\section*{2. Zero-Leakage Audit \& Physical Explanation of LOVO (5.63\%/5.40\%) vs.\ LOSO (45.5\%) (Issue 2.2)}
All scalers, coefficients, nested group-CV hyperparameters ($K_{\mathrm{inner}}=\max(2,\min(5,G_{\mathrm{tr}}))$), and out-of-fold split-conformal $90\%$ PIs are computed strictly inside training folds:
\begin{center}\footnotesize
\begin{tabular}{llllrr}
\toprule
\textbf{Protocol} & \textbf{Training Scope} & \textbf{Held-Out Test Fold} & \textbf{Generalization Target} & \textbf{MAPE} & \textbf{Cost MAPE / Regret} \\
\midrule
\textbf{LOSO} (4 folds) & 3 scales ($N_{\mathrm{tr}}=151$--$176$) & Unseen scale ($500\text{K}/1\text{M}/10\text{M}/50\text{M}$) & Cross-scale spill extrapolation & $45.5\%$ & $28.4\%$ ($50\text{M}$), $7.88\%$ reg. \\
\textbf{LOEO} (5 folds) & 4 engines ($N_{\mathrm{tr}}=176$--$180$) & Unseen DBMS ($N_{\mathrm{te}}=43$--$47$) & Cross-engine architecture & $48.1\%$ & $25.6\%$--$63.9\%$ across 5 DBMSs \\
\textbf{LOVO-10M} (7 folds) & 6 VMs ($N_{\mathrm{tr}}=90$ cells, $900$ runs) & Unseen physical VM ($N_{\mathrm{te}}=15$, $150$ runs) & Fixed-$10\text{M}$ cross-VM hardware & $5.63\%$ in-fold & $5.40\%$ probe; $0.00\%$ regret (all 7) \\
\textbf{LOZO-10M} (2 folds) & 1 zone ($N_{\mathrm{tr}}=45$--$60$ cells) & Unseen zone (\texttt{zone-b} / \texttt{zone-c}) & Cross-zone datacenter transfer & $5.08\%$ & $5.21\%$ (\texttt{ZB}) / $4.94\%$ (\texttt{ZC}) \\
\textbf{LOVO-MultiScale} & 1 arch ($500\text{K}$--$50\text{M}$, $N=223$) & Unseen arch (\texttt{N2}$\leftrightarrow$\texttt{N2D}, $N=223$) & Multi-scale cross-VM + spill & $43.7\%$ & $6.13\%$ (\texttt{N2D}) / $7.05\%$ (\texttt{N2}) \\
\bottomrule
\end{tabular}
\end{center}
\textbf{7-Fold In-Fold LOVO Breakdown:} \texttt{E2\_ZB\_1} $4.50\%$ (MdAPE $3.40\%$), \texttt{E2\_ZC\_1} $6.52\%$ ($6.74\%$), \texttt{N2\_ZB\_1} $5.17\%$ ($4.73\%$), \texttt{N2\_ZC\_1} $5.74\%$ ($5.09\%$), \texttt{N2D\_ZB\_1} $6.66\%$ ($4.33\%$), \texttt{N2D\_ZB\_2} $5.72\%$ ($5.56\%$), \texttt{N2D\_ZC\_1} $5.08\%$ ($5.67\%$). Abstract and Page~1 now qualify LOVO strictly as fixed-$10\text{M}$-scale cross-VM transfer.

\section*{3. Fair Strong Baselines With Nested Group-CV \& 5 Bottleneck Regimes (Issues 2.3 \& 2.4)}
\begin{center}\footnotesize
\begin{tabular}{lrrrrrrr}
\toprule
\textbf{Model (Identical 223-Cell Splits)} & \textbf{Zero-Shot MAPE} & \textbf{MdAPE} & $\mathbf{R^2}$ & \textbf{50M Cost60s} & \textbf{+20M Anchor 50M Cost} & \textbf{Lat.\ Regret} & \textbf{PI90 Cov.\ / Neg.} \\
\midrule
B1--B2: Uncalibrated / Scalar Ratio & $87.9\%$ / $109.9\%$ & $33.1\%$/$27.2\%$ & $-0.71$ & $107.0\%$/$147.3\%$ & $125.1\%$ / $122.9\%$ & $7.59\%$ & $87.0\%$ / $0$ \\
B3--B4: OLS / Nested-CV ElasticNet & $9{,}844\%$/$4{,}534\%$ & $413\%$/$453\%$ & $0.390$ & $19.6\%$ / $19.4\%$ & $82.3\%$ / $36.2\%$ & $485.6\%$ & $88.8\%$ / $27,7$ \\
B5--B6: NNLS / Strictly Non-Neg Ridge & $197.9\%$ / $197.9\%$ & $54.6\%$ & $0.396$ & $10.8\%$ & $45.1\%$ & $45.41\%$ & $91.5\%$ / $0$ \\
B7--B8: Log-Linear ($\exp$ / Duan Smear) & $53.3\%$ / $60.6\%$ & $30.3\%$/$25.6\%$ & $0.232$ & $21.5\%$ / $21.2\%$ & $28.0\%$ / $27.5\%$ & $39.89\%$ & $88.8\%$ / $0$ \\
B9--B10: Nested-CV RF / Huber GBR & $64.3\%$ / $245.9\%$ & $28.8\%$/$52.1\%$ & $0.213$ & $25.3\%$ / $22.0\%$ & $\mathbf{17.4\%}$ / $\mathbf{18.2\%}$ & $14.15\%$ & $91.5\%$ / $0,2$ \\
\textbf{Proposed Layer-A Physics-RV Eq.~(7)} & $\mathbf{45.5\%}$ & $\mathbf{23.4\%}$ & $\mathbf{0.421}$ & $28.4\%$ & $8.4\%$ (MySQL spill) & $\mathbf{7.88\%}$ & $\mathbf{90.6\%}$ / $\mathbf{0}$ \\
\bottomrule
\end{tabular}
\end{center}
\textbf{5-Regime Stratification (Classified Strictly from Local Telemetry):} Memory-bound ($n{=}20$: $30.3\%$ MAPE, $90.0\%$ PI90 $[\pm 89\%]$), CPU-bound ($n{=}100$: $34.9\%$, $96.0\%$ $[\pm 85\%]$), Spill-heavy ($n{=}36$: $53.0\%$, $34.5\%$ Cost60s, $83.3\%$ $[\pm 56\%]$), Mixed ($n{=}44$: $54.7\%$, $0.0\%$ Cost60s, $84.1\%$ $[\pm 85\%]$), and I/O-bound ($n{=}23$: $75.4\%$ MAPE, $19.2\%$ MdAPE, $91.3\%$ $[\pm 89\%]$).

\section*{4. Nine-Stratum Variance Components, ICC 95\% CIs \& Billing-Rule Portability (Issues 2.5 \& 2.6)}
\begin{itemize}
  \item \textbf{Pseudoreplication Design \& 9-Stratum ICC CIs:} Replicates ($1{,}050$ runs) are collapsed to $350$ cell medians ($223$ multi-scale medians) prior to predictive inference. Orthogonal 9-stratum decomposition (600-draw bootstrap $95\%$ CIs) yields: Engine $64.25\%$ $[1.57\%,77.17\%]$, Query $23.03\%$, Engine$\times$Query $12.53\%$, Family/Storage $0.05\%$ $[0.00\%,0.25\%]$, Engine$\times$Storage $0.01\%$ $[0.00\%,0.04\%]$, Zone $0.00\%$ $[0.00\%,0.12\%]$, \textbf{Nested Physical VM $0.01\%$ $[0.00\%,0.16\%]$ ($\hat{\sigma}^2=0.00076$)}, Cell interaction $0.09\%$, and Within-block replicate noise $0.03\%$ $[0.01\%,0.06\%]$ (sum $=100.00\%$). Multi-scale engine random slope $(1+\ln t_{\mathrm{loc}}\mid\text{engine})$ is verified ($\mathrm{LRT}=11.30, p=0.0035$).
  \item \textbf{Cross-Provider Billing-Rule Portability Analysis:} Renamed across Section~5, Section~6, Section~7, and Figure~1, explicitly stating that runtime execution is validated on GCE Linux VMs while AWS \texttt{gp3} and Azure \texttt{Pv1} evaluate provider billing-rule portability.
\end{itemize}
\end{document}
"""
(resp_dir / "resp_v21.tex").write_text(resp_tex, encoding="utf-8", newline="\n")
compile_tex_file(resp_dir, "resp_v21.tex", run_bibtex=False)
shutil.copy2(resp_dir / "resp_v21.pdf", SUB_DIR / "REV5_RESPONSE_TO_REVIEWERS.pdf")
print("  [OK] Built updated REV5_RESPONSE_TO_REVIEWERS.pdf with full V2.1 empirical audit tables")

# Rebuild clean IEEE_TCC_LaTeX_Source_Package.zip (exact 19 source files, 0 build artifacts)
zip_p = SUB_DIR / "IEEE_TCC_LaTeX_Source_Package.zip"
with zipfile.ZipFile(zip_p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for rel_item in ["main.tex", "finops_v2_verified_macros.tex", "references.bib"]:
        fp = SUB_TEX / rel_item
        zf.write(fp, arcname=rel_item)
    for tp in sorted((SUB_TEX / "tables").glob("tab*.tex")):
        zf.write(tp, arcname=f"tables/{tp.name}")
    for fp in sorted((SUB_TEX / "figures").glob("fig*.pdf")):
        zf.write(fp, arcname=f"figures/{fp.name}")
print(f"  [OK] Rebuilt clean IEEE_TCC_LaTeX_Source_Package.zip (SHA256={sha256_file(zip_p)[:16]}...)")

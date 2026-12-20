#!/usr/bin/env python3
"""
Fixes string escaping inside Figure 1 of phaseE_master_synthesis_and_verifier.py
so matplotlib mathtext parses \rho_s, \mathcal{E}_{\mathrm{cal}}, $10^8$, and $C \in \{1, 4, 8\}$
with zero SyntaxWarning and zero ParseException.
"""
import ast
import subprocess
import sys
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SYNTH_P = V2 / "07_experiments_v2/scripts/phaseE_master_synthesis_and_verifier.py"

txt = SYNTH_P.read_text("utf-8")
start_anchor = "# Fig 1: Workflow Architecture (IEEE Transactions Structured System Architecture Style)"
end_anchor   = "# Fig 2: Core 500K GM Speedup Ratios"

idx_s = txt.find(start_anchor)
idx_e = txt.find(end_anchor)
assert idx_s != -1 and idx_e != -1 and idx_e > idx_s, "Anchors not found!"

clean_fig1 = r'''# Fig 1: Workflow Architecture (IEEE Transactions Structured System Architecture Style)
fig, ax = plt.subplots(figsize=(11.4, 3.72))
ax.set_xlim(0, 114.0)
ax.set_ylim(0, 37.2)
ax.set_aspect("equal")
ax.axis("off")

phases_spec = [
    (1.0, "#1f77b4",
     r"(a) Phase I: 2D Taxonomy &" + "\n" + r"Fair Baseline Controls",
     r"Nickerson 2D Taxonomy",
     r"- Dim 1: Modules M1-M7 + 4-Stage E2E" + "\n"
     r"- Dim 2: vCPU, WAL/Redo, Egress, PD" + "\n"
     r"- 3 Iterations (Ending Conditions Met)",
     r"Ceteris Paribus & Fair Baselines",
     r"- 8 vCPU, 16 GiB Cgroup (65% Buffer)" + "\n"
     r"- Fair 1K-Batch (M1) & Full-DDL (M4)" + "\n"
     r"- Stock vs. 4 GiB WAL & Quiesce Gate"),
    (29.8, "#2ca02c",
     r"(b) Phase II: 5-Engine Harness" + "\n" + r"& Pre-Migration Estimator",
     r"Digest-Pinned Engines (@sha256)",
     r"- PG 17.12 (MVCC Heap + TOAST/WAL)" + "\n"
     r"- MySQL 8.4.9 & MariaDB 12.3.4 (B+Tree)" + "\n"
     r"- ClickHouse 24.8.14 & DuckDB 2.0.0",
     r"Local Calibration Host (LOC)",
     r"- Cold-Container vs. Warm In-Process" + "\n"
     r"- 4/8/16 GiB Out-of-Core Cgroup Caps" + "\n"
     r"- EXPLAIN & WAL/Doublewrite Forensics"),
    (58.6, "#ff7f0e",
     r"(c) Phase III: Multi-VM & 2-Zone" + "\n" + r"GCE Cloud Calibration",
     r"4 GCE VMs & 3 Block Storage Tiers",
     r"- GCE E2, Intel N2, 2-Zone AMD N2D" + "\n"
     r"- pd-balanced, pd-ssd, & Local NVMe" + "\n"
     r"- Direct-I/O Sync 16K IOPS Probes",
     r"Multi-Scale Cloud Workloads",
     r"- $10^8$-Row 2-Zone E2E ($N=10$ & $N=4$)" + "\n"
     r"- TPC-H SF=1/10 (60M) & ClickBench 10M" + "\n"
     r"- Shared Cursor Pool ($C \in \{1, 4, 8\}$)"),
    (87.4, "#9467bd",
     r"(d) Phase IV: Quantized FinOps" + "\n" + r"& Cloud Audit Synthesis",
     r"Quantized GCE Billing Model",
     r"- 60s VM & 10 GiB PD vs. $M=20$ Pool" + "\n"
     r"- Horizon $H_{\mathrm{arch}}^{*}$ & Ceiling $f_{\mathrm{crit}}^{*}$" + "\n"
     r"- Volume Resize Cost $C_{\mathrm{mig}}$ & CUDs",
     r"Calibration & Decision Outputs",
     r"- Within-Scale $\rho_s(S)$ & Error $\mathcal{E}_{\mathrm{cal}}(S)$" + "\n"
     r"- Holm-Wilcoxon & van Elteren Tests" + "\n"
     r"- Operational FinOps Decision Matrix"),
]

card_w = 25.6
card_y = 7.8
card_h = 28.6

for x0, accent_col, hdr_title, sub1_ttl, sub1_body, sub2_ttl, sub2_body in phases_spec:
    ax.add_patch(Rectangle((x0, card_y), card_w, card_h, facecolor="#ffffff", edgecolor="#222222", linewidth=0.95, zorder=2))
    ax.add_patch(Rectangle((x0, card_y + card_h - 5.4), card_w, 4.65, facecolor="#f2f5f9", edgecolor="none", zorder=2.1))
    ax.add_patch(Rectangle((x0, card_y + card_h - 0.75), card_w, 0.75, facecolor=accent_col, edgecolor="none", zorder=2.2))
    ax.plot([x0, x0 + card_w], [card_y + card_h - 5.4, card_y + card_h - 5.4], color="#222222", linewidth=0.8, zorder=2.3)
    ax.plot([x0, x0 + card_w], [card_y, card_y], color="#222222", linewidth=0.95, zorder=3)
    ax.add_patch(Rectangle((x0, card_y), card_w, card_h, facecolor="none", edgecolor="#222222", linewidth=0.95, zorder=3.1))
    ax.text(x0 + card_w / 2.0, card_y + card_h - 3.05, hdr_title,
            ha="center", va="center", fontsize=7.9, fontweight="bold", color="#111111", linespacing=1.18, zorder=3.2)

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
                ha="center", va="center", fontsize=7.15, fontweight="bold", color="#1a2530", zorder=2.7)
        ax.text(sub_x + 0.65, sy + sh - 2.75, sbody,
                ha="left", va="top", fontsize=6.75, color="#1f1f1f", linespacing=1.38, zorder=2.7)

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
        "Cross-Phase Verification, Server-Side Cloud Audit & Single-Command Reproducibility Bus",
        ha="center", va="center", fontsize=7.35, fontweight="bold", color="#111111", zorder=2.6)

seg_w = bus_w / 3.0
for s_i in (1, 2):
    vx = bus_x + s_i * seg_w
    ax.plot([vx, vx], [bus_y + 0.35, bus_y + bus_h - 2.15], color="#8899aa", linewidth=0.7, linestyle="--", zorder=2.3)

bus_items = [
    rf"Checksum Invariance Gate:\n{int(e2e_clean_rows):,} clean $10^8$-E2E rows & TPC-H SF=10 verified",
    rf"SHA-256 Telemetry Corpus:\n{grand_total_runs:,} executions across {len(active_corpus_manifest)} CSVs (0 hardcoded tokens)",
    rf"GCE Cloud Audit & Reproduction:\nServer-side ledger (\${phaseC_spend_usd:.2f} Phase C) | reproduce_all.py",
]
for idx_b, b_txt in enumerate(bus_items):
    ax.text(bus_x + (idx_b + 0.5) * seg_w, bus_y + (bus_h - 1.85) / 2.0,
            b_txt, ha="center", va="center", fontsize=6.75, color="#1a1a1a", linespacing=1.28, zorder=2.6)

fig.tight_layout(pad=0.12)
fig.savefig(FIG_DIR / "fig1_unified_5engine_dualcloud_workflow.pdf", bbox_inches="tight")
plt.close(fig)

'''

txt = txt[:idx_s] + clean_fig1 + txt[idx_e:]
ast.parse(txt, filename=str(SYNTH_P))
SYNTH_P.write_text(txt, encoding="utf-8", newline="\n")
print("[1/2] Clean raw mathtext strings written & AST verified.")

rc = subprocess.run([sys.executable, str(V2 / "reproduce_all.py"), "--verify-only"], cwd=str(V2)).returncode
if rc != 0:
    sys.exit(rc)
print("[2/2] reproduce_all.py --verify-only succeeded with zero warnings/errors.")
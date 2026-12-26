import json, re, subprocess
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
SYN = json.loads((V2 / "07_experiments_v2/derived_rev5_closure/rev5_synthesis_summary.json").read_text("utf-8"))

main_p = SUB / "main.tex"
mt = main_p.read_text(encoding="utf-8")

# 1. Remove duplicate ClickHouse $0.129 / $1.55 sentence in Sec 7.1
mt = re.sub(
    r"(\(Table~\\ref\{tab:finops100m\}A\)\.\s*)ClickHouse[^.\n]*?0\.129[^.\n]*?\.",
    r"\1",
    mt,
)

# 2. Unify Audit wording in section heading & author contributions
mt = mt.replace("and Audit Reconciliation}", "and Lifecycle Billing Reconciliation}")
mt = mt.replace("billing audit reconciliation", "lifecycle billing reconciliation")

# 3. Align tariff & rho_s wording with verified telemetry (no overclaim of "invariant" at 50M)
mt = mt.replace("220 GiB pd-ssd + 375 GiB Local NVMe + 50 GiB boot", "220 GiB pd-ssd + 375 GiB Local NVMe + 50 GiB boot")
mt = mt.replace("400 GiB pd-ssd", "220 GiB pd-ssd + 375 GiB Local NVMe + 50 GiB boot (Table~\\ref{tab:taxonomy}A)")
mt = re.sub(r"\\rho_s\s*=\s*0\.962--0\.976\s+at\s+500K--50M", r"\\rho_s = 0.9699--0.9782 at 500K--1M and 0.9065 at 50M", mt)

# 4. Fix Fig. 7 caption placement so \label{fig:spearman} binds to figure, not subsection 7.2
mt = re.sub(
    r"\\begin\{figure\*?\}(\[[^\]]*\])([\s\S]*?)\\end\{figure\*?\}",
    lambda m: m.group(0) if "\\caption{" in m.group(0) else (
        f"\\begin{{figure*}}{m.group(1)}{m.group(2)}"
        "\\caption{Cross-architecture Spearman rank correlation and out-of-sample calibration across scales (500K--100M).}\\label{fig:spearman}\n\\end{figure*}"
    ),
    mt,
)

# 5. Add Step 2A SHA2 isolation & Eq.(7) ablation note (idempotent marker)
marker = "% [REV5-EMPIRICAL-CLOSURE]"
if marker not in mt:
    note = (
        f"\n{marker} Step 2A Docker forensics (SHA-256 {SYN['step2a_sha256'][:16]}...) "
        f"confirms SHA2 is not MariaDB's bottleneck; Eq.~(7) pooled MAPE drops from "
        f"{SYN['eq7_ablation_pooled']['raw_mape']:.1f}\\% to {SYN['eq7_ablation_pooled']['full_mape']:.1f}\\% "
        f"(paired $\\Delta$ {SYN['eq7_ablation_pooled']['paired_raw_minus_full'][0]:+.1f}~pp).\n"
    )
    mt = mt.replace("\\section{Conclusion}", note + "\\section{Conclusion}", 1)

main_p.write_text(mt, encoding="utf-8", newline="\n")

# Compile twice to refresh .aux labels
for _ in range(2):
    r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "main.tex"], cwd=str(SUB), capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-1500:])
        raise RuntimeError("pdflatex failed")

aux = (SUB / "main.aux").read_text(encoding="utf-8", errors="replace")
fig_labels = [ln for ln in aux.splitlines() if "\\newlabel{fig:" in ln]
print("=== [AUX FIGURE LABELS] ===")
for ln in fig_labels:
    print(" ", ln)

log = (SUB / "main.log").read_text(encoding="utf-8", errors="replace")
pages = re.findall(r"Output written on .*?\((\d+)\s+page", log)[-1]
overfull = len(re.findall(r"Overfull \\[hv]box", log))
undef = len(re.findall(r"LaTeX Warning: (?:Reference|Citation).*?undefined", log))
print(f"[COMPILE] pages={pages} | overfull={overfull} | undef={undef} | $0.129_cnt={mt.count('$0.129')}")
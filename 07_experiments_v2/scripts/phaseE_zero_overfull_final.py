import hashlib, re, subprocess, sys, zipfile
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SUB_DIR = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
SYNTH_P = V2 / "07_experiments_v2/scripts/phaseE_master_synthesis_and_verifier.py"
LOG_P   = SUB_DIR / "main.log"

stxt = SYNTH_P.read_text("utf-8")

# Replace Eq. (6) and the adjacent inline calibration-error formula so neither exceeds IEEEtran column width
old_blk = r"""\begin{equation}\label{eq:payback}
H_{\mathrm{cal}}^{*} = \begin{cases}
0, & \Delta P \ge 0,\; \Delta \tau \le 0,\; C_{\mathrm{mig}} = 0, \\
+\infty, & \Delta P \le 0,\; (\Delta \tau > 0 \lor C_{\mathrm{mig}} > 0), \\
\dfrac{R_{\mathrm{exec}}^{(a,\tau)} f_{\mathrm{batch}} \Delta \tau / 3600 + C_{\mathrm{mig}}}{R_{\mathrm{stor}}^{(\tau)} \Delta P}, & \text{otherwise.}
\end{cases}
\end{equation}
To evaluate how accurately local workstation measurements ($t_{\mathrm{loc}}$) predict cloud execution cost without scale confounding, we evaluate both within-scale Spearman rank correlation $\rho_{s}(S)$ at fixed row count $S$ and median relative cost-ratio calibration error $\mathcal{E}_{\mathrm{cal}}(S) = \mathrm{median}_{i}\bigl|(t_{\mathrm{loc},i}^{\mathrm{BASE}}/t_{\mathrm{loc},i}^{\mathrm{OPT}}) / (t_{\mathrm{cld},i}^{\mathrm{BASE}}/t_{\mathrm{cld},i}^{\mathrm{OPT}}) - 1\bigr|$."""

new_blk = r"""\begin{equation}\label{eq:payback}
H_{\mathrm{cal}}^{*} = \begin{cases}
0, & \Delta P \ge 0 \land \Delta \tau \le 0 \land C_{\mathrm{mig}} = 0, \\
+\infty, & \Delta P \le 0 \text{ (otherwise)}, \\
\Psi_{\mathrm{mig}}, & \Delta P > 0 \text{ (otherwise)},
\end{cases}
\end{equation}
where $\Psi_{\mathrm{mig}} = \bigl(R_{\mathrm{exec}}^{(a,\tau)} f_{\mathrm{batch}} \Delta \tau / 3600 + C_{\mathrm{mig}}\bigr) / \bigl(R_{\mathrm{stor}}^{(\tau)} \Delta P\bigr)$ (up to active-hour deduction). To evaluate how accurately local workstation runs ($t_{\mathrm{loc}}$) predict cloud cost without scale confounding, we measure within-scale Spearman rank correlation $\rho_{s}(S)$ at fixed cardinality $S$ and median relative speedup-calibration error $\mathcal{E}_{\mathrm{cal}}(S) = \mathrm{median}_{i}\lvert \mathcal{S}_{\mathrm{loc},i}/\mathcal{S}_{\mathrm{cld},i} - 1\rvert$, where $\mathcal{S}_{i} = t_{i}^{\mathrm{BASE}}/t_{i}^{\mathrm{OPT}}$."""

assert old_blk in stxt, "Target Eq. (6) block not found in synthesis script"
stxt = stxt.replace(old_blk, new_blk)
SYNTH_P.write_text(stxt, encoding="utf-8", newline="\n")

r_rep = subprocess.run([sys.executable, str(V2 / "reproduce_all.py"), "--verify-only"], cwd=str(V2))
if r_rep.returncode != 0:
    sys.exit(r_rep.returncode)

log_after = LOG_P.read_text("utf-8", errors="replace")
over_after = re.findall(r"Overfull \\hbox \([0-9.]+pt too wide\)", log_after)
print(f"\n[FINAL OVERFULL \\hbox COUNT] = {len(over_after)}")
for ln in log_after.splitlines():
    if "Overfull \\hbox" in ln:
        print("  Remaining:", ln)

zip_out = V2 / "08_analysis_and_manuscript_v2/IEEE_TCC_CLOUD_SQL_FINOPS_Submission.zip"
include_files = [
    SUB_DIR / "main.tex",
    SUB_DIR / "finops_v2_verified_macros.tex",
    SUB_DIR / "references.bib",
    SUB_DIR / "main.bbl",
    SUB_DIR / "main.pdf",
    SUB_DIR / "artifact_verification_manifest.json",
] + sorted((SUB_DIR / "tables").glob("tab*.tex")) + sorted((SUB_DIR / "figures").glob("fig*.pdf"))

with zipfile.ZipFile(zip_out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for fp in include_files:
        if fp.exists():
            zf.write(fp, fp.relative_to(SUB_DIR))

print(f"[SUBMISSION BUNDLE FINALIZED] {zip_out} ({zip_out.stat().st_size:,} bytes | sha256={hashlib.sha256(zip_out.read_bytes()).hexdigest()[:24]}...)")
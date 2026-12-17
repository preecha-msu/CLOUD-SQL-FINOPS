import hashlib, re, subprocess, sys, zipfile
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SUB_DIR = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
SYNTH_P = V2 / "07_experiments_v2/scripts/phaseE_master_synthesis_and_verifier.py"
LOG_P   = SUB_DIR / "main.log"

stxt = SYNTH_P.read_text("utf-8")

# 1) Compact Eq. (1): eq:qbill so it fits cleanly inside a single IEEEtran column
old_eq1 = r"""\begin{equation}\label{eq:qbill}
P_{\mathrm{gib}}(D_{\mathrm{disk}}) = \begin{cases}
P_{\mathrm{fixed}}, & \text{static un-resized PD,}\\
\max\!\bigl(10,\, \lceil \eta D_{\mathrm{disk}} / 1024 \rceil\bigr), & \text{standalone right-sized PD,}\\
\tfrac{1}{M}\Bigl\lceil \sum_{m=1}^{M} \eta D_{\mathrm{disk},m} / 1024 \Bigr\rceil, & \text{shared $M$-table warehouse pool.}
\end{cases}
\end{equation}"""

new_eq1 = r"""\begin{equation}\label{eq:qbill}
P_{\mathrm{gib}}(D_{\mathrm{disk}}) = \begin{cases}
P_{\mathrm{fixed}}, & \text{static PD,}\\
\max\bigl(10,\lceil \eta D_{\mathrm{disk}}/1024\rceil\bigr), & \text{standalone,}\\
\tfrac{1}{M}\bigl\lceil \textstyle\sum_{m=1}^{M}\eta D_{\mathrm{disk},m}/1024\bigr\rceil, & M\text{-pool.}
\end{cases}
\end{equation}"""

# 2) Multi-line split Eq. (3): eq:hourly
old_eq3 = r"""\begin{equation}\label{eq:hourly}
R_{\mathrm{exec}}^{(a,\tau)}(\phi_{\mathrm{cud}}) = \phi_{\mathrm{cud}} R_{\mathrm{vm}}^{(a)} + \frac{P_{\mathrm{exec}} R_{\mathrm{stor}}^{(\tau)} + P_{\mathrm{nvme}} R_{\mathrm{nvme}} + P_{\mathrm{boot}} R_{\mathrm{boot}}}{H_{\mathrm{mo}}}.
\end{equation}"""

new_eq3 = r"""\begin{equation}\label{eq:hourly}
\begin{split}
R_{\mathrm{exec}}^{(a,\tau)}(\phi_{\mathrm{cud}}) &= \phi_{\mathrm{cud}} R_{\mathrm{vm}}^{(a)} \\
&\quad + \frac{P_{\mathrm{exec}} R_{\mathrm{stor}}^{(\tau)} + P_{\mathrm{nvme}} R_{\mathrm{nvme}} + P_{\mathrm{boot}} R_{\mathrm{boot}}}{H_{\mathrm{mo}}}.
\end{split}
\end{equation}"""

# 3) Compact Eq. (6): eq:payback
old_eq6 = r"""\begin{equation}\label{eq:payback}
H_{\mathrm{cal}}^{*} = \begin{cases}
0, & \text{if } \Delta P \ge 0 \land \Delta \tau \le 0 \land C_{\mathrm{mig}} = 0, \\
+\infty, & \text{if } \Delta P \le 0 \land (\Delta \tau > 0 \lor C_{\mathrm{mig}} > 0), \\
\dfrac{R_{\mathrm{exec}}^{(a,\tau)} f_{\mathrm{batch}} \Delta \tau / 3600 + C_{\mathrm{mig}}}{R_{\mathrm{stor}}^{(\tau)} \Delta P}, & \text{otherwise (up to active-hour deduction).}
\end{cases}
\end{equation}"""

new_eq6 = r"""\begin{equation}\label{eq:payback}
H_{\mathrm{cal}}^{*} = \begin{cases}
0, & \Delta P \ge 0,\; \Delta \tau \le 0,\; C_{\mathrm{mig}} = 0, \\
+\infty, & \Delta P \le 0,\; (\Delta \tau > 0 \lor C_{\mathrm{mig}} > 0), \\
\dfrac{R_{\mathrm{exec}}^{(a,\tau)} f_{\mathrm{batch}} \Delta \tau / 3600 + C_{\mathrm{mig}}}{R_{\mathrm{stor}}^{(\tau)} \Delta P}, & \text{otherwise.}
\end{cases}
\end{equation}"""

assert old_eq1 in stxt, "old_eq1 not matched"
assert old_eq3 in stxt, "old_eq3 not matched"
assert old_eq6 in stxt, "old_eq6 not matched"

stxt = stxt.replace(old_eq1, new_eq1).replace(old_eq3, new_eq3).replace(old_eq6, new_eq6)
SYNTH_P.write_text(stxt, encoding="utf-8", newline="\n")
print("[EQUATIONS UPDATED] Patched Eqs. (1), (3), and (6) for narrow IEEEtran column width.")

r_rep = subprocess.run([sys.executable, str(V2 / "reproduce_all.py"), "--verify-only"], cwd=str(V2))
if r_rep.returncode != 0:
    sys.exit(r_rep.returncode)

log_after = LOG_P.read_text("utf-8", errors="replace")
over_after = re.findall(r"Overfull \\hbox \([0-9.]+pt too wide\)", log_after)
print(f"\n[FINAL OVERFULL \\hbox COUNT] = {len(over_after)}")
for ln in log_after.splitlines():
    if "Overfull \\hbox" in ln:
        print("  Remaining:", ln)

# Rebuild submission ZIP bundle with the clean zero-overfull PDF & TeX sources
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

print(f"[UPDATED SUBMISSION ZIP] {zip_out.name} ({zip_out.stat().st_size:,} bytes | sha256={hashlib.sha256(zip_out.read_bytes()).hexdigest()[:24]}...)")
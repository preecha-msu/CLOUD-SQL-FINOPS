import ast
from pathlib import Path

synth_p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\phaseE_master_synthesis_and_verifier.py")
txt = synth_p.read_text("utf-8")

old_eq5 = r"""\begin{equation}\label{eq:ret}
C_{\mathrm{ret}}^{(\tau)}(\mathbf{r}, H_{\mathrm{cal}}) = P_{\mathrm{gib}}(D_{\mathrm{disk}})\, R_{\mathrm{stor}}^{(\tau)} \max\!\Bigl(0,\, H_{\mathrm{cal}} - \frac{N_{\mathrm{runs}}\,\tau_{\mathrm{bill}}(t_{\mathrm{elap}})}{3600 H_{\mathrm{mo}}}\Bigr).
\end{equation}"""

new_eq5 = r"""\begin{equation}\label{eq:ret}
\begin{split}
C_{\mathrm{ret}}^{(\tau)}(\mathbf{r}, H_{\mathrm{cal}}) &= P_{\mathrm{gib}}(D_{\mathrm{disk}})\, R_{\mathrm{stor}}^{(\tau)} \\
&\quad \times \max\!\Bigl(0,\, H_{\mathrm{cal}} - \frac{N_{\mathrm{runs}}\,\tau_{\mathrm{bill}}(t_{\mathrm{elap}})}{3600 H_{\mathrm{mo}}}\Bigr).
\end{split}
\end{equation}"""

old_eq6 = r"""\begin{equation}\label{eq:payback}
H_{\mathrm{arch}}^{*} = \max\!\Bigl(0,\, \frac{\Delta C_{\mathrm{exec}} + C_{\mathrm{mig}}}{R_{\mathrm{stor}}^{(\tau)} \Delta P} + \Psi_{\mathrm{ded}}\Bigr), \quad
f_{\mathrm{crit}}^{*} = \frac{R_{\mathrm{stor}}^{(\tau)} \Delta P}{\max(0,\, \Delta C_{\mathrm{exec}})},
\end{equation}"""

new_eq6 = r"""\begin{equation}\label{eq:payback}
\begin{aligned}
H_{\mathrm{arch}}^{*} &= \max\!\Bigl(0,\, \frac{\Delta C_{\mathrm{exec}} + C_{\mathrm{mig}}}{R_{\mathrm{stor}}^{(\tau)} \Delta P} + \Psi_{\mathrm{ded}}\Bigr), \\
f_{\mathrm{crit}}^{*} &= \frac{R_{\mathrm{stor}}^{(\tau)} \Delta P}{\max(0,\, \Delta C_{\mathrm{exec}})},
\end{aligned}
\end{equation}"""

assert old_eq5 in txt, "old_eq5 not matched!"
assert old_eq6 in txt, "old_eq6 not matched!"

txt = txt.replace(old_eq5, new_eq5).replace(old_eq6, new_eq6)
ast.parse(txt, filename=str(synth_p))
synth_p.write_text(txt, encoding="utf-8", newline="\n")
print("[FIXED & AST VERIFIED] Wrapped Eq. (5) and Eq. (6) cleanly within single IEEEtran column width.")
from pathlib import Path
import subprocess, sys

SCRIPT = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\build_definitive_v2_full_q1_manuscript.py")
src = SCRIPT.read_text(encoding="utf-8")

# 1. Fix unescaped % in Table 7 PARETO_NOTES["M7_OPT"]
src = src.replace(
    '"M7_OPT":  "DuckDB ZSTD (-81.8% SSD) / MySQL Zlib (-53.1%)"',
    r'"M7_OPT":  r"DuckDB ZSTD (-81.8\% SSD) / MySQL Zlib (-53.1\%)"'
)

# 2. Fix author typo in wang2023tcc BibTeX
src = src.replace("Li,isi", "Li, X.")

# 3. Add ragged-right column type L{...} to main.tex preamble & exact Acknowledgments page marker
src = src.replace(
    r"\usepackage{microtype}",
    r"\usepackage{microtype}" + "\n" + r"\newcolumntype{L}[1]{>{\raggedright\arraybackslash}p{#1}}"
)
src = src.replace(
    r"\loop\ifx\@dbldeferlist\@empty\else\clearpage\repeat" + "\n" + r"\makeatother",
    r"\loop\ifx\@dbldeferlist\@empty\else\clearpage\repeat" + "\n"
    + r"\protected@write\@auxout{}{\string\newlabel{marker:ack_refs}{{ACK}{\thepage}}}" + "\n"
    + r"\makeatother"
)

# 4. Eliminate Overfull/Underfull \hbox in wide tables via L{...} and \resizebox{\textwidth}{!}
src = src.replace(
    r"\begin{tabular}{@{}llccccc@{}}",
    r"\resizebox{\textwidth}{!}{%" + "\n" + r"\begin{tabular}{@{}llccccc@{}}"
).replace(
    "**M1--M7 Full** & **4 Engines ($10^3$--$10^8$)** & **On-Prem + Live GCP** & **3-Regime + $\\tau_{\\mathrm{lic}}, U^*$** & **PII/ErrLog + M7 Comp.** \\\\\n\\bottomrule\n\\end{tabular}",
    "**M1--M7 Full** & **4 Engines ($10^3$--$10^8$)** & **On-Prem + Live GCP** & **3-Regime + $\\tau_{\\mathrm{lic}}, U^*$** & **PII/ErrLog + M7 Comp.** \\\\\n\\bottomrule\n\\end{tabular}}"
)
src = src.replace(
    r"\textbf{\textsc{PLSQL-FINOPS} (Ours)} & \textbf{Cross-engine in-DB Big Data \& FinOps} & \textbf{M1--M7 Full} & \textbf{4 Engines ($10^3$--$10^8$)} & \textbf{On-Prem + Live GCP} & \textbf{3-Regime + $\tau_{\mathrm{lic}}, U^*$} & \textbf{PII/ErrLog + M7 Comp.} \\" + "\n" + r"\bottomrule" + "\n" + r"\end{tabular}",
    r"\textbf{\textsc{PLSQL-FINOPS} (Ours)} & \textbf{Cross-engine in-DB Big Data \& FinOps} & \textbf{M1--M7 Full} & \textbf{4 Engines ($10^3$--$10^8$)} & \textbf{On-Prem + Live GCP} & \textbf{3-Regime + $\tau_{\mathrm{lic}}, U^*$} & \textbf{PII/ErrLog + M7 Comp.} \\" + "\n" + r"\bottomrule" + "\n" + r"\end{tabular}}"
)

src = src.replace(
    r"\begin{tabular}{@{}llp{3.9cm}p{2.5cm}llp{2.6cm}@{}}",
    r"\resizebox{\textwidth}{!}{%" + "\n" + r"\begin{tabular}{@{}llL{3.7cm}L{2.3cm}llL{2.5cm}@{}}"
).replace(
    r"Reduces persistent \texttt{pd-ssd} GiB-month footprint \\" + "\n" + r"\bottomrule" + "\n" + r"\end{tabular}",
    r"Reduces persistent \texttt{pd-ssd} GiB-month footprint \\" + "\n" + r"\bottomrule" + "\n" + r"\end{tabular}}"
)

# 5. Break Equations (2), (3), and (4) into clean 2-line aligned blocks (0 Overfull \hbox)
src = src.replace(
    r"""\begin{equation}\label{eq:onprem}
C_{\mathrm{OnPrem}} = \frac{t_{\mathrm{hr}}}{N_{100\mathrm{M}}}\left[\left(\frac{H}{8760L} + \frac{M_{\mathrm{ann}}}{8760}\right)\phi_{\mathrm{core}} + (P_{\mathrm{idle}} + P_{\mathrm{dyn}}\phi_{\mathrm{core}})e_{\mathrm{kwh}}\right].
\end{equation}""",
    r"""\begin{equation}\label{eq:onprem}
\begin{aligned}
C_{\mathrm{OnPrem}} = \frac{t_{\mathrm{hr}}}{N_{100\mathrm{M}}}\Biggl[&\left(\frac{H}{8760L} + \frac{M_{\mathrm{ann}}}{8760}\right)\phi_{\mathrm{core}} \\
&+ (P_{\mathrm{idle}} + P_{\mathrm{dyn}}\phi_{\mathrm{core}})e_{\mathrm{kwh}}\Biggr].
\end{aligned}
\end{equation}"""
)

src = src.replace(
    r"""\begin{equation}\label{eq:gcp_cost}
C_{\mathrm{GCP}}^{(m)}(\delta) = \frac{1-\delta}{N_{100\mathrm{M}}}\left[(R_{\mathrm{vm}} + \mathbb{I}_{\mathrm{incl}}\Delta R_{\mathrm{lic}})t_{\mathrm{hr}} + \frac{P_{\mathrm{reads}}}{10^6}c_{\mathrm{io}} + E_{\mathrm{GB}}c_{\mathrm{egr}}\right].
\end{equation}""",
    r"""\begin{equation}\label{eq:gcp_cost}
\begin{aligned}
C_{\mathrm{GCP}}^{(m)}(\delta) = \frac{1-\delta}{N_{100\mathrm{M}}}\Biggl[&(R_{\mathrm{vm}} + \mathbb{I}_{\mathrm{incl}}\Delta R_{\mathrm{lic}})t_{\mathrm{hr}} \\
&+ \frac{P_{\mathrm{reads}}}{10^6}c_{\mathrm{io}} + E_{\mathrm{GB}}c_{\mathrm{egr}}\Biggr].
\end{aligned}
\end{equation}"""
)

src = src.replace(
    r"""\begin{equation}\label{eq:oci_cost}
C_{\mathrm{OCI}}^{(m)}(\delta) = \frac{1-\delta}{N_{100\mathrm{M}}}\left[R_{\mathrm{OCI}}^{(m)}t_{\mathrm{hr}} + \frac{P_{\mathrm{reads}}}{10^6}c_{\mathrm{io}}^{\mathrm{OCI}} + \max(0, E_{\mathrm{GB}} - E_{\mathrm{free}}^{\mathrm{batch}})c_{\mathrm{over}}\right].
\end{equation}""",
    r"""\begin{equation}\label{eq:oci_cost}
\begin{aligned}
C_{\mathrm{OCI}}^{(m)}(\delta) = \frac{1-\delta}{N_{100\mathrm{M}}}\Biggl[&R_{\mathrm{OCI}}^{(m)}t_{\mathrm{hr}} + \frac{P_{\mathrm{reads}}}{10^6}c_{\mathrm{io}}^{\mathrm{OCI}} \\
&+ \max\bigl(0, E_{\mathrm{GB}} - E_{\mathrm{free}}^{\mathrm{batch}}\bigr)c_{\mathrm{over}}\Biggr].
\end{aligned}
\end{equation}"""
)

SCRIPT.write_text(src, encoding="utf-8", newline="\n")
print("[OK] Patched Table 7 %, BibTeX typo, Table 1-2 widths & Equations 2-4 line breaks.", flush=True)
subprocess.run([sys.executable, str(SCRIPT)], check=True)
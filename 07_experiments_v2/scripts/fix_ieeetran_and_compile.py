import re, shutil, subprocess, zipfile
from pathlib import Path

V2_ROOT = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ANA_DIR = V2_ROOT / "08_analysis_and_manuscript_v2"
SUB_DIR = ANA_DIR / "ieee_tcc_submission"
FIG_DIR = SUB_DIR / "figures"

# 1. Copy verified macros directly into submission folder so local & Overleaf paths match 100%
shutil.copy2(ANA_DIR / "finops_v2_verified_macros.tex", SUB_DIR / "finops_v2_verified_macros.tex")

# 2. Patch main.tex:
#    - Fix \IEEEdisplaynotroughpageabstractindextext -> \IEEEdisplaynontitleabstractindextext
#    - Use local \input{finops_v2_verified_macros.tex}
#    - Replace \url{...} inside \thanks{...} with \texttt{...} (safe in moving arguments)
#    - Add IEEEtran lineage citations & \clearpage float barrier before References
bib_path = SUB_DIR / "references.bib"
bib_txt  = bib_path.read_text(encoding="utf-8")
if "yu2022tcc" not in bib_txt:
    bib_txt += r"""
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
"""
    bib_path.write_text(bib_txt, encoding="utf-8")

tex_path = SUB_DIR / "main.tex"
tex = tex_path.read_text(encoding="utf-8")

tex = tex.replace(r"\input{../finops_v2_verified_macros.tex}", r"\input{finops_v2_verified_macros.tex}")
tex = tex.replace(r"\IEEEdisplaynotroughpageabstractindextext", r"\IEEEdisplaynontitleabstractindextext")
tex = tex.replace(
    r"\url{https://github.com/preecha-msu/PLSQL-FINOPS}",
    r"\texttt{https://github.com/preecha-msu/PLSQL-FINOPS}"
)
tex = tex.replace(
    r"\cite{hashem2015rise,sivarajah2017critical,harby2025datalakehouse}",
    r"\cite{zhou2014transformation,ferretti2014qos,hashem2015rise,sivarajah2017critical,harby2025datalakehouse}"
)
if r"\clearpage" not in tex:
    tex = tex.replace(r"\bibliographystyle{IEEEtran}", "\\clearpage\n\\bibliographystyle{IEEEtran}")

tex_path.write_text(tex, encoding="utf-8")
print("[1/4] Patched main.tex & references.bib cleanly.")

# 3. Compile full 4-step pipeline: pdflatex -> bibtex -> pdflatex -> pdflatex
miktex_bin = Path(r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64")
pdflatex   = str(miktex_bin / "pdflatex.exe") if (miktex_bin / "pdflatex.exe").exists() else (shutil.which("pdflatex") or "pdflatex")
bibtex     = str(miktex_bin / "bibtex.exe")   if (miktex_bin / "bibtex.exe").exists()   else (shutil.which("bibtex")   or "bibtex")

steps = [
    ("pdflatex pass 1", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
    ("bibtex",          [bibtex, "main"]),
    ("pdflatex pass 2", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
    ("pdflatex pass 3", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
]

print("[2/4] Running 3-pass pdflatex + bibtex...")
for label, cmd in steps:
    r = subprocess.run(cmd, cwd=str(SUB_DIR), capture_output=True, text=True)
    print(f"  -> {label:<16} : exit={r.returncode}")
    if r.returncode != 0:
        print("  [ERROR TAIL]\n" + (r.stdout + "\n" + r.stderr)[-1500:])
        raise SystemExit(r.returncode)

pdf_fp = SUB_DIR / "main.pdf"
out_pdf = ANA_DIR / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
shutil.copy2(pdf_fp, out_pdf)
print(f"[3/4] Compiled PDF Ready: {out_pdf} ({out_pdf.stat().st_size:,} bytes)")

# Verify zero undefined citations/references in main.log & check float page order from main.aux
log_txt = (SUB_DIR / "main.log").read_text(encoding="utf-8", errors="ignore")
undefs  = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "undefined" in ln]
pages_m = re.search(r"Output written on main\.pdf \((\d+) pages", log_txt)
n_pages = int(pages_m.group(1)) if pages_m else -1
print(f"  -> Total Pages = {n_pages} | Undefined warnings = {len(undefs)}")

aux_txt = (SUB_DIR / "main.aux").read_text(encoding="utf-8", errors="ignore")
for m in re.finditer(r"\\newlabel\{((?:fig|tab):[^\}]+)\}\{\{[^\}]*\}\{(\d+)\}", aux_txt):
    print(f"  -> Float {m.group(1):<18} : Page {m.group(2)}")

# 4. Repack clean Overleaf ZIP (self-contained flat structure + figures/)
zip_fp = ANA_DIR / "PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip"
with zipfile.ZipFile(zip_fp, "w", zipfile.ZIP_DEFLATED) as zf:
    zf.write(SUB_DIR / "main.tex", arcname="main.tex")
    zf.write(SUB_DIR / "references.bib", arcname="references.bib")
    zf.write(SUB_DIR / "finops_v2_verified_macros.tex", arcname="finops_v2_verified_macros.tex")
    for fpdf in sorted(FIG_DIR.glob("*.pdf")):
        zf.write(fpdf, arcname=f"figures/{fpdf.name}")

print(f"[4/4] Repacked Self-Contained Overleaf ZIP: {zip_fp} ({zip_fp.stat().st_size:,} bytes)")
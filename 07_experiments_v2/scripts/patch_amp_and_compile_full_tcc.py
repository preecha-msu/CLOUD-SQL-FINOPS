import re, shutil, subprocess, zipfile
from pathlib import Path

V2_ROOT = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ANA_DIR = V2_ROOT / "08_analysis_and_manuscript_v2"
SUB_DIR = ANA_DIR / "ieee_tcc_submission"
FIG_DIR = SUB_DIR / "figures"
TBL_DIR = SUB_DIR / "tables"

# 1. Fix ragged-right columns in Table I (eliminates narrow-column Underfull \hbox)
tab1_p = TBL_DIR / "tab1_taxonomy_parity.tex"
if tab1_p.exists():
    t1 = tab1_p.read_text(encoding="utf-8")
    t1 = t1.replace("llp{4.8cm}p{4.8cm}l", "llL{4.7cm}L{4.7cm}l")
    tab1_p.write_text(t1, encoding="utf-8", newline="\n")

# 2. Sanitize main.tex using lambda replacements (zero Python 3.13 re.sub escape risk!)
tex_p = SUB_DIR / "main.tex"
tex   = tex_p.read_text(encoding="utf-8")

tex = tex.replace("`pd-ssd`", r"\texttt{pd-ssd}")

if r"\usepackage{array}" not in tex:
    tex = tex.replace(
        r"\usepackage{booktabs}",
        "\\usepackage{array}\n\\usepackage{booktabs}\n\\newcolumntype{L}[1]{>{\\raggedright\\arraybackslash}p{#1}}"
    )

float_tuning = (
    "\\setcounter{dbltopnumber}{3}\n"
    "\\setcounter{topnumber}{3}\n"
    "\\renewcommand{\\dbltopfraction}{0.94}\n"
    "\\renewcommand{\\topfraction}{0.94}\n"
    "\\renewcommand{\\dblfloatpagefraction}{0.82}\n"
    "\\renewcommand{\\textfraction}{0.05}\n"
)
if r"\setcounter{dbltopnumber}{3}" not in tex:
    tex = tex.replace(r"\begin{document}", float_tuning + r"\begin{document}", 1)

# Auto-escape bare '&' outside tabular/aligned/array environments
env_pat = re.compile(r"(\\begin\{(?:tabular\*?|aligned|array)\}[\s\S]*?\\end\{(?:tabular\*?|aligned|array)\})")
parts = env_pat.split(tex)
cleaned_parts = []
fixed_count = 0
for idx, part in enumerate(parts):
    if idx % 2 == 1:
        cleaned_parts.append(part)
    else:
        out_lines = []
        for ln in part.splitlines():
            m_cmt = re.search(r"(?<!\\)%", ln)
            code_part = ln[:m_cmt.start()] if m_cmt else ln
            cmt_part  = ln[m_cmt.start():] if m_cmt else ""
            new_code, n_sub = re.subn(r"(?<!\\)&", lambda _: r"\&", code_part)
            fixed_count += n_sub
            out_lines.append(new_code + cmt_part)
        cleaned_parts.append("\n".join(out_lines))

tex = "".join(cleaned_parts)

# Add exact page-audit label right before Acknowledgments using lambda (immune to \c escape error)
ack_repl = "\\clearpage\n\\clearpage\n\\phantomsection\\label{marker:ack_refs}\n\\section*{Acknowledgments}"
if "marker:ack_refs" not in tex:
    tex = re.sub(
        r"\\clearpage\s*\\section\*\{Acknowledgments\}",
        lambda _: ack_repl,
        tex
    )

tex_p.write_text(tex, encoding="utf-8", newline="\n")
print(f"=== [1/4] Sanitized main.tex (Auto-escaped {fixed_count} prose '&' instance(s)) ===")

# 3. Compile full 4-step pipeline: pdflatex -> bibtex -> pdflatex -> pdflatex
miktex_bin = Path(r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64")
pdflatex = str(miktex_bin / "pdflatex.exe") if (miktex_bin / "pdflatex.exe").exists() else "pdflatex"
bibtex   = str(miktex_bin / "bibtex.exe")   if (miktex_bin / "bibtex.exe").exists()   else "bibtex"

print("=== [2/4] Compiling Full 8-Section IEEEtran Regular Paper (3-Pass pdflatex + bibtex) ===")
for label, cmd in [
    ("pdflatex pass 1", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
    ("bibtex",          [bibtex, "main"]),
    ("pdflatex pass 2", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
    ("pdflatex pass 3", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
]:
    r = subprocess.run(cmd, cwd=str(SUB_DIR), capture_output=True, text=True)
    print(f"  -> {label:<16} : exit={r.returncode}")
    if r.returncode != 0:
        print((r.stdout + "\n" + r.stderr)[-1800:])
        raise SystemExit(r.returncode)

out_pdf = ANA_DIR / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
try:
    shutil.copy2(SUB_DIR / "main.pdf", out_pdf)
except PermissionError:
    out_pdf = ANA_DIR / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript-Full.pdf"
    shutil.copy2(SUB_DIR / "main.pdf", out_pdf)
    print("  [NOTE] Original PDF open in viewer; wrote to PLSQL-FINOPS-V2-IEEE-TCC-Manuscript-Full.pdf")

# 4. Audit zero undefined citations/refs and verify float vs. References page order
log_txt = (SUB_DIR / "main.log").read_text(encoding="utf-8", errors="ignore")
undefs  = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "undefined" in ln]
pages_m = re.search(r"Output written on main\.pdf \((\d+) pages", log_txt)
n_pages = int(pages_m.group(1)) if pages_m else -1

aux_txt = (SUB_DIR / "main.aux").read_text(encoding="utf-8", errors="ignore")
print(f"\n=== [3/4] VERIFIED PAGE MAP (Total Pages = {n_pages} | Undefined Warnings = {len(undefs)}) ===")
float_pages = []
ack_page = n_pages
for m in re.finditer(r"\\newlabel\{([^\}]+)\}\{\{[^\}]*\}\{(\d+)\}", aux_txt):
    lbl, pg = m.group(1), int(m.group(2))
    if lbl.startswith(("fig:", "tab:")):
        float_pages.append(pg)
        print(f"  {lbl:<22} -> Page {pg}")
    elif lbl == "marker:ack_refs":
        ack_page = pg

max_f = max(float_pages) if float_pages else 0
print(f"  -------------------------------------------")
print(f"  Highest Figure/Table   -> Page {max_f}")
print(f"  Acknowledgments & Refs -> Starts on Page {ack_page}")

# 5. Repack self-contained Overleaf ZIP
zip_fp = ANA_DIR / "PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip"
with zipfile.ZipFile(zip_fp, "w", zipfile.ZIP_DEFLATED) as zf:
    zf.write(SUB_DIR / "main.tex", arcname="main.tex")
    zf.write(SUB_DIR / "references.bib", arcname="references.bib")
    zf.write(SUB_DIR / "finops_v2_verified_macros.tex", arcname="finops_v2_verified_macros.tex")
    for fpdf in sorted(FIG_DIR.glob("*.pdf")):
        zf.write(fpdf, arcname=f"figures/{fpdf.name}")
    for ttex in sorted(TBL_DIR.glob("*.tex")):
        zf.write(ttex, arcname=f"tables/{ttex.name}")

print(f"\n=== [4/4] DELIVERABLES READY ===")
print(f"  PDF : {out_pdf} ({out_pdf.stat().st_size:,} bytes)")
print(f"  ZIP : {zip_fp} ({zip_fp.stat().st_size:,} bytes)")
import datetime, hashlib, os, re, shutil, subprocess, zipfile
from pathlib import Path

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_V2   = V2 / "07_experiments_v2/raw_logs"
PROC_V2  = V2 / "07_experiments_v2/processed_csv"
MS_V2    = V2 / "08_manuscript_ieee_tcc"
FIG_DIR  = MS_V2 / "figures"
TBL_DIR  = MS_V2 / "tables"
OUT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
OUT_ZIP  = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
MAN_TXT  = V2 / "SHA256-Manifest.txt"

PDFLATEX = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe"
BIBTEX   = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\bibtex.exe"

tex_p = MS_V2 / "main.tex"
txt = tex_p.read_text(encoding="utf-8")
txt = txt.replace(
    r"\thanks{Reproducible SQL/PLSQL workloads, telemetry logs, and SHA-256 manifests are available at \url{https://github.com/preecha-msu/PLSQL-FINOPS}.}",
    r"\thanks{Reproducible SQL/PLSQL workloads, telemetry logs, and SHA-256 manifests are available at \texttt{https://github.com/preecha-msu/PLSQL-FINOPS}.}"
)
tex_p.write_text(txt, encoding="utf-8", newline="\n")

env_tex = os.environ.copy()
for p_i in range(1, 4):
    subprocess.run([PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"], cwd=str(MS_V2), env=env_tex, check=True)
    if p_i == 1:
        subprocess.run([BIBTEX, "main"], cwd=str(MS_V2), env=env_tex, check=False)

shutil.copy2(MS_V2 / "main.pdf", OUT_PDF)

aux_txt = (MS_V2 / "main.aux").read_text(encoding="utf-8", errors="ignore")
floats = {m.group(1): int(m.group(2)) for m in re.finditer(r"\\newlabel\{((?:fig|tab):[^}]+)\}\{\{\{[^}]*\}\{(\d+)\}\}", aux_txt)}
cnts = re.findall(rb"/Count\s+(\d+)", OUT_PDF.read_bytes())
tot_pgs = int(cnts[-1]) if cnts else max(floats.values(), default=1)

print("=== VERIFIED FLOAT & REFERENCES PAGE ORDER ===")
for k, pg in sorted(floats.items(), key=lambda x: x[1]):
    print(f"  {k:<24} -> Page {pg}")
print(f"  Highest Float Page = {max(floats.values(), default=0)} | References Page = {tot_pgs}")

if OUT_ZIP.exists():
    OUT_ZIP.unlink()
with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for item in ["main.tex", "references.bib", "figures", "tables"]:
        p = MS_V2 / item
        if p.is_file():
            zf.write(p, arcname=item)
        elif p.is_dir():
            for sub in sorted(p.rglob("*")):
                if sub.is_file():
                    zf.write(sub, arcname=sub.relative_to(MS_V2).as_posix())

manifest_lines = [
    "# PLSQL-FINOPS-V2 Cryptographic Audit Manifest (IEEE Transactions on Cloud Computing)",
    f"# Updated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
    "# Repository: https://github.com/preecha-msu/PLSQL-FINOPS",
]
targets = (
    sorted(RAW_V2.glob("*.csv")) + sorted(RAW_V2.glob("*.log")) + sorted(PROC_V2.glob("*.csv")) +
    sorted(FIG_DIR.glob("*.pdf")) + sorted(TBL_DIR.glob("*.tex")) +
    [MS_V2 / "main.tex", MS_V2 / "references.bib", OUT_PDF, OUT_ZIP]
)
for ap in targets:
    if ap.exists() and ap.is_file():
        manifest_lines.append(f"{hashlib.sha256(ap.read_bytes()).hexdigest()}  {ap.relative_to(V2).as_posix()}")
MAN_TXT.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")

subprocess.run(["git", "add", "08_manuscript_ieee_tcc/main.tex", "08_manuscript_ieee_tcc/figures/", "08_manuscript_ieee_tcc/tables/", "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf", "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip", "SHA256-Manifest.txt"], cwd=str(V2), check=True)
subprocess.run(["git", "commit", "-m", "fix(manuscript): resolve moving-argument url in thanks, compile PDF, repack ZIP & push"], cwd=str(V2), check=True)
subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), check=True)
print("=== [ALL DONE: PDF COMPILED, OVERLEAF ZIP UPDATED & PUSHED TO GITHUB!] ===")
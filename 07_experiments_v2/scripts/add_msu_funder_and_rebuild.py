import datetime, hashlib, os, shutil, subprocess, zipfile
from pathlib import Path

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_V2   = V2 / "07_experiments_v2/raw_logs"
PROC_V2  = V2 / "07_experiments_v2/processed_csv"
MS_V2    = V2 / "08_manuscript_ieee_tcc"
FIG_DIR  = MS_V2 / "figures"
TBL_DIR  = MS_V2 / "tables"

OUT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
ALT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript_updated.pdf"
OUT_ZIP  = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
MAN_TXT  = V2 / "SHA256-Manifest.txt"

PDFLATEX = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe"
BIBTEX   = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\bibtex.exe"

tex_path = MS_V2 / "main.tex"
txt = tex_path.read_text(encoding="utf-8")

# 1. Update \thanks block on Page 1 (keep safe \texttt URL for IEEEtran moving argument)
old_thanks = r"\thanks{Reproducible SQL/PLSQL workloads, telemetry logs, and SHA-256 manifests are available at \texttt{https://github.com/preecha-msu/PLSQL-FINOPS}.}"
new_thanks = r"\thanks{This research project was financially supported by Mahasarakham University. Reproducible SQL/PLSQL workloads, telemetry logs, and SHA-256 manifests are available at \texttt{https://github.com/preecha-msu/PLSQL-FINOPS}.}"
if old_thanks in txt:
    txt = txt.replace(old_thanks, new_thanks)
elif "This research project was financially supported by Mahasarakham University." not in txt:
    txt = txt.replace(r"\IEEEtitleabstractindextext{%", new_thanks + "}\n\n" + r"\IEEEtitleabstractindextext{%", 1)

# 2. Update Acknowledgments section before References
old_ack = r"""\section*{Acknowledgments}
The authors thank colleagues and technical staff who assisted with experimental environment setup and verification."""
new_ack = r"""\section*{Acknowledgments}
This research project was financially supported by Mahasarakham University. The authors also thank technical staff who assisted with experimental environment verification."""
if old_ack in txt:
    txt = txt.replace(old_ack, new_ack)

tex_path.write_text(txt, encoding="utf-8", newline="\n")
print("[OK] Added Mahasarakham University funding statement to \\thanks and Acknowledgments.", flush=True)

# 3. Compile PDF (3-pass pdflatex + bibtex)
env_tex = os.environ.copy()
for idx in range(1, 4):
    subprocess.run([PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"], cwd=str(MS_V2), env=env_tex, check=True)
    if idx == 1:
        subprocess.run([BIBTEX, "main"], cwd=str(MS_V2), env=env_tex, check=False)

compiled_pdf = MS_V2 / "main.pdf"
final_pdf = OUT_PDF
try:
    shutil.copyfile(str(compiled_pdf), str(OUT_PDF))
    print(f"[OK] Updated {OUT_PDF.name} ({OUT_PDF.stat().st_size:,} bytes)", flush=True)
except PermissionError:
    shutil.copyfile(str(compiled_pdf), str(ALT_PDF))
    final_pdf = ALT_PDF
    print(f"[WARN] {OUT_PDF.name} locked; saved fresh PDF as {ALT_PDF.name} ({ALT_PDF.stat().st_size:,} bytes)", flush=True)

# 4. Repack Overleaf ZIP & update SHA256-Manifest.txt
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
print(f"[OK] Repacked {OUT_ZIP.name} ({OUT_ZIP.stat().st_size:,} bytes)", flush=True)

manifest_lines = [
    "# PLSQL-FINOPS-V2 Cryptographic Audit Manifest (IEEE Transactions on Cloud Computing)",
    f"# Updated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
    "# Repository: https://github.com/preecha-msu/PLSQL-FINOPS",
]
targets = (
    sorted(RAW_V2.glob("*.csv")) + sorted(RAW_V2.glob("*.log")) + sorted(PROC_V2.glob("*.csv")) +
    sorted(FIG_DIR.glob("*.pdf")) + sorted(TBL_DIR.glob("*.tex")) +
    [MS_V2 / "main.tex", MS_V2 / "references.bib", final_pdf, OUT_ZIP]
)
for ap in targets:
    if ap.exists() and ap.is_file():
        manifest_lines.append(f"{hashlib.sha256(ap.read_bytes()).hexdigest()}  {ap.relative_to(V2).as_posix()}")
MAN_TXT.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")

# 5. Commit & Push to GitHub
subprocess.run([
    "git", "add",
    "08_manuscript_ieee_tcc/main.tex",
    final_pdf.name,
    OUT_ZIP.name,
    "SHA256-Manifest.txt",
], cwd=str(V2), check=True)
c_res = subprocess.run([
    "git", "commit", "-m",
    "docs(acknowledgments): add Mahasarakham University funding statement and rebuild PDF/ZIP"
], cwd=str(V2), capture_output=True, text=True)
print(" ", (c_res.stdout.strip() or c_res.stderr.strip()), flush=True)
p_res = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print(" ", (p_res.stdout.strip() or p_res.stderr.strip()), flush=True)
print("=== [ALL DONE!] ===", flush=True)
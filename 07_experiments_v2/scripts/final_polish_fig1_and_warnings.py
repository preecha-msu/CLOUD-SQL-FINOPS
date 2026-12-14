import datetime, hashlib, os, re, shutil, subprocess, time, zipfile
from pathlib import Path
from PIL import Image

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_V2   = V2 / "07_experiments_v2/raw_logs"
PROC_V2  = V2 / "07_experiments_v2/processed_csv"
MS_V2    = V2 / "08_manuscript_ieee_tcc"
FIG_DIR  = MS_V2 / "figures"
TBL_DIR  = MS_V2 / "tables"

OUT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
ALT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript_final.pdf"
OUT_ZIP  = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
MAN_TXT  = V2 / "SHA256-Manifest.txt"
CHK_MD   = V2 / "MASTER_MANUSCRIPT_CHECKLIST.md"

PDFLATEX = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe"
BIBTEX   = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\bibtex.exe"

print("=== [1/4] Selecting Newly Saved Fig 1 Image From Downloads (After 2026-12-11 16:08) ===", flush=True)
dl_dir = Path(os.environ.get("USERPROFILE", "")) / "Downloads"
cutoff_ts = datetime.datetime(2026, 12, 11, 16, 8, 0).timestamp()

fresh_imgs = sorted(
    [
        p for p in dl_dir.iterdir()
        if p.is_file()
        and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
        and p.stat().st_mtime >= cutoff_ts
    ],
    key=lambda x: x.stat().st_mtime,
    reverse=True,
)
assert fresh_imgs, (
    "No newly saved image found in Downloads after 2026-12-11 16:08! "
    "Please save the latest Figure 1 image from the chat into Downloads first, then run again."
)
src_img = fresh_imgs[0]
print(f"  [VERIFIED FRESH IMAGE] {src_img} (mtime={datetime.datetime.fromtimestamp(src_img.stat().st_mtime)}, size={src_img.stat().st_size:,} B)", flush=True)

im = Image.open(src_img).convert("RGB")
fig1_png = FIG_DIR / "fig1_workflow_latest.png"
fig1_pdf = FIG_DIR / "fig1_arch_4engine_finops_framework.pdf"
im.save(fig1_png, "PNG", optimize=True)
im.save(fig1_pdf, "PDF", resolution=300.0)
print(f"  [SAVED] {fig1_png.name} & {fig1_pdf.name}", flush=True)

print("\n=== [2/4] Cleaning LaTeX Macro Warning & Tightening Layout ===", flush=True)
tex_p = MS_V2 / "main.tex"
txt = tex_p.read_text(encoding="utf-8")
txt = txt.replace(r"\IEEEdisplaynotcompsoctitleabstractindextext", r"\IEEEdisplaynontitleabstractindextext")
# Slightly scale Fig 1 width to 0.94\textwidth to prevent Overfull \vbox on float page
txt = txt.replace(
    r"\includegraphics[width=\textwidth]{figures/fig1_workflow_latest.png}",
    r"\includegraphics[width=0.94\textwidth]{figures/fig1_workflow_latest.png}",
)
tex_p.write_text(txt, encoding="utf-8", newline="\n")
print("  [OK] Updated main.tex (IEEEdisplaynontitleabstractindextext + 0.94\\textwidth Fig 1).", flush=True)

print("\n=== [3/4] Compiling PDF (3-Pass pdflatex + bibtex), Repacking ZIP & Refreshing Manifest ===", flush=True)
env_tex = os.environ.copy()
for p_i in range(1, 4):
    subprocess.run([PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"], cwd=str(MS_V2), env=env_tex, check=True)
    if p_i == 1:
        subprocess.run([BIBTEX, "main"], cwd=str(MS_V2), env=env_tex, check=False)

compiled_pdf = MS_V2 / "main.pdf"
final_pdf = OUT_PDF
try:
    shutil.copyfile(str(compiled_pdf), str(OUT_PDF))
    print(f"  [OK] Updated {OUT_PDF.name} ({OUT_PDF.stat().st_size:,} bytes)", flush=True)
except PermissionError:
    shutil.copyfile(str(compiled_pdf), str(ALT_PDF))
    final_pdf = ALT_PDF
    print(f"  [WARN] {OUT_PDF.name} locked; wrote fresh PDF as {ALT_PDF.name} ({ALT_PDF.stat().st_size:,} bytes)", flush=True)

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
print(f"  [OK] Repacked {OUT_ZIP.name} ({OUT_ZIP.stat().st_size:,} bytes)", flush=True)

manifest_lines = [
    "# PLSQL-FINOPS-V2 Cryptographic Audit Manifest (IEEE Transactions on Cloud Computing)",
    f"# Updated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
    f"# Fresh Fig 1 Source: {src_img.name}",
    "# Repository: https://github.com/preecha-msu/PLSQL-FINOPS",
]
targets = (
    sorted(RAW_V2.glob("*.csv")) + sorted(RAW_V2.glob("*.log")) + sorted(PROC_V2.glob("*.csv")) +
    sorted(FIG_DIR.glob("*.*")) + sorted(TBL_DIR.glob("*.tex")) +
    [MS_V2 / "main.tex", MS_V2 / "references.bib", final_pdf, OUT_ZIP]
)
for ap in targets:
    if ap.exists() and ap.is_file():
        manifest_lines.append(f"{hashlib.sha256(ap.read_bytes()).hexdigest()}  {ap.relative_to(V2).as_posix()}")
MAN_TXT.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")

chk_txt = CHK_MD.read_text(encoding="utf-8") if CHK_MD.exists() else ""
chk_txt = re.sub(r"- \*\*Latest Source Image Used for Fig 1:\*\*.*", f"- **Latest Source Image Used for Fig 1:** `{src_img}`", chk_txt)
chk_txt = re.sub(r"- \*\*Last Audited & Updated:\*\*.*", f"- **Last Audited & Updated:** {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", chk_txt)
CHK_MD.write_text(chk_txt, encoding="utf-8", newline="\n")

print("\n=== [4/4] Committing & Pushing Final Polish to GitHub ===", flush=True)
subprocess.run([
    "git", "add",
    "08_manuscript_ieee_tcc/main.tex",
    "08_manuscript_ieee_tcc/figures/",
    final_pdf.name,
    OUT_ZIP.name,
    "SHA256-Manifest.txt",
    "MASTER_MANUSCRIPT_CHECKLIST.md",
], cwd=str(V2), check=True)
c_res = subprocess.run([
    "git", "commit", "-m",
    "fix(fig1-layout): embed fresh downloaded Figure 1 and update IEEEtran abstract/float spacing"
], cwd=str(V2), capture_output=True, text=True)
print(" ", (c_res.stdout.strip() or c_res.stderr.strip()), flush=True)
p_res = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print(" ", (p_res.stdout.strip() or p_res.stderr.strip()), flush=True)
print("=== [FINAL POLISH COMPLETE!] ===", flush=True)
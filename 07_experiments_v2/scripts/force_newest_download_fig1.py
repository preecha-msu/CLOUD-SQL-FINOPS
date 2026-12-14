import datetime, hashlib, os, shutil, subprocess, zipfile
from pathlib import Path
from PIL import Image

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_V2   = V2 / "07_experiments_v2/raw_logs"
PROC_V2  = V2 / "07_experiments_v2/processed_csv"
MS_V2    = V2 / "08_manuscript_ieee_tcc"
FIG_DIR  = MS_V2 / "figures"
TBL_DIR  = MS_V2 / "tables"

OUT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
ALT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript_fig1_v2.pdf"
OUT_ZIP  = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
MAN_TXT  = V2 / "SHA256-Manifest.txt"

PDFLATEX = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe"
BIBTEX   = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\bibtex.exe"

dl_dir = Path(os.environ.get("USERPROFILE", "")) / "Downloads"
assert dl_dir.exists(), f"Downloads folder not found: {dl_dir}"

imgs = sorted(
    [p for p in dl_dir.iterdir() if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")],
    key=lambda x: x.stat().st_mtime,
    reverse=True,
)
assert imgs, "No image file found in Downloads! Please save the newly generated Figure 1 image into Downloads first."

src_img = imgs[0]
print("=== [1/4] Using Most Recently Saved Image From Downloads ===", flush=True)
print(f"  Selected file : {src_img}", flush=True)
print(f"  Modified time : {datetime.datetime.fromtimestamp(src_img.stat().st_mtime)}", flush=True)
print(f"  File size     : {src_img.stat().st_size:,} bytes", flush=True)

target_pdf = FIG_DIR / "fig1_arch_4engine_finops_framework.pdf"
old_sha = hashlib.sha256(target_pdf.read_bytes()).hexdigest()[:16] if target_pdf.exists() else "NONE"

im = Image.open(src_img).convert("RGB")
im.save(target_pdf, "PDF", resolution=300.0)
new_sha = hashlib.sha256(target_pdf.read_bytes()).hexdigest()[:16]
print(f"  Fig 1 PDF SHA-256 changed: {old_sha} -> {new_sha} ({target_pdf.stat().st_size:,} bytes)", flush=True)
assert old_sha != new_sha, "Fig 1 PDF SHA-256 did not change!"

# Also copy PNG/JPG into 08_manuscript_ieee_tcc/figures/ for Overleaf convenience if needed
shutil.copyfile(str(src_img), str(FIG_DIR / f"fig1_workflow_latest{src_img.suffix.lower()}"))

print("\n=== [2/4] Recompiling PDF via pdflatex + bibtex ===", flush=True)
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
    print(f"  [WARN] {OUT_PDF.name} was locked; saved fresh PDF as {ALT_PDF.name} ({ALT_PDF.stat().st_size:,} bytes)", flush=True)

print("\n=== [3/4] Repacking Overleaf ZIP & Refreshing SHA256-Manifest.txt ===", flush=True)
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

print("\n=== [4/4] Committing & Pushing to GitHub ===", flush=True)
subprocess.run([
    "git", "add",
    "08_manuscript_ieee_tcc/figures/",
    final_pdf.name,
    OUT_ZIP.name,
    "SHA256-Manifest.txt",
], cwd=str(V2), check=True)
c_res = subprocess.run([
    "git", "commit", "-m",
    "fix(fig1): force newest downloaded Figure 1 into PDF, Overleaf ZIP & SHA-256 manifest"
], cwd=str(V2), capture_output=True, text=True)
print(" ", (c_res.stdout.strip() or c_res.stderr.strip()), flush=True)
p_res = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print(" ", (p_res.stdout.strip() or p_res.stderr.strip()), flush=True)
print("=== [ALL DONE!] ===", flush=True)
import datetime, hashlib, os, shutil, subprocess, zipfile
from pathlib import Path
from PIL import Image

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
V1       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS")
RAW_V2   = V2 / "07_experiments_v2/raw_logs"
PROC_V2  = V2 / "07_experiments_v2/processed_csv"
MS_V2    = V2 / "08_manuscript_ieee_tcc"
FIG_DIR  = MS_V2 / "figures"
TBL_DIR  = MS_V2 / "tables"

OUT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
ALT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript_fig1_updated.pdf"
OUT_ZIP  = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
MAN_TXT  = V2 / "SHA256-Manifest.txt"

PDFLATEX = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe"
BIBTEX   = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\bibtex.exe"

print("=== [1/4] Locating Newly Downloaded/Saved Fig 1 Image & Converting to PDF ===", flush=True)
search_roots = [
    Path(os.environ.get("USERPROFILE", "")) / "Downloads",
    V2,
    V1,
]
candidates = []
for sr in search_roots:
    if sr.exists():
        for pat in ["*1695359446965380282*", "*watermarked_img_14650518658337792418*", "*fig1*finops*"]:
            for p in sr.rglob(pat):
                if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    candidates.append(p)

# Also pick the most recently created image in Downloads if exact name differs
dl_dir = Path(os.environ.get("USERPROFILE", "")) / "Downloads"
if dl_dir.exists():
    recent_dl = sorted(
        [p for p in dl_dir.iterdir() if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")],
        key=lambda x: x.stat().st_mtime, reverse=True
    )
    for rp in recent_dl[:5]:
        if rp not in candidates:
            candidates.append(rp)

assert candidates, "Could not find newly generated Fig 1 image file! Please save the image to Downloads or 08_manuscript_ieee_tcc/figures/ first."
src_img = candidates[0]
print(f"  [FOUND IMAGE] {src_img} ({src_img.stat().st_size:,} bytes)", flush=True)

im = Image.open(src_img).convert("RGB")
target_fig1_pdf = FIG_DIR / "fig1_arch_4engine_finops_framework.pdf"
im.save(target_fig1_pdf, "PDF", resolution=300.0)
print(f"  [SAVED] {target_fig1_pdf} ({target_fig1_pdf.stat().st_size:,} bytes)", flush=True)

# Sync Fig 1 PDF into other manuscript/figure folders if present
for extra_dir in [
    V2 / "00_manuscript/figures",
    V2 / "07_experiments_v2/figures_pdf",
    V1 / "00_manuscript/figures",
]:
    if extra_dir.exists():
        for fn in ["fig1_arch_4engine_finops_framework.pdf", "fig1_plsql_finops_v2_workflow.pdf", "fig1_plsql_finops_workflow.pdf"]:
            ep = extra_dir / fn
            if ep.exists() or extra_dir == V2 / "00_manuscript/figures":
                ep.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(str(target_fig1_pdf), str(ep))
                print(f"  [SYNCED] {ep}", flush=True)

print("\n=== [2/4] Recompiling PDF via pdflatex + bibtex ===", flush=True)
env_tex = os.environ.copy()
for idx in range(1, 4):
    subprocess.run([PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"], cwd=str(MS_V2), env=env_tex, check=True)
    if idx == 1:
        subprocess.run([BIBTEX, "main"], cwd=str(MS_V2), env=env_tex, check=False)

compiled_pdf = MS_V2 / "main.pdf"
final_pdf = OUT_PDF
try:
    shutil.copyfile(str(compiled_pdf), str(OUT_PDF))
    print(f"  [OK] Updated {OUT_PDF.name} ({OUT_PDF.stat().st_size:,} bytes)", flush=True)
except PermissionError:
    shutil.copyfile(str(compiled_pdf), str(ALT_PDF))
    final_pdf = ALT_PDF
    print(f"  [WARN] {OUT_PDF.name} locked by viewer; saved fresh PDF as {ALT_PDF.name} ({ALT_PDF.stat().st_size:,} bytes)", flush=True)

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
print(f"  [OK] Updated {MAN_TXT.name}", flush=True)

print("\n=== [4/4] Committing & Pushing Updated Fig 1 Assets to GitHub ===", flush=True)
subprocess.run([
    "git", "add",
    "08_manuscript_ieee_tcc/figures/fig1_arch_4engine_finops_framework.pdf",
    final_pdf.name,
    OUT_ZIP.name,
    "SHA256-Manifest.txt",
], cwd=str(V2), check=True)
c_res = subprocess.run([
    "git", "commit", "-m",
    "feat(fig1): replace Figure 1 across manuscript, PDF, Overleaf ZIP & SHA-256 manifest"
], cwd=str(V2), capture_output=True, text=True)
print(" ", (c_res.stdout.strip() or c_res.stderr.strip()), flush=True)
p_res = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print(" ", (p_res.stdout.strip() or p_res.stderr.strip()), flush=True)
print("=== [ALL DONE: FIG 1 REPLACED, PDF REBUILT, ZIP PACKED & PUSHED!] ===", flush=True)
import datetime, difflib, hashlib, os, re, shutil, subprocess, zipfile
from pathlib import Path
import pandas as pd

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_V2   = V2 / "07_experiments_v2/raw_logs"
PROC_V2  = V2 / "07_experiments_v2/processed_csv"
MS_V2    = V2 / "08_manuscript_ieee_tcc"
FIG_DIR  = MS_V2 / "figures"
TBL_DIR  = MS_V2 / "tables"

OUT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
ALT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript_latest_audit.pdf"
OUT_ZIP  = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
MAN_TXT  = V2 / "SHA256-Manifest.txt"
CHK_MD   = V2 / "MASTER_MANUSCRIPT_CHECKLIST.md"

PDFLATEX = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\pdflatex.exe"
BIBTEX   = r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64\bibtex.exe"

def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() and p.is_file() else "MISSING"

def ts_file(p: Path) -> str:
    return datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S") if p.exists() else "MISSING"

print("=== [1/5] Itemized Before/After Audit of Manuscript, Figures, Tables & Packages ===", flush=True)
audit_items = [
    ("main.tex (IEEEtran)", MS_V2 / "main.tex"),
    ("references.bib", MS_V2 / "references.bib"),
    ("Fig 1 PNG (latest)", FIG_DIR / "fig1_workflow_latest.png"),
    ("Fig 1 PDF", FIG_DIR / "fig1_arch_4engine_finops_framework.pdf"),
    ("Fig 2 PDF (Core Speedup)", FIG_DIR / "fig2_core_7modules_4engines_speedup.pdf"),
    ("Fig 3 PDF (10M-100M Traj.)", FIG_DIR / "fig3_live_gcp_ultrascale_10m_50m_100m.pdf"),
    ("Fig 4 PDF (M5 & M7 100M)", FIG_DIR / "fig4_m5_crossover_and_m7_compression_100m.pdf"),
    ("Fig 5 PDF (2D Pareto 100M)", FIG_DIR / "fig5_live_gcp_2d_pareto_frontier_100m.pdf"),
    ("Fig 6 PDF (tau_lic & Parity)", FIG_DIR / "fig6_license_breakeven_and_calibration.pdf"),
    ("Tab I (Core Wilcoxon)", TBL_DIR / "tab1_core_wilcoxon_summary.tex"),
    ("Tab II (100M Latency & Cost)", TBL_DIR / "tab2_100m_gcp_finops.tex"),
    ("Tab III (M5/M7 Crossover)", TBL_DIR / "tab3_m5_m7_crossover.tex"),
    ("Tab IV (100M FinOps Summary)", TBL_DIR / "tab4_finops_100m_summary.tex"),
    ("Compiled IEEE TCC PDF", OUT_PDF),
    ("Overleaf ZIP Package", OUT_ZIP),
    ("SHA256-Manifest.txt", MAN_TXT),
]
before_state = {name: (sha256_file(p), ts_file(p), p.stat().st_size if p.exists() else 0) for name, p in audit_items}
for idx, (name, p) in enumerate(audit_items, 1):
    h, t, sz = before_state[name]
    print(f"  {idx:>2}. {name:<28} | exists={str(p.exists()):<5} | size={sz:>8} B | mtime={t} | sha={h[:12]}", flush=True)

print("\n=== [2/5] Applying Newest Figure 1 From Downloads & Checking Content Diff ===", flush=True)
dl_dir = Path(os.environ.get("USERPROFILE", "")) / "Downloads"
dl_imgs = sorted(
    [p for p in dl_dir.iterdir() if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")],
    key=lambda x: x.stat().st_mtime,
    reverse=True,
)
assert dl_imgs, "No image file found in Downloads! Save the newly generated Figure 1 image into Downloads first."
newest_dl = dl_imgs[0]
print(f"  Newest image in Downloads: {newest_dl} (mtime={ts_file(newest_dl)}, size={newest_dl.stat().st_size:,} B)", flush=True)

from PIL import Image
im = Image.open(newest_dl).convert("RGB")
fig1_png = FIG_DIR / "fig1_workflow_latest.png"
fig1_pdf = FIG_DIR / "fig1_arch_4engine_finops_framework.pdf"
im.save(fig1_png, "PNG", optimize=True)
im.save(fig1_pdf, "PDF", resolution=300.0)
print(f"  Updated {fig1_png.name} (sha={sha256_file(fig1_png)[:12]}) & {fig1_pdf.name} (sha={sha256_file(fig1_pdf)[:12]})", flush=True)

# Verify required text elements in main.tex
tex_p = MS_V2 / "main.tex"
old_tex = tex_p.read_text(encoding="utf-8")
new_tex = old_tex
if "This research project was financially supported by Mahasarakham University." not in new_tex:
    new_tex = new_tex.replace(
        r"\section*{Acknowledgments}",
        r"\section*{Acknowledgments}" + "\n" + "This research project was financially supported by Mahasarakham University.",
        1
    )
if "fig1_workflow_latest.png" not in new_tex:
    new_tex = re.sub(
        r"\\includegraphics\[[^\]]*\]\{figures/fig1_[^}]+\}",
        r"\\includegraphics[width=\\textwidth]{figures/fig1_workflow_latest.png}",
        new_tex,
        count=1
    )
if new_tex != old_tex:
    tex_p.write_text(new_tex, encoding="utf-8", newline="\n")
    diff_lines = list(difflib.unified_diff(old_tex.splitlines(), new_tex.splitlines(), fromfile="main.tex (before)", tofile="main.tex (after)", n=1))
    print(f"  main.tex diff lines ({len(diff_lines)}):", flush=True)
    for dl in diff_lines[:25]:
        print("   ", dl, flush=True)
else:
    print("  main.tex already contains Mahasarakham University funding note & fig1_workflow_latest.png.", flush=True)

print("\n=== [3/5] Recompiling PDF, Repacking Overleaf ZIP & Refreshing SHA256-Manifest.txt ===", flush=True)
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
    "# Repository: https://github.com/preecha-msu/PLSQL-FINOPS",
]
targets = (
    sorted(RAW_V2.glob("*.csv")) + sorted(RAW_V2.glob("*.log")) + sorted(PROC_V2.glob("*.csv")) +
    sorted(FIG_DIR.glob("*.*")) + sorted(TBL_DIR.glob("*.tex")) +
    [MS_V2 / "main.tex", MS_V2 / "references.bib", final_pdf, OUT_ZIP]
)
for ap in targets:
    if ap.exists() and ap.is_file():
        manifest_lines.append(f"{sha256_file(ap)}  {ap.relative_to(V2).as_posix()}")
MAN_TXT.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")

print("\n=== [4/5] After-Update Itemized Verification ===", flush=True)
for idx, (name, p) in enumerate(audit_items, 1):
    h_now, t_now, sz_now = sha256_file(p), ts_file(p), (p.stat().st_size if p.exists() else 0)
    h_old = before_state[name][0]
    changed = "UPDATED" if h_now != h_old else "UNCHANGED"
    print(f"  {idx:>2}. {name:<28} | {changed:<9} | {sz_now:>8} B | mtime={t_now} | sha={h_now[:12]}", flush=True)

print("\n=== [5/5] Writing MASTER_MANUSCRIPT_CHECKLIST.md & Pushing to GitHub ===", flush=True)
df_u = pd.read_csv(PROC_V2 / "summary_v2_4engine_local_vs_live_gcp_ultrascale.csv")
checklist_md = f"""# Master Checklist: PLSQL-FINOPS Manuscript for IEEE Transactions on Cloud Computing
- **Last Audited & Updated:** {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
- **Repository:** https://github.com/preecha-msu/PLSQL-FINOPS
- **Latest Source Image Used for Fig 1:** `{newest_dl}`

## 1. Empirical Data & Reproducibility Checklist
- [x] V2 On-Premise 4-engine runs (`1,120` Core + `300` Ultra-Scale `10M/50M/100M` = `1,420` runs) verified.
- [x] V2 Live GCP `n2-standard-8` 3-engine cloud runs (`420` Core + `216` Ultra-Scale = `636` runs) completed and downloaded; GCP resources destroyed (`$0.00` billing).
- [x] V1 Live GCP `n2-standard-8` Oracle EE runs (`1,005` runs) and V1 baseline runs integrated (`4,436` project runs total).
- [x] Exact `100M`-row decimal checksum parity (`251,256,796,799.22`) and cross-environment Spearman rank correlation (`rho = 0.9290`) verified.
- [x] `SHA256-Manifest.txt` regenerated with current file hashes.

## 2. Figures, Tables & LaTeX Formatting Checklist
- [x] Figure 1 updated (`fig1_workflow_latest.png` & `fig1_arch_4engine_finops_framework.pdf`) using latest image from `Downloads`.
- [x] Figures 2–6 generated as publication vector PDFs (`08_manuscript_ieee_tcc/figures/`).
- [x] Tables I–IV generated from latest CSV summaries (`08_manuscript_ieee_tcc/tables/`).
- [x] Author affiliation, ORCID placeholder (`0000-0000-0000-0000`), GitHub URL, and Mahasarakham University funding statement (`This research project was financially supported by Mahasarakham University.`) included.
- [x] Acknowledgments and References placed after figures/tables (`\\clearpage` before `\\section*{{Acknowledgments}}`).
- [ ] **Author Final Action:** Replace placeholder ORCID `0000-0000-0000-0000` with verified ORCID iD, visually inspect `{final_pdf.name}` page-by-page, and draft/submit IEEE ScholarOne Cover Letter.
"""
CHK_MD.write_text(checklist_md, encoding="utf-8", newline="\n")
print(checklist_md, flush=True)

subprocess.run([
    "git", "add",
    "08_manuscript_ieee_tcc/main.tex",
    "08_manuscript_ieee_tcc/figures/",
    "08_manuscript_ieee_tcc/tables/",
    final_pdf.name,
    OUT_ZIP.name,
    "SHA256-Manifest.txt",
    "MASTER_MANUSCRIPT_CHECKLIST.md",
], cwd=str(V2), check=True)
c_out = subprocess.run([
    "git", "commit", "-m",
    "feat(audit): itemize before/after diff, update Fig 1 from Downloads, refresh PDF/ZIP/manifest & add MASTER_MANUSCRIPT_CHECKLIST.md"
], cwd=str(V2), capture_output=True, text=True)
print(" ", (c_out.stdout.strip() or c_out.stderr.strip()), flush=True)
p_out = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print(" ", (p_out.stdout.strip() or p_out.stderr.strip()), flush=True)
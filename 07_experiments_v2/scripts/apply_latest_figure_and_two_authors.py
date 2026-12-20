#!/usr/bin/env python3
"""
1. Locks authorship strictly to Siriporn Noiumkar (1st author) and Preecha Noiumkar (2nd / corresponding author).
2. Embeds the latest user-supplied workflow image into fig1_unified_5engine_dualcloud_workflow.pdf
   without overwriting it with legacy procedural box drawings.
3. Recompiles main.pdf via reproduce_all.py --verify-only and syncs IEEE_TCC_JOURNAL_SUBMISSION/.
"""
import ast
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from PIL import Image

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SYNTH_P  = V2 / "07_experiments_v2/scripts/phaseE_master_synthesis_and_verifier.py"
SUB_SRC  = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
FIG_DIR  = SUB_SRC / "figures"
PKG_DIR  = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
LTX_DIR  = PKG_DIR / "latex_source"

# Find newest image placed in FIG_DIR or SUB_SRC (excluding existing fig*.pdf)
candidates = []
for folder in (FIG_DIR, SUB_SRC, V2):
    for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
        for p in folder.glob(ext):
            if "plsql_finops" not in p.name.lower():
                candidates.append(p)

if not candidates:
    raise FileNotFoundError(
        f"Please save the attached image as {FIG_DIR / 'cloud_sql_finops_workflow_latest.png'} first, then re-run."
    )

latest_img = max(candidates, key=lambda p: p.stat().st_mtime)
target_pdf = FIG_DIR / "fig1_unified_5engine_dualcloud_workflow.pdf"

im = Image.open(latest_img).convert("RGB")
w_px, h_px = im.size
dpi = 300
fig_w_in = 11.4
fig_h_in = fig_w_in * (h_px / max(w_px, 1))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

fig, ax = plt.subplots(figsize=(fig_w_in, fig_h_in))
ax.imshow(im)
ax.axis("off")
fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
fig.savefig(target_pdf, dpi=dpi, bbox_inches="tight", pad_inches=0.01)
plt.close(fig)
print(f"[FIGURE LOCKED] Embedded {latest_img.name} ({w_px}x{h_px}px) -> {target_pdf.name}")

# Update synthesis script so Fig 1 embeds latest_img directly and authorship is strictly Siriporn + Preecha
txt = SYNTH_P.read_text("utf-8")

start_anchor = "# Fig 1: Workflow Architecture"
end_anchor   = "# Fig 2: Core 500K GM Speedup Ratios"
idx_s = txt.find(start_anchor)
idx_e = txt.find(end_anchor)
if idx_s != -1 and idx_e != -1 and idx_e > idx_s:
    fig1_embed_block = f'''# Fig 1: Workflow Architecture (Locked to Latest Supplied Image)
from PIL import Image as _PILImage
_img_p = Path(r"{str(latest_img)}")
_im = _PILImage.open(_img_p).convert("RGB")
_w, _h = _im.size
_fw = 11.4
_fh = _fw * (_h / max(_w, 1))
fig, ax = plt.subplots(figsize=(_fw, _fh))
ax.imshow(_im)
ax.axis("off")
fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
fig.savefig(FIG_DIR / "fig1_unified_5engine_dualcloud_workflow.pdf", dpi=300, bbox_inches="tight", pad_inches=0.01)
plt.close(fig)

'''
    txt = txt[:idx_s] + fig1_embed_block + txt[idx_e:]

# Enforce exact 2 authors
txt = txt.replace(
    "{Noiumkar: CLOUD-SQL-FINOPS Multi-VM Cloud Cost Calibration and Five-Engine Empirical Benchmark}",
    "{Noiumkar and Noiumkar: CLOUD-SQL-FINOPS Multi-VM Cloud Cost Calibration and Five-Engine Empirical Benchmark}"
)

ast.parse(txt, filename=str(SYNTH_P))
SYNTH_P.write_text(txt, encoding="utf-8", newline="\n")

rc = subprocess.run([sys.executable, str(V2 / "reproduce_all.py"), "--verify-only"], cwd=str(V2)).returncode
if rc != 0:
    sys.exit(rc)

# Sync IEEE_TCC_JOURNAL_SUBMISSION
(LTX_DIR / "tables").mkdir(parents=True, exist_ok=True)
(LTX_DIR / "figures").mkdir(parents=True, exist_ok=True)
shutil.copy2(SUB_SRC / "main.pdf", PKG_DIR / "CLOUD-SQL-FINOPS_Manuscript.pdf")
shutil.copy2(SUB_SRC / "artifact_verification_manifest.json", PKG_DIR / "artifact_verification_manifest.json")
for fname in ("main.tex", "finops_v2_verified_macros.tex", "references.bib", "main.bbl"):
    shutil.copy2(SUB_SRC / fname, LTX_DIR / fname)
for tp in sorted((SUB_SRC / "tables").glob("tab*.tex")):
    shutil.copy2(tp, LTX_DIR / "tables" / tp.name)
for fp in sorted((SUB_SRC / "figures").glob("fig*.pdf")):
    shutil.copy2(fp, LTX_DIR / "figures" / fp.name)

zip_ltx = PKG_DIR / "IEEE_TCC_LaTeX_Source_Package.zip"
with zipfile.ZipFile(zip_ltx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for p in sorted(LTX_DIR.rglob("*")):
        if p.is_file():
            zf.write(p, p.relative_to(LTX_DIR))

print("[SYNCED] Updated main.pdf, LaTeX source bundle, and IEEE_TCC_JOURNAL_SUBMISSION/")
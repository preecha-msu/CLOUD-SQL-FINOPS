#!/usr/bin/env python3
"""
Step 12 (Read-Only):
1. Lists all PDF figures included in main.tex and scans extracted text for stale counts or legacy labels.
2. Locates Python figure-generation scripts in 08_analysis_and_manuscript_v2 / 07_experiments_v2.
3. Inventories IEEE_TCC_JOURNAL_SUBMISSION structure for final synchronization and SHA-256 manifest rebuild.
"""
import re, zlib
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SUB_DEV = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PKG_ROOT = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"

def extract_pdf_text(pdf_path: Path) -> str:
    # Try pypdf / PyPDF2 / pdfplumber first, fallback to raw FlateDecode stream inspection
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(pdf_path))
            return "\n".join((pg.extract_text() or "") for pg in reader.pages)
        except Exception:
            pass
    raw = pdf_path.read_bytes()
    chunks = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
        try:
            dec = zlib.decompress(m.group(1)).decode("latin1", errors="ignore")
            chunks.append(dec)
        except Exception:
            pass
    return "\n".join(chunks)

print("=== [1] FIGURES REFERENCED IN main.tex & EMBEDDED TEXT AUDIT ===")
main_txt = (SUB_DEV / "main.tex").read_text("utf-8", errors="replace")
fig_refs = re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^\}]+)\}", main_txt)
CHECK_TERMS = ["5,384", "5384", "36", "180", "On-Prem", "OnP", "Shared-Core", "shared-core", "PLSQL", "24.8.14.14", "2.0.0.0"]

for rel_f in fig_refs:
    fp = SUB_DEV / rel_f
    if not fp.exists():
        print(f"  [MISSING] {rel_f}")
        continue
    txt = extract_pdf_text(fp)
    found = [t for t in CHECK_TERMS if t.lower() in txt.lower()]
    print(f"  {rel_f:<55} | {fp.stat().st_size:>9,} B | stale_or_legacy_hits={found}")

print("\n=== [2] FIGURE GENERATION & VERIFIER SCRIPTS ===")
for py_p in sorted(V2.rglob("*.py")):
    nm = py_p.name.lower()
    if any(k in nm for k in ("fig", "plot", "synth", "verif", "package", "reproduce")):
        print(f"  {str(py_p.relative_to(V2)):<76} | {py_p.stat().st_size:>8,} B")

print("\n=== [3] IEEE_TCC_JOURNAL_SUBMISSION TOP-LEVEL INVENTORY ===")
for p in sorted(PKG_ROOT.rglob("*")):
    if p.is_file() and "latex_source\\tables" not in str(p) and "latex_source\\figures" not in str(p):
        print(f"  {str(p.relative_to(PKG_ROOT)):<66} | {p.stat().st_size:>10,} B")
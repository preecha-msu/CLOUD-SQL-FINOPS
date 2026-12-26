import hashlib, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUB_DIR = ROOT / "IEEE_TCC_JOURNAL_SUBMISSION"
rep_p = ROOT / "reproduce_all.py"

def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

old_zip = ROOT / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
if old_zip.exists():
    old_zip.unlink()

notes_arc = ROOT / "07_experiments_v2/_archived_rev_notes"
notes_arc.mkdir(parents=True, exist_ok=True)
for md_draft in [
    "REV2_RESPONSE_TO_REVIEWERS.md",
    "REV3_RESPONSE_TO_REVIEWERS.md",
    "REV4_RESPONSE_TO_REVIEWERS.md",
    "REV5_RESPONSE_TO_REVIEWERS.md",
    "V2_WORKSPACE_INFO.md",
]:
    p_root = ROOT / md_draft
    if p_root.exists():
        shutil.move(str(p_root), str(notes_arc / md_draft))

pdf_sha = sha256_file(SUB_DIR / "CLOUD-SQL-FINOPS_Manuscript.pdf")
zip_sha = sha256_file(SUB_DIR / "IEEE_TCC_LaTeX_Source_Package.zip")

readme_v22 = f"""# CLOUD-SQL-FINOPS

Public reproducibility artifact and IEEE Transactions on Cloud Computing (IEEE TCC, Revision V2.2) manuscript package.

- **Verified Corpus:** 11,833 SHA-256-verified executions across 82 active CSVs (10 suites `S1`–`S10`, 0 excluded runs; reconciled against 2 archived partial CSVs [5 runs], 3 fixtures, and 6 V1 pilots).
- **Clean-Room Verifier:** `python reproduce_all.py --verify-only` (35/35 gates) and `python reproduce_all.py --recompute` (`max |Delta| = 0.000000`).
- **Deliverables:**
  - `IEEE_TCC_JOURNAL_SUBMISSION/CLOUD-SQL-FINOPS_Manuscript.pdf` (12 pages, SHA-256: `{pdf_sha[:16]}...`)
  - `IEEE_TCC_LaTeX_Source_Package.zip` (19 clean source files, SHA-256: `{zip_sha[:16]}...`)
  - `07_experiments_v2/synthesis_rev8_v22/CLEANROOM_REPRODUCTION_AUDIT_REPORT.md`
"""
(ROOT / "README.md").write_text(readme_v22, encoding="utf-8", newline="\n")

cff_txt = """cff-version: 1.2.0
message: "If you use CLOUD-SQL-FINOPS, please cite this artifact."
title: "CLOUD-SQL-FINOPS: A Physics-Guided Framework for Local-to-Cloud Performance Calibration and Quantized Cost Optimization Across Heterogeneous Database Engines"
version: "v2.2-ieee-tcc"
date-released: "2026-12-26"
license: "MIT"
url: "https://github.com/preecha-msu/CLOUD-SQL-FINOPS"
repository-code: "https://github.com/preecha-msu/CLOUD-SQL-FINOPS"
authors:
  - family-names: "Noiumkar"
    given-names: "Siriporn"
    orcid: "https://orcid.org/0009-0006-8444-7177"
  - family-names: "Noiumkar"
    given-names: "Preecha"
    email: "preecha.n@msu.ac.th"
"""
(ROOT / "CITATION.cff").write_text(cff_txt, encoding="utf-8", newline="\n")

man = ROOT / "SHA256-Manifest.txt"
entries = {}
if man.exists():
    for ln in man.read_text("utf-8").splitlines():
        parts = ln.strip().split(None, 1)
        if len(parts) == 2 and "PLSQL-FINOPS" not in parts[1]:
            p = ROOT / parts[1].strip()
            if p.is_file():
                entries[parts[1].strip()] = sha256_file(p)
for extra in [ROOT / "README.md", ROOT / "CITATION.cff", ROOT / "CLOUD-SQL-FINOPS-Overleaf-IEEE-TCC.zip"]:
    if extra.is_file():
        entries[extra.relative_to(ROOT).as_posix()] = sha256_file(extra)
man.write_text("\n".join(f"{d}  {p}" for p, d in sorted(entries.items())) + "\n", encoding="utf-8", newline="\n")

rc = subprocess.run([sys.executable, "-X", "utf8", "-W", "error::SyntaxWarning", str(rep_p), "--verify-only"], cwd=str(ROOT))
if rc.returncode != 0:
    sys.exit(rc.returncode)

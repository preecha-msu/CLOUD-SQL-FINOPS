import datetime, hashlib, re, subprocess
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
CHK_MD   = V2 / "MASTER_MANUSCRIPT_CHECKLIST.md"

src_img = FIG_DIR / "fig1_workflow_latest.png"
now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

if CHK_MD.exists():
    chk_txt = CHK_MD.read_text(encoding="utf-8")
    chk_txt = re.sub(r"- \*\*Latest Source Image Used for Fig 1:\*\*.*", lambda _: f"- **Latest Source Image Used for Fig 1:** `{src_img}`", chk_txt)
    chk_txt = re.sub(r"- \*\*Last Audited & Updated:\*\*.*", lambda _: f"- **Last Audited & Updated:** {now_str}", chk_txt)
    CHK_MD.write_text(chk_txt, encoding="utf-8", newline="\n")
    print("[OK] Updated MASTER_MANUSCRIPT_CHECKLIST.md", flush=True)

manifest_lines = [
    "# PLSQL-FINOPS-V2 Cryptographic Audit Manifest (IEEE Transactions on Cloud Computing)",
    f"# Updated: {now_str}",
    f"# Fig 1 Image File: {src_img}",
    "# Repository: https://github.com/preecha-msu/PLSQL-FINOPS",
]
targets = (
    sorted(RAW_V2.glob("*.csv")) + sorted(RAW_V2.glob("*.log")) + sorted(PROC_V2.glob("*.csv")) +
    sorted(FIG_DIR.glob("*.*")) + sorted(TBL_DIR.glob("*.tex")) +
    [MS_V2 / "main.tex", MS_V2 / "references.bib", OUT_PDF, OUT_ZIP]
)
for ap in targets:
    if ap.exists() and ap.is_file():
        manifest_lines.append(f"{hashlib.sha256(ap.read_bytes()).hexdigest()}  {ap.relative_to(V2).as_posix()}")
MAN_TXT.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")
print("[OK] Updated SHA256-Manifest.txt", flush=True)

subprocess.run([
    "git", "add",
    "08_manuscript_ieee_tcc/main.tex",
    "08_manuscript_ieee_tcc/figures/",
    "08_manuscript_ieee_tcc/tables/",
    OUT_PDF.name,
    OUT_ZIP.name,
    "SHA256-Manifest.txt",
    "MASTER_MANUSCRIPT_CHECKLIST.md",
], cwd=str(V2), check=True)

c_res = subprocess.run([
    "git", "commit", "-m",
    "feat(manuscript): finalize 8-page IEEE TCC PDF, Overleaf ZIP, Figure 1, checklist & SHA-256 manifest"
], cwd=str(V2), capture_output=True, text=True)
print(" ", (c_res.stdout.strip() or c_res.stderr.strip()), flush=True)

p_res = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print(" ", (p_res.stdout.strip() or p_res.stderr.strip()), flush=True)
print("=== [ALL DONE!] ===", flush=True)
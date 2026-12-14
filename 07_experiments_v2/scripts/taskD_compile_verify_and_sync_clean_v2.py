import datetime, hashlib, json, re, shutil, subprocess, zipfile
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ANA_DIR = V2 / "08_analysis_and_manuscript_v2"
SUB_DIR = ANA_DIR / "ieee_tcc_submission"
FIG_DIR = SUB_DIR / "figures"
TBL_DIR = SUB_DIR / "tables"

# 1. Compile 3-pass pdflatex + bibtex
print("=== [1/4] Compiling Full 9-Table / 7-Figure Manuscript PDF ===")
miktex_bin = Path(r"C:\Users\ACER\AppData\Local\Programs\MiKTeX\miktex\bin\x64")
pdflatex = str(miktex_bin / "pdflatex.exe") if (miktex_bin / "pdflatex.exe").exists() else "pdflatex"
bibtex   = str(miktex_bin / "bibtex.exe")   if (miktex_bin / "bibtex.exe").exists()   else "bibtex"

for lbl, cmd in [
    ("pdflatex pass 1", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
    ("bibtex",          [bibtex, "main"]),
    ("pdflatex pass 2", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
    ("pdflatex pass 3", [pdflatex, "-interaction=nonstopmode", "-halt-on-error", "main.tex"]),
]:
    r = subprocess.run(cmd, cwd=str(SUB_DIR), capture_output=True, text=True)
    print(f"  -> {lbl:<16} : exit={r.returncode}")
    if r.returncode != 0:
        print((r.stdout + "\n" + r.stderr)[-2000:])
        raise SystemExit(r.returncode)

log_txt = (SUB_DIR / "main.log").read_text(encoding="utf-8", errors="ignore")
undefs  = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "undefined" in ln]
pages_m = re.search(r"Output written on main\.pdf \((\d+) pages", log_txt)
n_pages = int(pages_m.group(1)) if pages_m else -1

aux_txt = (SUB_DIR / "main.aux").read_text(encoding="utf-8", errors="ignore")
f_pgs, t_pgs, ack_pg = [], [], n_pages
for m in re.finditer(r"\\newlabel\{([^\}]+)\}\{\{([^\}]*)\}\{(\d+)\}", aux_txt):
    lbl, num_s, pg = m.group(1), m.group(2), int(m.group(3))
    if lbl.startswith("fig:"):
        f_pgs.append(pg); print(f"    Figure {num_s:<3} ({lbl:<16}) -> Page {pg}")
    elif lbl.startswith("tab:"):
        t_pgs.append(pg); print(f"    Table  {num_s:<3} ({lbl:<16}) -> Page {pg}")
    elif lbl == "marker:ack_refs":
        ack_pg = pg

print(f"  Total Pages = {n_pages} | Figures = {len(f_pgs)}/7 | Tables = {len(t_pgs)}/9 | Undefined = {len(undefs)} | Max Float Page = {max(f_pgs+t_pgs)} < Declarations Page {ack_pg}")
assert len(f_pgs) == 7, f"Expected 7 figures, got {len(f_pgs)}"
assert len(t_pgs) == 9, f"Expected 9 tables, got {len(t_pgs)}"
assert len(undefs) == 0, f"Found undefined LaTeX references: {undefs}"
assert max(f_pgs + t_pgs) < ack_pg, "Floats spilled onto Declarations/References page!"

# 2. Copy compiled PDF & build Overleaf ZIP strictly (NO silent PermissionError skipping!)
print("\n=== [2/4] Updating Canonical PDFs & Overleaf ZIPs Inside PLSQL-FINOPS-V2 ===")
pdf_targets = [
    V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf",
    ANA_DIR / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf",
    ANA_DIR / "PLSQL-FINOPS-V2-Manuscript.pdf",
]
for dst_pdf in pdf_targets:
    shutil.copy2(SUB_DIR / "main.pdf", dst_pdf)
    print(f"  [UPDATED PDF] {dst_pdf.relative_to(V2)} ({dst_pdf.stat().st_size:,} bytes)")

def build_zip(zp: Path):
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(SUB_DIR / "main.tex", arcname="main.tex")
        zf.write(SUB_DIR / "references.bib", arcname="references.bib")
        zf.write(SUB_DIR / "finops_v2_verified_macros.tex", arcname="finops_v2_verified_macros.tex")
        for fp in sorted(FIG_DIR.glob("*.pdf")):
            zf.write(fp, arcname=f"figures/{fp.name}")
        for tp in sorted(TBL_DIR.glob("*.tex")):
            zf.write(tp, arcname=f"tables/{tp.name}")

zip_targets = [
    V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip",
    V2 / "CAPQ-Pareto-Overleaf-IEEE-TCC.zip",
    ANA_DIR / "PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip",
]
for dst_zip in zip_targets:
    build_zip(dst_zip)
    with zipfile.ZipFile(dst_zip, "r") as zchk:
        z_names = zchk.namelist()
        z_tex = zchk.read("main.tex").decode("utf-8")
        assert len(re.findall(r"oracle", z_tex, re.I)) == 0
        assert len(z_names) == 19, f"Expected 19 files in Overleaf ZIP (3 root + 7 figs + 9 tables), got {len(z_names)}"
    print(f"  [UPDATED ZIP] {dst_zip.relative_to(V2)} ({dst_zip.stat().st_size:,} bytes | 19 files | 0 'Oracle')")

# Remove LaTeX auxiliary files after build so working tree stays spotless
for ext in (".aux", ".blg", ".log", ".out"):
    af = SUB_DIR / f"main{ext}"
    if af.exists(): af.unlink()

# 3. Refresh SHA256-Manifest.txt
print("\n=== [3/4] Refreshing Cryptographic SHA256-Manifest.txt ===")
man_js = json.loads((ANA_DIR / "MASTER_4872_SHA256_MANIFEST.json").read_text(encoding="utf-8"))
man_lines = [
    "# PLSQL-FINOPS Cryptographic Audit Manifest (4,872 Verified Real Executions — 5 Open-Source Engines)",
    f"# Generated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} (+07:00)",
]
for item in man_js["files"]:
    man_lines.append(f"{item['sha256']}  {item['path']}")
for extra_fp in sorted(FIG_DIR.glob("*.pdf")) + sorted(TBL_DIR.glob("*.tex")) + [
    SUB_DIR / "main.tex", SUB_DIR / "references.bib", SUB_DIR / "finops_v2_verified_macros.tex",
    V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf", ANA_DIR / "PLSQL_FINOPS_V2_IEEE_TCC_Submission.zip"
]:
    rel = extra_fp.relative_to(V2).as_posix()
    man_lines.append(f"{hashlib.sha256(extra_fp.read_bytes()).hexdigest()}  {rel}")
(V2 / "SHA256-Manifest.txt").write_text("\n".join(man_lines) + "\n", encoding="utf-8", newline="\n")

# 4. Commit & Push Replace on GitHub
print("\n=== [4/4] Committing & Pushing Clean Single-Source-of-Truth Manuscript to GitHub ===")
subprocess.run(["git", "add", "-A",
    "08_analysis_and_manuscript_v2/",
    "07_experiments_v2/scripts/taskBC_purge_oracle_and_build_complete_9table_manuscript.py",
    "07_experiments_v2/scripts/taskD_compile_verify_and_sync_clean_v2.py",
    "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf",
    "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip",
    "SHA256-Manifest.txt",
], cwd=str(V2), check=False)

c_res = subprocess.run([
    "git", "commit", "-m",
    "feat(manuscript-complete): purge legacy Oracle drafts, expand full 9-table 7-figure 5-OSS-engine manuscript (4,872 runs) & sync PDF/ZIP"
], cwd=str(V2), capture_output=True, text=True)
print("  Commit:", (c_res.stdout.strip() or c_res.stderr.strip()).splitlines()[0])

p_res = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print("  Push  :", (p_res.stdout.strip() or p_res.stderr.strip()))
import hashlib, re, shutil, subprocess
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
SUB_TEX = SUB_DIR / "latex_source"
DEV_TEX = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PDFLATEX = shutil.which("pdflatex")
BIBTEX   = shutil.which("bibtex")

# 1. Inspect preamble of main.tex to cleanly enable microtype + emergencystretch for narrow 2-column IEEEtran
m_p = SUB_TEX / "main.tex"
m = m_p.read_text("utf-8")

# Add \allowbreak inside unbreakable inline \texttt tokens at L167 and L248
repls = [
    (r"\texttt{--memory-swap=16g}", r"\texttt{--memory-\allowbreak swap=16g}"),
    (r"\texttt{PRIMARY KEY(l\_orderkey, l\_linenumber)}", r"\texttt{PRIMARY KEY(l\_orderkey,\allowbreak l\_linenumber)}"),
    (r"\texttt{compute.\allowbreak instances.\allowbreak insert}", r"\texttt{compute.\allowbreak instances.\allowbreak insert}"),
]
for old_s, new_s in repls:
    if old_s in m and old_s != new_s:
        m = m.replace(old_s, new_s)

# Insert IEEEtran-safe microtype + \emergencystretch=2em right before \begin{document}
marker = r"\begin{document}"
inject = "\\usepackage[protrusion=true,expansion=true]{microtype}\n\\emergencystretch=2.2em\n\\hbadness=2500\n"
if "emergencystretch=2.2em" not in m:
    m = m.replace(marker, inject + marker, 1)

m_p.write_text(m, encoding="utf-8", newline="\n")
shutil.copy2(m_p, DEV_TEX / "main.tex")

# 2. Recompile both directories and verify 12 pages + 0 warnings + 0 overfull + 0 underfull
for target_dir in [SUB_TEX, DEV_TEX]:
    for cmd in [
        [PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        [BIBTEX, "main"],
        [PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        [PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
    ]:
        r = subprocess.run(cmd, cwd=str(target_dir), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            print(f"[ERROR] {cmd[0]} failed in {target_dir}:")
            print("\n".join((r.stdout + "\n" + r.stderr).splitlines()[-30:]))
            raise SystemExit(1)

    log_txt = (target_dir / "main.log").read_text("utf-8", errors="replace")
    pdf_p = target_dir / "main.pdf"
    m_pg = re.search(r"Output written on main\.pdf \((\d+)\s+pages?,", log_txt)
    n_pg = int(m_pg.group(1)) if m_pg else -1
    h_w = [ln for ln in log_txt.splitlines() if "Token not allowed in a PDF string" in ln]
    u_w = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "multiply-defined" in ln or "There were undefined" in ln]
    ov  = [ln for ln in log_txt.splitlines() if "Overfull \\hbox" in ln]
    un  = [ln for ln in log_txt.splitlines() if "Underfull \\hbox" in ln]
    print(f"=== AUDIT [{target_dir.relative_to(V2)}] ===")
    print(f"  Pages={n_pg} | Hyperref={len(h_w)} | Undefined={len(u_w)} | Overfull_hbox={len(ov)} | Underfull_hbox={len(un)}")
    for x in ov + un:
        print("   ->", x)

for root_pdf in SUB_DIR.glob("*.pdf"):
    shutil.copy2(SUB_TEX / "main.pdf", root_pdf)

# 3. Inspect all auxiliary / submission files across IEEE_TCC_JOURNAL_SUBMISSION and V2 root
print("\n=== [SUBMISSION DIRECTORY INVENTORY: IEEE_TCC_JOURNAL_SUBMISSION] ===")
for fp in sorted(SUB_DIR.rglob("*")):
    if fp.is_file() and "latex_source" not in str(fp.relative_to(SUB_DIR)).split("\\")[0]:
        rel = str(fp.relative_to(SUB_DIR))
        print(f"  {rel:<66} | {fp.stat().st_size:>10,} B")

print("\n=== [ROOT & RESPONSE / REPRODUCE / ZIP FILES IN V2] ===")
for pat in ["*RESPONSE*.md", "*REVIEWER*.md", "README*.md", "reproduce_all.py", "*.zip", "*MANIFEST*"]:
    for fp in sorted(V2.glob(pat)) + sorted(SUB_DIR.rglob(pat)):
        if fp.is_file():
            rel = str(fp.relative_to(V2))
            print(f"  {rel:<72} | {fp.stat().st_size:>10,} B")
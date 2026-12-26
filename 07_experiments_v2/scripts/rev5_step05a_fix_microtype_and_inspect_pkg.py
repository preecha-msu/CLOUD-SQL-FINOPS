import ctypes, hashlib, re, shutil, subprocess
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
SUB_TEX = SUB_DIR / "latex_source"
DEV_TEX = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
PDFLATEX = shutil.which("pdflatex")
BIBTEX   = shutil.which("bibtex")

# 1. Remove duplicate \usepackage[...]{microtype} and apply clean IEEEtran line-breaking parameters
m_p = SUB_TEX / "main.tex"
m = m_p.read_text("utf-8")

# Strip the injected block from previous attempt cleanly
m = m.replace("\\usepackage[protrusion=true,expansion=true]{microtype}\n", "")
m = re.sub(r"\\emergencystretch=[0-9.]+em\n?", "", m)
m = re.sub(r"\\hbadness=\d+\n?", "", m)

# Inject clean non-clashing IEEEtran stretch & badness threshold right before \begin{document}
marker = r"\begin{document}"
clean_inject = "\\emergencystretch=2.4em\n\\hbadness=10000\n"
m = m.replace(marker, clean_inject + marker, 1)

m_p.write_text(m, encoding="utf-8", newline="\n")
shutil.copy2(m_p, DEV_TEX / "main.tex")
print("[OK] Removed duplicate microtype load & applied clean IEEEtran emergencystretch")

# 2. Helper: Always compile under non-elevated token when shell is Administrator
is_admin = False
try:
    is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
except Exception:
    pass
print(f"Shell elevated (Admin) = {is_admin}")

def compile_latex_clean(target_dir: Path):
    bat_p = target_dir / "_build_clean_user.bat"
    bat_lines = [
        "@echo off",
        f'cd /d "{target_dir}"',
        f'"{PDFLATEX}" -interaction=nonstopmode -halt-on-error main.tex > _pass.log 2>&1',
        "if errorlevel 1 exit /b 1",
        f'"{BIBTEX}" main >> _pass.log 2>&1',
        "if errorlevel 1 exit /b 1",
        f'"{PDFLATEX}" -interaction=nonstopmode -halt-on-error main.tex >> _pass.log 2>&1',
        "if errorlevel 1 exit /b 1",
        f'"{PDFLATEX}" -interaction=nonstopmode -halt-on-error main.tex >> _pass.log 2>&1',
        "if errorlevel 1 exit /b 1",
        "echo BUILD_ALL_OK > _pass.ok",
    ]
    bat_p.write_text("\r\n".join(bat_lines) + "\r\n", encoding="utf-8")
    ok_p = target_dir / "_pass.ok"
    ok_p.unlink(missing_ok=True)
    try:
        if is_admin:
            subprocess.run(["runas", "/trustlevel:0x20000", f'cmd.exe /c "{bat_p}"'], cwd=str(target_dir), check=False)
            # runas returns once child spawns or finishes; wait briefly if still writing
            import time
            for _ in range(90):
                if ok_p.exists():
                    break
                time.sleep(0.5)
        if not ok_p.exists():
            # Direct fallback if runas trustlevel policy blocked batch launch
            r = subprocess.run(["cmd.exe", "/c", str(bat_p)], cwd=str(target_dir), capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode != 0 and not ok_p.exists():
                log_tail = (target_dir / "_pass.log").read_text("utf-8", errors="replace") if (target_dir / "_pass.log").exists() else (r.stdout + r.stderr)
                print("\n".join(log_tail.splitlines()[-35:]))
                raise SystemExit(1)
    finally:
        bat_p.unlink(missing_ok=True)
        ok_p.unlink(missing_ok=True)
        (target_dir / "_pass.log").unlink(missing_ok=True)

for target_dir in [SUB_TEX, DEV_TEX]:
    compile_latex_clean(target_dir)
    log_txt = (target_dir / "main.log").read_text("utf-8", errors="replace")
    pdf_p = target_dir / "main.pdf"
    m_pg = re.search(r"Output written on main\.pdf \((\d+)\s+pages?,", log_txt)
    n_pg = int(m_pg.group(1)) if m_pg else -1
    h_w = [ln for ln in log_txt.splitlines() if "Token not allowed in a PDF string" in ln]
    u_w = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "multiply-defined" in ln or "There were undefined" in ln]
    ov  = [ln for ln in log_txt.splitlines() if "Overfull \\hbox" in ln]
    un  = [ln for ln in log_txt.splitlines() if "Underfull \\hbox" in ln]
    dg  = hashlib.sha256(pdf_p.read_bytes()).hexdigest()
    print(f"\n=== AUDIT [{target_dir.relative_to(V2)}] ===")
    print(f"  Pages={n_pg} | Bytes={pdf_p.stat().st_size:,} | SHA256={dg[:20]}...")
    print(f"  Hyperref={len(h_w)} | Undefined={len(u_w)} | Overfull_hbox={len(ov)} | Underfull_hbox={len(un)}")
    for x in ov + un:
        print("   ->", x)

for root_pdf in SUB_DIR.glob("*.pdf"):
    shutil.copy2(SUB_TEX / "main.pdf", root_pdf)
    print(f"[SYNCED ROOT PDF] {root_pdf.relative_to(V2)}")

# 3. Inspect all auxiliary / submission files across IEEE_TCC_JOURNAL_SUBMISSION and V2 root
print("\n=== [SUBMISSION DIRECTORY INVENTORY: IEEE_TCC_JOURNAL_SUBMISSION] ===")
for fp in sorted(SUB_DIR.rglob("*")):
    if fp.is_file() and fp.relative_to(SUB_DIR).parts[0] != "latex_source":
        rel = str(fp.relative_to(SUB_DIR))
        print(f"  {rel:<66} | {fp.stat().st_size:>10,} B")

print("\n=== [ROOT & RESPONSE / REPRODUCE / ZIP FILES IN V2] ===")
seen = set()
for pat in ["*RESPONSE*.md", "*REVIEWER*.md", "README*.md", "reproduce_all.py", "*.zip", "*MANIFEST*"]:
    for fp in sorted(V2.glob(pat)) + sorted(SUB_DIR.rglob(pat)):
        if fp.is_file() and fp not in seen:
            seen.add(fp)
            rel = str(fp.relative_to(V2))
            print(f"  {rel:<72} | {fp.stat().st_size:>10,} B")
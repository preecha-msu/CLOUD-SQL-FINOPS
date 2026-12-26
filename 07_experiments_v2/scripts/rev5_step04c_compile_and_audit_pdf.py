import hashlib, re, shutil, subprocess
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_TEX = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/latex_source"
DEV_TEX = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

PDFLATEX = shutil.which("pdflatex")
BIBTEX   = shutil.which("bibtex")
if not PDFLATEX or not BIBTEX:
    raise RuntimeError(f"Could not find pdflatex ({PDFLATEX}) or bibtex ({BIBTEX}) in PATH!")

print(f"Using pdflatex : {PDFLATEX}")
print(f"Using bibtex   : {BIBTEX}")

def count_pdf_pages(pdf_path: Path, log_txt: str) -> int:
    m = re.search(r"Output written on main\.pdf \((\d+)\s+pages?,", log_txt)
    if m:
        return int(m.group(1))
    raw = pdf_path.read_bytes()
    return len(re.findall(rb"/Type\s*/Page\b(?!s)", raw))

def compile_latex_dir(target_dir: Path):
    steps = [
        [PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        [BIBTEX, "main"],
        [PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
        [PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
    ]
    # Try direct execution first (no cmd.exe quoting!)
    r0 = subprocess.run(steps[0], cwd=str(target_dir), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r0.returncode != 0 and "administrator" in (r0.stdout + r0.stderr).lower():
        print("  [INFO] Elevated shell detected; compiling via clean non-elevated batch script...")
        bat_p = target_dir / "_compile_non_elevated.bat"
        bat_body = (
            "@echo off\r\n"
            f"cd /d \"{target_dir}\"\r\n"
            f"\"{PDFLATEX}\" -interaction=nonstopmode -halt-on-error main.tex > _build_pass.log 2>&1 || exit /b 1\r\n"
            f"\"{BIBTEX}\" main >> _build_pass.log 2>&1 || exit /b 1\r\n"
            f"\"{PDFLATEX}\" -interaction=nonstopmode -halt-on-error main.tex >> _build_pass.log 2>&1 || exit /b 1\r\n"
            f"\"{PDFLATEX}\" -interaction=nonstopmode -halt-on-error main.tex >> _build_pass.log 2>&1 || exit /b 1\r\n"
        )
        bat_p.write_text(bat_body, encoding="utf-8")
        try:
            rr = subprocess.run(["runas", "/trustlevel:0x20000", str(bat_p)], cwd=str(target_dir), capture_output=True, text=True, encoding="utf-8", errors="replace")
            if rr.returncode != 0 or not (target_dir / "main.pdf").exists():
                b_log = (target_dir / "_build_pass.log").read_text("utf-8", errors="replace") if (target_dir / "_build_pass.log").exists() else (rr.stdout + rr.stderr)
                print("\n".join(b_log.splitlines()[-35:]))
                raise SystemExit(1)
        finally:
            bat_p.unlink(missing_ok=True)
            (target_dir / "_build_pass.log").unlink(missing_ok=True)
        return

    if r0.returncode != 0:
        print("  [ERROR] Pass 1 pdflatex failed:")
        print("\n".join((r0.stdout + "\n" + r0.stderr).splitlines()[-35:]))
        raise SystemExit(1)

    for cmd in steps[1:]:
        r = subprocess.run(cmd, cwd=str(target_dir), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            print(f"  [ERROR] {Path(cmd[0]).name} failed (rc={r.returncode}):")
            print("\n".join((r.stdout + "\n" + r.stderr).splitlines()[-35:]))
            raise SystemExit(1)

for target_dir in [SUB_TEX, DEV_TEX]:
    print(f"\n=== COMPILING {target_dir.relative_to(V2)} ===")
    compile_latex_dir(target_dir)

    pdf_p = target_dir / "main.pdf"
    log_txt = (target_dir / "main.log").read_text("utf-8", errors="replace")
    n_pages = count_pdf_pages(pdf_p, log_txt)
    out_summary = [ln for ln in log_txt.splitlines() if "Output written on main.pdf" in ln]

    hyperref_warns = [ln for ln in log_txt.splitlines() if "Token not allowed in a PDF string" in ln]
    undef_warns    = [ln for ln in log_txt.splitlines() if "Undefined" in ln or "multiply-defined" in ln or "There were undefined" in ln]
    overfull_h     = [ln for ln in log_txt.splitlines() if "Overfull \\hbox" in ln]
    underfull_h    = [ln for ln in log_txt.splitlines() if "Underfull \\hbox" in ln]

    dg_pdf = hashlib.sha256(pdf_p.read_bytes()).hexdigest()
    print(f"  pdflatex output     : {out_summary[-1] if out_summary else 'N/A'}")
    print(f"  Pages               : {n_pages}")
    print(f"  PDF SHA-256         : {dg_pdf[:24]}... ({pdf_p.stat().st_size:,} B)")
    print(f"  Hyperref PDF warns  : {len(hyperref_warns)}")
    print(f"  Undefined/Mult refs : {len(undef_warns)}")
    print(f"  Overfull \\hbox      : {len(overfull_h)}")
    print(f"  Underfull \\hbox     : {len(underfull_h)}")
    for uw in underfull_h:
        print(f"    -> {uw}")
    for oh in overfull_h:
        print(f"    -> {oh}")

for root_pdf in (V2 / "IEEE_TCC_JOURNAL_SUBMISSION").glob("*.pdf"):
    shutil.copy2(SUB_TEX / "main.pdf", root_pdf)
    print(f"\n[SYNCED ROOT PDF] {root_pdf.relative_to(V2)}")
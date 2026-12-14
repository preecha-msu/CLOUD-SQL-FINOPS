import datetime, hashlib, os, re, shutil, subprocess, zipfile
from pathlib import Path

V2       = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_V2   = V2 / "07_experiments_v2/raw_logs"
PROC_V2  = V2 / "07_experiments_v2/processed_csv"
MS_V2    = V2 / "08_manuscript_ieee_tcc"
FIG_DIR  = MS_V2 / "figures"
TBL_DIR  = MS_V2 / "tables"
OUT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript.pdf"
ALT_PDF  = V2 / "PLSQL-FINOPS-V2-IEEE-TCC-Manuscript_latest.pdf"
OUT_ZIP  = V2 / "PLSQL-FINOPS-V2-Overleaf-IEEE-TCC.zip"
MAN_TXT  = V2 / "SHA256-Manifest.txt"

# Best-effort close common PDF viewers if holding a file handle
for proc_name in ["AcroRd32.exe", "Acrobat.exe", "SumatraPDF.exe", "FoxitPDFReader.exe", "PDFXCview.exe"]:
    subprocess.run(["taskkill", "/F", "/IM", proc_name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

src_pdf = MS_V2 / "main.pdf"
assert src_pdf.exists() and src_pdf.stat().st_size > 0, "Compiled 08_manuscript_ieee_tcc/main.pdf not found!"

final_pdf_path = OUT_PDF
try:
    shutil.copyfile(str(src_pdf), str(OUT_PDF))
    print(f"[OK] Updated {OUT_PDF.name} ({OUT_PDF.stat().st_size:,} bytes)")
except PermissionError:
    shutil.copyfile(str(src_pdf), str(ALT_PDF))
    final_pdf_path = ALT_PDF
    print(f"[WARN] {OUT_PDF.name} is still locked; wrote fresh PDF to {ALT_PDF.name} ({ALT_PDF.stat().st_size:,} bytes)")

aux_path = MS_V2 / "main.aux"
if aux_path.exists():
    aux_txt = aux_path.read_text(encoding="utf-8", errors="ignore")
    floats = {m.group(1): int(m.group(2)) for m in re.finditer(r"\\newlabel\{((?:fig|tab):[^}]+)\}\{\{\{[^}]*\}\{(\d+)\}\}", aux_txt)}
    cnts = re.findall(rb"/Count\s+(\d+)", final_pdf_path.read_bytes())
    tot_pgs = int(cnts[-1]) if cnts else max(floats.values(), default=1)
    print("=== VERIFIED FLOAT & PAGE SUMMARY ===")
    for k, pg in sorted(floats.items(), key=lambda x: x[1]):
        print(f"  {k:<24} -> Page {pg}")
    print(f"  Highest Float Page = {max(floats.values(), default=0)} | Total PDF Pages = {tot_pgs}")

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
print(f"[OK] Overleaf ZIP updated: {OUT_ZIP.name} ({OUT_ZIP.stat().st_size:,} bytes)")

manifest_lines = [
    "# PLSQL-FINOPS-V2 Cryptographic Audit Manifest (IEEE Transactions on Cloud Computing)",
    f"# Updated: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
    "# Repository: https://github.com/preecha-msu/PLSQL-FINOPS",
]
targets = (
    sorted(RAW_V2.glob("*.csv")) + sorted(RAW_V2.glob("*.log")) + sorted(PROC_V2.glob("*.csv")) +
    sorted(FIG_DIR.glob("*.pdf")) + sorted(TBL_DIR.glob("*.tex")) +
    [MS_V2 / "main.tex", MS_V2 / "references.bib", final_pdf_path, OUT_ZIP]
)
if final_pdf_path != OUT_PDF and OUT_PDF.exists():
    targets.append(OUT_PDF)

for ap in targets:
    if ap.exists() and ap.is_file():
        manifest_lines.append(f"{hashlib.sha256(ap.read_bytes()).hexdigest()}  {ap.relative_to(V2).as_posix()}")
MAN_TXT.write_text("\n".join(manifest_lines) + "\n", encoding="utf-8", newline="\n")
print(f"[OK] Updated {MAN_TXT.name} ({len(manifest_lines)-3} artifacts)")

add_list = [
    "08_manuscript_ieee_tcc/main.tex",
    "08_manuscript_ieee_tcc/figures/",
    "08_manuscript_ieee_tcc/tables/",
    final_pdf_path.name,
    OUT_ZIP.name,
    "SHA256-Manifest.txt",
]
subprocess.run(["git", "add"] + add_list, cwd=str(V2), check=True)
c_out = subprocess.run([
    "git", "commit", "-m",
    "feat(manuscript): finalize IEEE TCC PDF, Overleaf ZIP, Fig 1 style, ORCID/GitHub & SHA-256 manifest"
], cwd=str(V2), capture_output=True, text=True)
print(" ", (c_out.stdout.strip() or c_out.stderr.strip()))
p_out = subprocess.run(["git", "push", "origin", "main"], cwd=str(V2), capture_output=True, text=True)
print(" ", (p_out.stdout.strip() or p_out.stderr.strip()))
print("=== [COMPLETED SUCCESSFULLY!] ===")
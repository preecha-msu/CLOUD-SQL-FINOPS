import hashlib, re, subprocess, sys, zipfile
from pathlib import Path

V2      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SUB_DIR = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
LOG_P   = SUB_DIR / "main.log"
TEX_P   = SUB_DIR / "main.tex"

log_lines = LOG_P.read_text("utf-8", errors="replace").splitlines()
print("=== [1. INSPECTING CURRENT OVERFULL \\hbox LINES] ===")
for i, ln in enumerate(log_lines):
    if "Overfull \\hbox" in ln:
        ctx = " | ".join(log_lines[i:min(len(log_lines), i+3)])
        print(" ", ctx[:160])

# Allow clean hyphenless line-breaks inside long inline \texttt identifiers & URLs
tex = TEX_P.read_text("utf-8")
replacements = {
    r"\texttt{innodb\_flush\_log\_at\_trx\_commit=1}": r"\texttt{innodb\_\allowbreak flush\_\allowbreak log\_\allowbreak at\_\allowbreak trx\_\allowbreak commit=1}",
    r"\texttt{synchronous\_commit=on}": r"\texttt{synchronous\_\allowbreak commit=on}",
    r"\texttt{compute.instances.insert}": r"\texttt{compute.\allowbreak instances.\allowbreak insert}",
    r"\texttt{https://github.com/preecha-msu/CLOUD-SQL-FINOPS}": r"\url{https://github.com/preecha-msu/CLOUD-SQL-FINOPS}",
    r"\texttt{--cpus=8 --memory=16g --memory-swap=16g}": r"\texttt{--cpus=8} \texttt{--memory=16g} \texttt{--memory-swap=16g}",
    r"\texttt{asia-southeast1-b}": r"\texttt{asia-\allowbreak southeast1-b}",
    r"\texttt{asia-southeast1-c}": r"\texttt{asia-\allowbreak southeast1-c}",
    r"\texttt{reproduce\_all.py}": r"\texttt{reproduce\_\allowbreak all.py}",
}
for k, v in replacements.items():
    tex = tex.replace(k, v)

# Also sync similar text adjustments into phaseE_master_synthesis_and_verifier.py so reproduce_all.py preserves 0 overfull boxes
synth_p = V2 / "07_experiments_v2/scripts/phaseE_master_synthesis_and_verifier.py"
stxt = synth_p.read_text("utf-8")
for k, v in replacements.items():
    stxt = stxt.replace(k, v)
synth_p.write_text(stxt, encoding="utf-8", newline="\n")
TEX_P.write_text(tex, encoding="utf-8", newline="\n")

print("\n=== [2. RUNNING SINGLE-COMMAND REPRODUCIBILITY ENTRY POINT (reproduce_all.py --verify-only)] ===")
r_rep = subprocess.run([sys.executable, str(V2 / "reproduce_all.py"), "--verify-only"], cwd=str(V2))
if r_rep.returncode != 0:
    sys.exit(r_rep.returncode)

# Re-check overfull boxes after rebuild
log_after = LOG_P.read_text("utf-8", errors="replace")
over_after = re.findall(r"Overfull \\hbox \([0-9.]+pt too wide\)", log_after)
print(f"\n[POST-POLISH OVERFULL \\hbox COUNT] = {len(over_after)}")
if over_after:
    for ln in log_after.splitlines():
        if "Overfull \\hbox" in ln:
            print("  Remaining:", ln)

# Package clean IEEE TCC submission bundle (.zip) containing main.tex, macros, references.bib, main.bbl, tables/, figures/, main.pdf
zip_out = V2 / "08_analysis_and_manuscript_v2/IEEE_TCC_CLOUD_SQL_FINOPS_Submission.zip"
include_files = [
    SUB_DIR / "main.tex",
    SUB_DIR / "finops_v2_verified_macros.tex",
    SUB_DIR / "references.bib",
    SUB_DIR / "main.bbl",
    SUB_DIR / "main.pdf",
    SUB_DIR / "artifact_verification_manifest.json",
] + sorted((SUB_DIR / "tables").glob("tab*.tex")) + sorted((SUB_DIR / "figures").glob("fig*.pdf"))

with zipfile.ZipFile(zip_out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
    for fp in include_files:
        if fp.exists():
            zf.write(fp, fp.relative_to(SUB_DIR))

z_sha = hashlib.sha256(zip_out.read_bytes()).hexdigest()
print("\n=== [3. SUBMISSION ARCHIVE READY] ===")
print(f"  Archive Path : {zip_out}")
print(f"  Archive Size : {zip_out.stat().st_size:,} bytes ({len(include_files)} files)")
print(f"  Archive SHA  : {z_sha[:32]}...")
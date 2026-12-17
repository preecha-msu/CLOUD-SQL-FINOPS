from pathlib import Path

SUB = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\08_analysis_and_manuscript_v2\ieee_tcc_submission")

print("=== [A] finops_v2_verified_macros.tex ===")
print((SUB / "finops_v2_verified_macros.tex").read_text("utf-8"))

print("\n=== [B] references.bib (BibTeX keys) ===")
for ln in (SUB / "references.bib").read_text("utf-8").splitlines():
    if ln.strip().startswith("@") or "title" in ln.lower():
        print(" ", ln[:115])

print("\n=== [C] Figures directory inside ieee_tcc_submission ===")
for fp in sorted(SUB.rglob("*.pdf")) + sorted(SUB.rglob("*.png")):
    print(f"  {str(fp.relative_to(SUB)):<55} ({fp.stat().st_size:>9,} B)")

print("\n=== [D] main.tex (Full 250 lines) ===")
for i, ln in enumerate((SUB / "main.tex").read_text("utf-8").splitlines(), 1):
    print(f"L{i:>3}: {ln}")
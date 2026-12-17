from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
print("=== [1] Locating .tex, .bib, and generator scripts in PLSQL-FINOPS-V2 ===")
for ext in ("*.tex", "*.bib", "*macro*.py", "*fig*.py", "*table*.py", "*build*.py"):
    for fp in sorted(V2.rglob(ext)):
        if ".git" in fp.parts or "venv" in fp.parts:
            continue
        rel = fp.relative_to(V2)
        print(f"  {str(rel):<78} ({fp.stat().st_size:>8,} B)")

# Find main IEEE TCC manuscript .tex
tex_files = [p for p in V2.rglob("*.tex") if "documentclass" in p.read_text("utf-8", errors="ignore")]
print("\n=== [2] Main Manuscript .tex Outline (Sections, Tables, Figures, Inputs) ===")
for tf in tex_files:
    print(f"--- Main TeX: {tf.relative_to(V2)} ({len(tf.read_text('utf-8', errors='ignore').splitlines())} lines) ---")
    for idx, ln in enumerate(tf.read_text("utf-8", errors="ignore").splitlines(), 1):
        s = ln.strip()
        if any(k in s for k in ("\\documentclass", "\\title", "\\section", "\\subsection", "\\caption{", "\\label{tab:", "\\label{fig:", "\\input{", "\\bibliography")):
            print(f"  L{idx:>4}: {s[:115]}")
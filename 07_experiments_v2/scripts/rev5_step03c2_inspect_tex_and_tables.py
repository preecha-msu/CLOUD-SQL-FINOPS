import difflib
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
sub_dir = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/latex_source"
dev_dir = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

print("=== [3] MANUSCRIPT TREE & TABLE FILES IN IEEE_TCC_JOURNAL_SUBMISSION/latex_source ===")
for p in sorted(sub_dir.rglob("*.tex")):
    rel = str(p.relative_to(sub_dir))
    print(f"  {rel:<58} | {p.stat().st_size:>8,} B")

print("\n=== [4] DIFF CHECK BETWEEN sub_dir/main.tex AND dev_dir/main.tex ===")
s_lines = (sub_dir / "main.tex").read_text("utf-8").splitlines()
d_lines = (dev_dir / "main.tex").read_text("utf-8").splitlines()
print(f"  sub_dir lines={len(s_lines)} vs dev_dir lines={len(d_lines)}")
diff = list(difflib.unified_diff(s_lines, d_lines, fromfile="sub/main.tex", tofile="dev/main.tex", lineterm="", n=1))
for dl in diff[:60]:
    print("  ", dl[:135])

print("\n=== [5] LINES 1..155 AND 196..288 OF sub_dir/main.tex ===")
for i in range(0, min(155, len(s_lines))):
    if any(k in s_lines[i] for k in ("\\newcommand", "\\def\\", "abstract", "11,273", "76", "input{", "FinOps", "Table", "LODSO", "SF=10")):
        print(f"  L{i+1:04d}: {s_lines[i][:135]}")
print("  --- L0196..END ---")
for i in range(195, len(s_lines)):
    print(f"  L{i+1:04d}: {s_lines[i][:135]}")

print("\n=== [6] INSPECT MACROS & TARGET TABLES (tab5/tab6/tab7/tab8/tab9) ===")
for p in sorted(sub_dir.rglob("*.tex")):
    if p.name != "main.tex":
        print(f"\n--- FILE: {p.relative_to(sub_dir)} ---")
        txt = p.read_text("utf-8", errors="replace")
        for idx, ln in enumerate(txt.splitlines(), 1):
            print(f"  L{idx:03d}: {ln[:135]}")
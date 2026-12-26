import re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"

print("=== [1] FIND SCRIPTS GENERATING fig1 AND fig7 ===")
for sp in sorted((EXP / "scripts").glob("*.py")):
    txt = sp.read_text(encoding="utf-8", errors="replace")
    if "fig1_unified" in txt or "fig7_cross_arch" in txt:
        print(f"  -> {sp.name} | fig1={'fig1_unified' in txt} | fig7={'fig7_cross_arch' in txt}")

print("\n=== [2] INSPECT rev2_step08 (fig7 generator) ===")
s08 = EXP / "scripts/rev2_step08_sha256_fig7_and_inspect_tex.py"
if s08.exists():
    for i, ln in enumerate(s08.read_text(encoding="utf-8").splitlines(), 1):
        print(f"  {i:03d}: {ln}")

print("\n=== [3] INSPECT fig1 GENERATOR IN scripts ===")
for sp in sorted((EXP / "scripts").glob("*.py")):
    txt = sp.read_text(encoding="utf-8", errors="replace")
    if "fig1_unified_5engine_dualcloud_workflow" in txt:
        lines = txt.splitlines()
        for i, ln in enumerate(lines, 1):
            if "fig1_unified" in ln:
                start = max(0, i - 35)
                end = min(len(lines), i + 25)
                print(f"--- {sp.name} (L{start+1}..L{end}) ---")
                for j in range(start, end):
                    print(f"  {j+1:03d}: {lines[j]}")

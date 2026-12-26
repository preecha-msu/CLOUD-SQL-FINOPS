from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_TEX = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/latex_source"

print("=== [1] main.tex (LINES 75..304) ===")
for i, ln in enumerate((SUB_TEX / "main.tex").read_text("utf-8").splitlines(), 1):
    if i >= 75:
        print(f"L{i:03d}: {ln}")

for tname in [
    "tab1_related_work_comparison.tex",
    "tab6_disjoint_finops_100m.tex",
    "tab7_tpch_sf1_and_sf10.tex",
    "tab8_concurrency_3envs.tex",
    "tab9_decision_matrix.tex",
]:
    print(f"\n=== [TABLE] {tname} ===")
    for i, ln in enumerate((SUB_TEX / "tables" / tname).read_text("utf-8").splitlines(), 1):
        print(f"L{i:02d}: {ln}")

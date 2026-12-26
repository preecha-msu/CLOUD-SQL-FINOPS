from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
sub_dir = V2 / "IEEE_TCC_JOURNAL_SUBMISSION/latex_source"

lines = (sub_dir / "main.tex").read_text("utf-8").splitlines()
print("=== [MAIN.TEX TARGET LINES (FULL WIDTH)] ===")
target_ranges = [(68, 104), (154, 171), (195, 206), (225, 236), (244, 276)]
for lo, hi in target_ranges:
    print(f"\n--- main.tex L{lo}..L{hi} ---")
    for idx in range(lo - 1, min(hi, len(lines))):
        print(f"L{idx+1:04d}: {lines[idx]}")

for tf in [
    "tables/tab2_hardware_taxonomy_parity.tex",
    "tables/tab6_disjoint_finops_100m.tex",
    "tables/tab7_tpch_sf1_and_sf10.tex",
    "tables/tab9_decision_matrix.tex",
]:
    print(f"\n=== [{tf} (FULL WIDTH)] ===")
    t_lines = (sub_dir / tf).read_text("utf-8").splitlines()
    for idx, ln in enumerate(t_lines, 1):
        print(f"L{idx:03d}: {ln}")
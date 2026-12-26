import ast
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
STEP5 = V2 / "07_experiments_v2/scripts/rev4_step05_fulltext_verifier_and_final_seal.py"

txt = STEP5.read_text(encoding="utf-8")
old_rx = r'suite_nums_in_tab2 = [int(x.replace("{,}", "").replace(",", "")) for x in re.findall(r"CSVs\s*=\s*([0-9\{,\}]+)\)", tab2_exp)]'
new_rx = r'suite_nums_in_tab2 = [int(x.replace("{,}", "").replace(",", "")) for x in re.findall(r"CSVs\s*\$?=\s*([0-9\{,\}]+)\$?\)", tab2_exp)]'

assert old_rx in txt, "Could not locate suite_nums_in_tab2 regex in rev4_step05!"
txt_fixed = txt.replace(old_rx, new_rx, 1)
ast.parse(txt_fixed)
STEP5.write_text(txt_fixed, encoding="utf-8", newline="\n")
print("[OK] Fixed LaTeX math-mode '$' handling in Gate 2b regex & AST-verified!")
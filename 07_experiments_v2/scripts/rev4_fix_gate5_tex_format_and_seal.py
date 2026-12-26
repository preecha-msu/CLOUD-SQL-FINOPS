import ast, re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
STEP5 = V2 / "07_experiments_v2/scripts/rev4_step05_fulltext_verifier_and_final_seal.py"

txt = STEP5.read_text(encoding="utf-8")

old_g5 = '''check_gate("Issue 5: Sec 7.1 exact match with Table 6A FinOps",
           all(tok in main_exp and tok in tab6_exp for tok in ("0.50\\\\text{ GiB}", "\\\\$0.129", "\\\\$1.55", "\\\\$3.91", "\\\\$20.11"))
           and all(bad not in main_exp for bad in ("0.45\\\\text{ GiB}", "\\\\$0.120", "\\\\$1.44", "\\\\$3.80", "\\\\$20.12")),
           "0.50 GiB, $0.129, $1.55/$3.91/$20.11 matched")'''

new_g5 = '''check_gate("Issue 5: Sec 7.1 exact match with Table 6A FinOps",
           ("0.50\\\\text{ GiB}" in main_exp and "0.50 GiB" in tab6_exp)
           and all(tok in main_exp and tok in tab6_exp for tok in ("\\\\$0.129", "\\\\$1.55", "\\\\$3.91", "\\\\$20.11"))
           and all(re.search(bad_rx, main_exp) is None for bad_rx in (r"0\\.45\\\\text\\{\\s*GiB\\}", r"\\\\\\$0\\.120(?!\\d)", r"\\\\\\$1\\.44(?!\\d)", r"\\\\\\$3\\.80(?!\\d)", r"\\\\\\$20\\.12(?!\\d)")),
           "0.50 GiB, $0.129, $1.55/$3.91/$20.11 matched")'''

assert old_g5 in txt, "Could not locate Issue 5 check_gate block in rev4_step05!"
txt_fixed = txt.replace(old_g5, new_g5, 1)
ast.parse(txt_fixed)
STEP5.write_text(txt_fixed, encoding="utf-8", newline="\n")
print("[OK] Updated Gate 5 TeX token matcher (\textbf{0.50 GiB} in Table 6A == $0.50\text{ GiB}$ in Sec 7.1) & AST-verified!")
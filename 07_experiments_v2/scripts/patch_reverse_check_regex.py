import ast
from pathlib import Path

synth_p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\phaseE_master_synthesis_and_verifier.py")
txt = synth_p.read_text("utf-8")

old_chk = """# Reverse Provenance Check 1: Verify self source code contains ZERO legacy hardcoded data arrays
self_src = Path(__file__).read_text("utf-8")
forbidden_hardcodes = ["5060", "+ 5", "ISO_SUM_S =", "M7_FOOT_MIB =", "gce_m4 =", "loc_m4 =", "[3.3, 13.0, 25.5]"]
leaked_tokens = [tok for tok in forbidden_hardcodes if tok in self_src.split("# Reverse Provenance Check 1")[0]]
if leaked_tokens:
    raise AssertionError(f"Hardcoded data tokens still present in synthesis script: {leaked_tokens}")"""

new_chk = """# Reverse Provenance Check 1: Verify self source code contains ZERO legacy hardcoded data arrays
self_src = Path(__file__).read_text("utf-8").split("# Reverse Provenance Check 1")[0]
forbidden_patterns = [
    (r"\\b5060\\b", "hardcoded 5060 baseline"),
    (r"len\\(c3_100m\\)\\s*\\+\\s*5\\b", "hardcoded + 5 run offset"),
    (r"\\bISO_SUM_S\\s*=", "hardcoded ISO_SUM_S dict"),
    (r"\\bM7_FOOT_MIB\\s*=", "hardcoded M7_FOOT_MIB dict"),
    (r"\\bgce_m4\\s*=", "hardcoded gce_m4 dict"),
    (r"\\bloc_m4\\s*=", "hardcoded loc_m4 dict"),
    (r"\\[3\\.3,\\s*13\\.0,\\s*25\\.5\\]", "hardcoded DuckDB spawn array"),
]
leaked_tokens = [label for pat, label in forbidden_patterns if re.search(pat, self_src)]
if leaked_tokens:
    raise AssertionError(f"Hardcoded data tokens still present in synthesis script: {leaked_tokens}")"""

assert old_chk in txt, "Target Reverse Provenance Check 1 block not found!"
txt = txt.replace(old_chk, new_chk)

ast.parse(txt, filename=str(synth_p))
synth_p.write_text(txt, encoding="utf-8", newline="\n")
print("[FIXED & AST VERIFIED] Upgraded Reverse Provenance Check 1 to exact regex boundaries.")
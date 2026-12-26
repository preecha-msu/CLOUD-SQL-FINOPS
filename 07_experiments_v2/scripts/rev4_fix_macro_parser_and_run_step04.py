import ast, re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
p = V2 / "07_experiments_v2/scripts/rev4_step04_surgical_manuscript_tables_and_fig1.py"
txt = p.read_text(encoding="utf-8-sig").replace("\ufeff", "")

# Replace _parse_mac_float definition cleanly using exact string slicing (zero regex backslash escaping risk)
old_fn_pat = re.compile(r"def _parse_mac_float\(m_name: str, fallback: float\) -> float:[\s\S]*?return float\(nums\[0\]\) if nums else fallback")

safe_fn = r'''def _parse_mac_float(m_name: str, fallback: float) -> float:
    needle = "\\newcommand{\\" + m_name + "}{"
    idx = m_txt.find(needle)
    if idx == -1:
        return fallback
    val_str = m_txt[idx + len(needle) :].split("}", 1)[0]
    nums = re.findall(r"[-+]?\d*\.\d+|\d+", val_str)
    return float(nums[0]) if nums else fallback'''

assert old_fn_pat.search(txt) is not None, "Could not locate _parse_mac_float in rev4_step04!"
txt_fixed = old_fn_pat.sub(lambda _: safe_fn, txt, count=1)
ast.parse(txt_fixed)
p.write_text(txt_fixed, encoding="utf-8", newline="\n")
print("[OK] Replaced _parse_mac_float with exact zero-regex-escape lookup & AST-verified!")
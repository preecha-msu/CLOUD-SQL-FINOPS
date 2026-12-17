import ast
from pathlib import Path

p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\phaseC_step2b_e2e_100m_n10_2zones.py")
txt = p.read_text(encoding="utf-8")

# Replace outer triple-double-quote delimiter of remote_100m_py with triple-single-quote so inner """ never closes it prematurely
marker_start = "remote_100m_py = r\"\"\""
marker_end   = "\n\"\"\"\n\ndef ssh_vm("
assert marker_start in txt, "Start marker not found"
assert marker_end in txt, "End marker not found"

head, rest = txt.split(marker_start, 1)
body, tail = rest.split(marker_end, 1)

rebuilt = head + "remote_100m_py = r'''" + body + "\n'''\n\ndef ssh_vm(" + tail
ast.parse(rebuilt, filename=str(p))
p.write_text(rebuilt, encoding="utf-8", newline="\n")
print(f"[REPAIRED & AST VERIFIED] {p.name} is valid Python syntax.")
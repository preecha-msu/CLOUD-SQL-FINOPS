import ast
from pathlib import Path

synth_p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\phaseE_master_synthesis_and_verifier.py")
txt = synth_p.read_text("utf-8")

old_frag = r'f"Cold Container $\\rightarrow$ 1st Cold $\\rightarrow$ Warm ($10\\text{M}$)'
new_frag = r'f"Cold Container $\\rightarrow$ 1st Cold $\\rightarrow$ Warm ($10\\text{{M}}$)'

assert old_frag in txt, "Target f-string fragment not found!"
txt = txt.replace(old_frag, new_frag)

ast.parse(txt, filename=str(synth_p))
synth_p.write_text(txt, encoding="utf-8", newline="\n")
print("[FIXED & AST VERIFIED] Escaped LaTeX \\text{{M}} inside Python f-string at line 653.")
from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
gi = v2 / ".gitignore"

extra_rules = """
# Private grant proposals, unrelated archives, and temporary scratch folders
07_grant_proposal/
07_experiments_v2/tpch_parity_gate_tmp/
07_experiments_v2/figures_pdf/fig1_plsql_finops_v2_workflow.png
CAPQ-Pareto-Overleaf-IEEE-TCC.zip
Gemini_Generated_Image_*.jpeg
*.jpeg
"""

txt = gi.read_text("utf-8")
if "07_grant_proposal/" not in txt:
    gi.write_text(txt.rstrip() + "\n" + extra_rules, encoding="utf-8", newline="\n")
    print("[UPDATED .gitignore] Excluded grant proposal, unrelated ZIP, temp JPEG, and 35.6MB parity_gate_tmp.")
else:
    print("[OK] .gitignore already contains the exclusion rules.")
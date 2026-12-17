import ast
from pathlib import Path

p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\phaseC_step2b_e2e_100m_n10_2zones.py")
txt = p.read_text(encoding="utf-8")

# Match /tmp/job_{job_name}.sh expected by /tmp/gce_agent_ctl.py
txt = txt.replace('f"{job_name}.sh"', 'f"job_{job_name}.sh"')
txt = txt.replace('f"{vm}:/tmp/{job_name}.sh"', 'f"{vm}:/tmp/job_{job_name}.sh"')

ast.parse(txt, filename=str(p))
p.write_text(txt, encoding="utf-8", newline="\n")
print("[FIXED & AST VERIFIED] Remote script path aligned with gce_agent_ctl.py (/tmp/job_<name>.sh).")
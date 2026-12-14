import subprocess, sys
from pathlib import Path

target = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\step_b3_2_fix_and_complete72.py")
txt = target.read_text(encoding="utf-8")

old_blk = """elif spec in ("M7_BASE", "M7_OPT"):
    dbf = f"/var/lib/duckdb/{{spec.lower()}}.duckdb" """.strip()

# Close primary connection `con` BEFORE opening `c_m7` and attaching `finops_smoke.duckdb`, and guard final `con.close()`
txt = txt.replace(
    'elif spec in ("M7_BASE", "M7_OPT"):\n    dbf = f"/var/lib/duckdb/{{spec.lower()}}.duckdb"',
    'elif spec in ("M7_BASE", "M7_OPT"):\n    con.close()\n    con = None\n    dbf = f"/var/lib/duckdb/{{spec.lower()}}.duckdb"'
)
txt = txt.replace(
    'con.close()\nprint(json.dumps({{"c": int(c),',
    'if con is not None:\n    con.close()\nprint(json.dumps({{"c": int(c),'
)

target.write_text(txt, encoding="utf-8", newline="\n")
print("[OK] Patched DuckDB 2.0 unique file-handle close before M7 ATTACH. Re-running full 72/72 verification...", flush=True)
subprocess.run([sys.executable, str(target)], check=True)
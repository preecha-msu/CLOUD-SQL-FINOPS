import re
from pathlib import Path

p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\reviewer_task2_real_diagnostics_memsens_tpch10.py")
txt = p.read_text(encoding="utf-8")

# 1. ขยายความกว้างคอลัมน์ข้อความ TPC-H ทั้งหมดด้วย Regex เพื่อป้องกัน Error 1406
txt = re.sub(r"VARCHAR\(\d+\)", "VARCHAR(200)", txt)
txt = re.sub(r"CHAR\(1\)", "CHAR(4)", txt)

# 2. แก้ไวยากรณ์ SET SESSION sql_mode ให้ถูกต้อง 100% (ไม่ใช้ '''')
txt = re.sub(r"SET SESSION sql_mode\s*=\s*'+", "SET SESSION sql_mode=''", txt)
if "SET SESSION sql_mode=''" not in txt:
    txt = txt.replace(
        "CREATE DATABASE tpch; USE tpch;",
        "CREATE DATABASE IF NOT EXISTS tpch; USE tpch; SET SESSION sql_mode='';"
    )

p.write_text(txt, encoding="utf-8")
print("[OK] Patched wider TPC-H columns (VARCHAR(200)) & valid sql_mode=''.")
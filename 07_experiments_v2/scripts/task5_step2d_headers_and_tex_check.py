import csv, shutil
from pathlib import Path

V2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ONP = V2 / "07_experiments_v2/raw_logs_5engines_oss"

print("=== [1] TeX Toolchain Check ===")
for tool in ("pdflatex", "bibtex", "latexmk"):
    print(f"  {tool:<10}: {shutil.which(tool)}")

csv_list = [
    ONP / "telemetry_onprem_core500k_5engines_720runs.csv",
    ONP / "telemetry_onprem_tpch_sf10_verified_90runs.csv",
    ONP / "telemetry_onprem_tpch_sf10_realdata_compression.csv",
    ONP / "telemetry_onprem_wal_redo_and_chunked_dml_ablation.csv",
    ONP / "telemetry_onprem_outofcore_20m_cgroup_4_8_16gib.csv",
    ONP / "telemetry_onprem_quiesce_mariadb_100m_m2_5reps.csv",
]

print("\n=== [2] Exact Headers & Sample/Full Rows of New On-Premise CSVs ===")
for fp in csv_list:
    rows = list(csv.DictReader(fp.read_text("utf-8").splitlines()))
    print(f"\n--- {fp.name} (rows={len(rows)}) ---")
    print("  COLS:", list(rows[0].keys()) if rows else [])
    limit = len(rows) if len(rows) <= 30 else 6
    for r in rows[:limit]:
        print(" ", dict(r))
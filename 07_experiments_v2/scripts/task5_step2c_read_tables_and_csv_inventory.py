import csv
from pathlib import Path

V2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SUB = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"

print("=== [1] All Telemetry CSV Files & Row Counts in 07_experiments_v2 ===")
total_rows = 0
for fp in sorted((V2 / "07_experiments_v2").rglob("*.csv")):
    rows = list(csv.DictReader(fp.read_text("utf-8", errors="ignore").splitlines()))
    cols = list(rows[0].keys()) if rows else []
    total_rows += len(rows)
    print(f"  {str(fp.relative_to(V2)):<80} | rows={len(rows):>5} | cols={cols[:5]}")
print(f"  >>> Total raw CSV rows discovered: {total_rows:,}")

print("\n=== [2] Contents of tables/tab1..tab9 ===")
for tf in sorted((SUB / "tables").glob("*.tex")):
    print(f"\n--- {tf.name} ---")
    print(tf.read_text("utf-8"))
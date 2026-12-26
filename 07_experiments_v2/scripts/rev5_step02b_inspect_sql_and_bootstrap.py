from pathlib import Path

PAYLOAD = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\gcp_cloud_payload")

print("=== [A] rev3_remote_bootstrap.sh & gce_agent_ctl.py ===")
print((PAYLOAD / "rev3_remote_bootstrap.sh").read_text("utf-8"))
print("--- gce_agent_ctl.py ---")
print((PAYLOAD / "gce_agent_ctl.py").read_text("utf-8"))

print("\n=== [B] rev2_cloud_controlled_worker.py (TPC-H SF=10 SQL & PG17 INDEXES) ===")
r2_lines = (PAYLOAD / "rev2_cloud_controlled_worker.py").read_text("utf-8").splitlines()
for i, ln in enumerate(r2_lines, 1):
    if any(k in ln for k in ("def ", "TPCH_", "CREATE TABLE", "CREATE INDEX", "PRIMARY KEY", "orders", "lineitem", "customer", "supplier", "nation", "region", "RF1")):
        print(f"  [R2 L{i:03d}] {ln[:135]}")

print("\n=== [C] rev3_cloud_worker.py L195..L280 (SF=10 DDL) & L398..L515 (100M E2E 360G) ===")
r3_lines = (PAYLOAD / "rev3_cloud_worker.py").read_text("utf-8").splitlines()
for i in range(194, min(280, len(r3_lines))):
    print(f"  [R3 L{i+1:03d}] {r3_lines[i][:135]}")
print("  ...")
for i in range(397, min(515, len(r3_lines))):
    print(f"  [R3 L{i+1:03d}] {r3_lines[i][:135]}")
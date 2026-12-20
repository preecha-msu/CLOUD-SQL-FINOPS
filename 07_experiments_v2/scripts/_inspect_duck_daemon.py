import ast
from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
w_py = (v2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py").read_text("utf-8").splitlines()

print("=== [DUCK_DAEMON_CODE L116..L255] ===")
for i in range(115, 255):
    print(f"L{i+1:04d}: {w_py[i]}")
#!/usr/bin/env python3
"""
Step 3B (READ-ONLY): Extracts exact data generator & DuckDB harness lines from
step_c1_1, step_c1_2, step_c1_3, and gce_remote_3tier_and_100m_5engines.py,
and checks live GCE asia-southeast1 CPU/SSD quotas for parallel cloud execution.
"""
import json
import subprocess
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SC = V2 / "07_experiments_v2/scripts"
PL = V2 / "07_experiments_v2/gcp_cloud_payload"

for fname, max_l in [
    ("step_c1_1_core500k_randomized_10reps.py", 135),
    ("step_c1_2_multiscale_5engines.py", 145),
    ("step_c1_3_tpch_sf1_out_of_sample.py", 120),
]:
    fp = SC / fname
    print(f"=== [{fname} (first {max_l} lines)] ===")
    if fp.exists():
        for i, ln in enumerate(fp.read_text("utf-8", errors="replace").splitlines()[:max_l], 1):
            if ln.strip():
                print(f"  L{i:03d}: {ln[:118]}")

fp_gce = PL / "gce_remote_3tier_and_100m_5engines.py"
print(f"\n=== [{fp_gce.name} (DuckDB & MariaDB sections)] ===")
if fp_gce.exists():
    lines = fp_gce.read_text("utf-8", errors="replace").splitlines()
    for i, ln in enumerate(lines, 1):
        if any(k in ln.lower() for k in ("duckdb", "mariadb", "m1_opt", "m2_opt", "m4_opt", "m6_opt", "docker run")):
            print(f"  L{i:03d}: {ln[:118]}")

print("\n=== [GCE asia-southeast1 LIVE QUOTA CHECK] ===")
GCLOUD = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"
r = subprocess.run(
    [GCLOUD, "compute", "regions", "describe", "asia-southeast1", "--project=cascade-sql-v4-msu-2026", "--format=json"],
    capture_output=True, text=True
)
if r.returncode == 0 and r.stdout.strip():
    qd = json.loads(r.stdout)
    watch = {"CPUS", "N2_CPUS", "N2D_CPUS", "E2_CPUS", "SSD_TOTAL_GB", "DISKS_TOTAL_GB", "LOCAL_SSD_TOTAL_GB", "IN_USE_ADDRESSES"}
    for q in qd.get("quotas", []):
        if q["metric"] in watch:
            print(f"  {q['metric']:<22} | usage={q['usage']:>6.0f} / limit={q['limit']:<6.0f} | free={q['limit']-q['usage']:>6.0f}")
else:
    print("  Quota query error:", r.stderr.strip()[:300])
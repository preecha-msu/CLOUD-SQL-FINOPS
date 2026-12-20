#!/usr/bin/env python3
"""
Step 3C (READ-ONLY): Inspects existing datasets in E:\DockerWSL\finops_data_lake,
docker-compose.locked.yml, and exact SQL / DuckDB invocation in step_c1_1, step_c1_3,
and phaseC_remote_vm_worker.py so Phase 3 & 4 real executions preserve exact checksums.
"""
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SC = V2 / "07_experiments_v2/scripts"
PL = V2 / "07_experiments_v2/gcp_cloud_payload"
LAKE = Path(r"E:\DockerWSL\finops_data_lake")

print("=== [1] EXISTING DATASETS IN E:\\DockerWSL\\finops_data_lake ===")
if LAKE.exists():
    for p in sorted(LAKE.rglob("*")):
        if p.is_file():
            print(f"  {str(p.relative_to(LAKE)):<55} | {p.stat().st_size / (1024*1024):8.2f} MiB")
else:
    print("  E:\\DockerWSL\\finops_data_lake DOES NOT EXIST")

print("\n=== [2] docker-compose.locked.yml ===")
dc = V2 / "09_docker_5engines_parity/docker-compose.locked.yml"
if dc.exists():
    for i, ln in enumerate(dc.read_text("utf-8", errors="replace").splitlines(), 1):
        print(f"  L{i:03d}: {ln[:118]}")

print("\n=== [3] step_c1_1_core500k (L220 to end: SQL & DuckDB runner) ===")
c11 = (SC / "step_c1_1_core500k_randomized_10reps.py").read_text("utf-8", errors="replace").splitlines()
print(f"  Total lines = {len(c11)}")
for i in range(219, len(c11)):
    if c11[i].strip():
        print(f"  L{i+1:03d}: {c11[i][:118]}")

print("\n=== [4] phaseC_remote_vm_worker.py (full inspection) ===")
pcw = (PL / "phaseC_remote_vm_worker.py").read_text("utf-8", errors="replace").splitlines()
print(f"  Total lines = {len(pcw)}")
for i, ln in enumerate(pcw, 1):
    if ln.strip():
        print(f"  L{i:03d}: {ln[:118]}")
#!/usr/bin/env python3
r"""
Step 3D (READ-ONLY): Prints untruncated engine config files, gcp_v2_runner.py container specs,
step_c1_3 TPC-H queries, and step_c1_4 concurrency queries so Phase 3 & 4 real executions
match existing schemas and ground-truth checksums down to 0.01.
"""
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
CFG = V2 / "09_docker_5engines_parity/configs"
SC  = V2 / "07_experiments_v2/scripts"
PL  = V2 / "07_experiments_v2/gcp_cloud_payload"

print("=== [1] 09_docker_5engines_parity/configs/* ===")
if CFG.exists():
    for fp in sorted(CFG.glob("*")):
        if fp.is_file():
            print(f"--- {fp.name} ---")
            print(fp.read_text("utf-8", errors="replace").strip())

print("\n=== [2] gcp_v2_runner.py (first 110 lines) ===")
gvr = PL / "gcp_v2_runner.py"
if gvr.exists():
    for i, ln in enumerate(gvr.read_text("utf-8", errors="replace").splitlines()[:110], 1):
        if ln.strip():
            print(f"  L{i:03d}: {ln}")

print("\n=== [3] step_c1_3_tpch_sf1_out_of_sample.py (L190 to L340: Queries & DuckDB) ===")
c13 = (SC / "step_c1_3_tpch_sf1_out_of_sample.py").read_text("utf-8", errors="replace").splitlines()
print(f"  Total lines = {len(c13)}")
for i in range(189, min(340, len(c13))):
    if c13[i].strip():
        print(f"  L{i+1:03d}: {c13[i]}")

print("\n=== [4] step_c1_4_concurrency_5engines.py (L1 to L210: Concurrency SQL) ===")
c14 = (SC / "step_c1_4_concurrency_5engines.py").read_text("utf-8", errors="replace").splitlines()
print(f"  Total lines = {len(c14)}")
for i in range(0, min(210, len(c14))):
    if c14[i].strip():
        print(f"  L{i+1:03d}: {c14[i]}")
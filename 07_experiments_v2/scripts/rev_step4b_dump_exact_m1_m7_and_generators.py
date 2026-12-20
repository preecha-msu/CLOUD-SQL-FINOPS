#!/usr/bin/env python3
r"""
Step 4B (READ-ONLY): Prints untruncated M1..M7 SQL in step_c1_1 (L305-L485),
engine-specific TPC-H SQL in step_c1_3 (L345-L470), and _gen_scale.py / _gen_ultra_stream.py
so the Unified Warm Benchmark Worker preserves exact decimal checksum parity across all 5 engines.
"""
from pathlib import Path

V2   = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SC   = V2 / "07_experiments_v2/scripts"
LAKE = Path(r"E:\DockerWSL\finops_data_lake")

print("=== [1] UNTRUNCATED M1..M7 SQL IN step_c1_1 (L305-L485) ===")
c11 = (SC / "step_c1_1_core500k_randomized_10reps.py").read_text("utf-8", errors="replace").splitlines()
for i in range(304, min(485, len(c11))):
    if c11[i].strip():
        print(f"L{i+1:03d}: {c11[i]}")

print("\n=== [2] ENGINE-SPECIFIC TPC-H SQL IN step_c1_3 (L345-L475) ===")
c13 = (SC / "step_c1_3_tpch_sf1_out_of_sample.py").read_text("utf-8", errors="replace").splitlines()
for i in range(344, min(475, len(c13))):
    if c13[i].strip():
        print(f"L{i+1:03d}: {c13[i]}")

print("\n=== [3] _gen_scale.py (10M) & ground_truth.json (10M & 50M) ===")
for sub in ("scale_10000000/_gen_scale.py", "scale_10000000/ground_truth.json", "scale_50000000/ground_truth.json"):
    fp = LAKE / sub
    if fp.exists():
        print(f"--- {sub} ---")
        print(fp.read_text("utf-8", errors="replace").strip()[:2500])
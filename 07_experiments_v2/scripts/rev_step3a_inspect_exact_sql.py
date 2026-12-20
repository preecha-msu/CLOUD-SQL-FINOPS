from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
pb2 = (V2 / "07_experiments_v2/scripts/phaseB_step2_run_local_fair_baselines_and_forensics.py").read_text("utf-8", errors="replace").splitlines()
print("=== [PHASE B STEP 2 FAIR M4 LINES 112-225] ===")
for i in range(111, min(225, len(pb2))):
    print(f"L{i+1:03d}: {pb2[i]}")

pc100 = (V2 / "07_experiments_v2/gcp_cloud_payload/phaseC_100m_remote_worker.py").read_text("utf-8", errors="replace").splitlines()
print("\n=== [PHASE C 100M WORKER LINES 150-237] ===")
for i in range(149, len(pc100)):
    print(f"L{i+1:03d}: {pc100[i]}")
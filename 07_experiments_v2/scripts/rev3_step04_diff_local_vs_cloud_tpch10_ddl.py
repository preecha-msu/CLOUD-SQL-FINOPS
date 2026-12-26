from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"

f_loc = EXP / "scripts/task2_step2_run_verified_tpch_sf10_explain_and_codecs.py"
f_cld = EXP / "gcp_cloud_payload/rev2_cloud_controlled_worker.py"

print("=== [1/2] LOCAL SF=10 RDBMS DDL & INDEXES (task2_step2 L175..L310) ===")
if f_loc.exists():
    lines = f_loc.read_text("utf-8", errors="ignore").splitlines()
    for i in range(174, min(310, len(lines))):
        print(f"L{i+1:04d}: {lines[i]}")

print("\n=== [2/2] CLOUD REV2 SF=10 RDBMS DDL & INDEXES (rev2_cloud_controlled_worker L295..L475) ===")
if f_cld.exists():
    lines = f_cld.read_text("utf-8", errors="ignore").splitlines()
    for i in range(294, min(475, len(lines))):
        print(f"L{i+1:04d}: {lines[i]}")
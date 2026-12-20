from pathlib import Path

w = Path(r"07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py").read_text("utf-8").splitlines()
print("=== [1] WORKER L250..L315 (duck_rpc & start_engine) ===")
for i in range(250, 315):
    print(f"L{i+1:04d}: {w[i]}")

print("\n=== [2] WORKER L950..L1025 (run_warm_tier_suite exact call flow) ===")
for i in range(948, 1025):
    print(f"L{i+1:04d}: {w[i]}")

print("\n=== [3] worker L1395..L1470 (run_scalable_full_ddl_m4_ablation) ===")
for i in range(1395, 1470):
    print(f"L{i+1:04d}: {w[i]}")

p4 = Path(r"07_experiments_v2/scripts/_launch_cloud_phase4.py")
if p4.exists():
    print("\n=== [4] _launch_cloud_phase4.py ===")
    print(p4.read_text("utf-8"))
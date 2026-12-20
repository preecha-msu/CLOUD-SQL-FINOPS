from pathlib import Path

p_orch = Path(r"07_experiments_v2/scripts/rev_step5b_gce_multi_instance_orchestrator.py").read_text("utf-8").splitlines()
print("=== [1] rev_step5b L136..L287 (VM create, bootstrap, run & delete) ===")
for i in range(135, len(p_orch)):
    print(f"L{i+1:04d}: {p_orch[i]}")

p_sf10 = Path(r"07_experiments_v2/scripts/task2_step2_run_verified_tpch_sf10_explain_and_codecs.py").read_text("utf-8").splitlines()
print(f"\n=== [2] task2_step2_run_verified_tpch_sf10 ({len(p_sf10)} lines) — L1..L140 ===")
for i in range(0, min(140, len(p_sf10))):
    print(f"L{i+1:04d}: {p_sf10[i]}")
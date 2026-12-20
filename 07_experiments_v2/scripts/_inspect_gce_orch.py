from pathlib import Path

p = Path(r"07_experiments_v2/scripts/rev_step5b_gce_multi_instance_orchestrator.py")
txt = p.read_text("utf-8")
lines = txt.splitlines()
print(f"=== Orchestrator lines: {len(lines)} ===")
for i, ln in enumerate(lines[:135], 1):
    print(f"L{i:04d}: {ln}")

print("\n=== Also check TPC-H SF=10 SQL definitions in worker or baseline scripts ===")
for sp in sorted(Path("07_experiments_v2").rglob("*tpch*sf10*.py")) + sorted(Path("07_experiments_v2").rglob("*sf10*.py")):
    print(f"  SF10 script: {sp} ({sp.stat().st_size:,d} B)")
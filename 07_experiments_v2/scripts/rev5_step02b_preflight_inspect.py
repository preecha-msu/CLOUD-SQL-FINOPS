import re, subprocess
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
PAYLOAD = V2 / "07_experiments_v2/gcp_cloud_payload"
SCRIPTS = V2 / "07_experiments_v2/scripts"

w_base = PAYLOAD / "finops_unified_warm_benchmark_worker.py"
w_rev3 = PAYLOAD / "rev3_cloud_worker.py"
orch_rev3 = SCRIPTS / "rev3_step05_gce_orchestrator.py"

print("=== [1] PAYLOAD FILES & SIZES ===")
for fp in sorted(PAYLOAD.glob("*")):
    print(f"  {fp.name:<48} | {fp.stat().st_size:>9,} B")

print("\n=== [2] FUNCTIONS & ENGINE PROFILES IN finops_unified_warm_benchmark_worker.py ===")
wb_txt = w_base.read_text(encoding="utf-8", errors="replace")
for idx, ln in enumerate(wb_txt.splitlines(), 1):
    if ln.startswith(("def ", "IMGS", "PASS")) or "ENGINE_TUNED" in ln or "UNIFORM_65PCT" in ln:
        print(f"  [W L{idx:03d}] {ln[:130]}")

print("\n=== [3] FUNCTIONS & TPC-H / 100M E2E BLOCKS IN rev3_cloud_worker.py ===")
wr_txt = w_rev3.read_text(encoding="utf-8", errors="replace")
for idx, ln in enumerate(wr_txt.splitlines(), 1):
    if ln.startswith("def ") or any(k in ln for k in ("tpch_sf10", "dbgen", "TPCH_Q", "run_100m_e2e", "ENGINE_TUNED")):
        print(f"  [R3 L{idx:03d}] {ln[:130]}")

print("\n=== [4] VM CREATION & SSH/SCP PATTERN IN rev3_step05_gce_orchestrator.py ===")
or_txt = orch_rev3.read_text(encoding="utf-8", errors="replace")
for idx, ln in enumerate(or_txt.splitlines(), 1):
    if any(k in ln for k in ("instances", "create", "scp", "ssh", "delete", "360", "480", "image-family")):
        print(f"  [ORCH L{idx:03d}] {ln.strip()[:130]}")

print("\n=== [5] LIVE GCP REGIONAL QUOTA & ACTIVE RESOURCES CHECK ===")
r_inst = subprocess.run("gcloud compute instances list", shell=True, capture_output=True, text=True)
r_disk = subprocess.run("gcloud compute disks list", shell=True, capture_output=True, text=True)
print("  Active instances :", r_inst.stdout.strip() or r_inst.stderr.strip())
print("  Active disks     :", r_disk.stdout.strip() or r_disk.stderr.strip())
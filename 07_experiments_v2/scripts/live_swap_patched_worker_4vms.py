import subprocess, tempfile
from pathlib import Path

V2         = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
WORKER_P   = V2 / "07_experiments_v2/gcp_cloud_payload/phaseC_remote_vm_worker.py"
SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]
PRJ        = "cascade-sql-v4-msu-2026"

# Verify local patched file has chmod & OOM guards before uploading
txt = WORKER_P.read_text("utf-8")
assert "os.chmod(db_sub, 0o777)" in txt, "Missing chmod guard in local worker"
assert "--max_memory_usage=11000000000" in txt, "Missing ClickHouse memory guard"
assert "ORDER BY acct_id;" in txt, "Missing DuckDB spill-safe ordering"

TARGETS = [
    ("N2D_ZB", "finops-c-n2d-zb", "asia-southeast1-b"),
    ("N2D_ZC", "finops-c-n2d-zc", "asia-southeast1-c"),
    ("N2_ZB",  "finops-c-n2-zb",  "asia-southeast1-b"),
    ("E2_ZB",  "finops-c-e2-zb",  "asia-southeast1-b"),
]

# Helper script executed on each VM:
# - Overwrites /tmp/phaseC_worker.py
# - Checks if job_bench.sh is already active (using [p]haseC_worker.py regex trick so pgrep never matches itself!)
# - If job_bench.sh is still NOT running (VM is still in job_boot.sh), nothing else is needed!
# - If job_bench.sh just started, it cleanly restarts phaseC_worker.py inside the existing job session?
#   Wait: if job_bench.sh runs `python3 /tmp/phaseC_worker.py`, killing python3 under `set -e` would exit job_bench.sh!
#   Instead, check exact state first and patch `/tmp/job_bench.sh` or `/tmp/phaseC_worker.py` safely!
probe_sh = """#!/usr/bin/env bash
cp /tmp/phaseC_worker_patched.py /tmp/phaseC_worker.py
chmod 755 /tmp/phaseC_worker.py
chmod -R 777 /mnt/pdssd /tmp/finops_gce_results 2>/dev/null || true
chmod -R 777 /mnt/nvme 2>/dev/null || true

BOOT_PID=$(pgrep -f '[j]ob_boot.sh' || true)
BENCH_PID=$(pgrep -f '[p]haseC_worker.py' || true)
echo "STATE|BOOT_PID=${BOOT_PID}|BENCH_PID=${BENCH_PID}"
if [ -n "$BENCH_PID" ]; then
  ps -fp "$BENCH_PID" || true
fi
"""

with tempfile.TemporaryDirectory() as td:
    pr_p = Path(td) / "probe_patch.sh"
    pr_p.write_text(probe_sh, encoding="utf-8", newline="\n")

    for tag, vm, zone in TARGETS:
        r1 = subprocess.run(GCLOUD_INV + ["compute", "scp", str(WORKER_P), f"{vm}:/tmp/phaseC_worker_patched.py", f"--zone={zone}", f"--project={PRJ}", "--quiet"], capture_output=True, text=True)
        r2 = subprocess.run(GCLOUD_INV + ["compute", "scp", str(pr_p), f"{vm}:/tmp/probe_patch.sh", f"--zone={zone}", f"--project={PRJ}", "--quiet"], capture_output=True, text=True)
        r3 = subprocess.run(GCLOUD_INV + ["compute", "ssh", vm, f"--zone={zone}", f"--project={PRJ}", "--quiet", "--command=sudo bash /tmp/probe_patch.sh"], capture_output=True, text=True)
        print(f"[{tag} ({vm})] scp={r1.returncode} | {r3.stdout.strip() or r3.stderr.strip()}")
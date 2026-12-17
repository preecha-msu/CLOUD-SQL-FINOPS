import subprocess, tempfile
from pathlib import Path

SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]
PRJ        = "cascade-sql-v4-msu-2026"

TARGETS = [
    ("N2D_ZB", "finops-c-n2d-zb", "asia-southeast1-b"),
    ("N2D_ZC", "finops-c-n2d-zc", "asia-southeast1-c"),
    ("N2_ZB",  "finops-c-n2-zb",  "asia-southeast1-b"),
    ("E2_ZB",  "finops-c-e2-zb",  "asia-southeast1-b"),
]

# Background runtime guardian:
# 1) Keeps /mnt/pdssd/db_work/* chmod 0777 every 0.5s so container UIDs (postgres/mysql/clickhouse) write cleanly.
# 2) Whenever e2e_clickhouse container boots, injects a ClickHouse users.d XML cap (max_memory_usage=11GB, external group_by/sort=6GB)
#    inside the running container so ClickHouse respects the 16 GiB cgroup even without CLI flags!
# 3) Prints current latest progress lines from /tmp/gce_job_bench.log so we can verify live health.
guard_sh = r"""#!/usr/bin/env bash
set -euo pipefail

cat << 'EOF' > /tmp/finops_runtime_guardian.sh
#!/usr/bin/env bash
CH_PATCHED=""
while pgrep -f '[p]haseC_worker.py' >/dev/null 2>&1; do
  chmod 0777 /mnt/pdssd/db_work /mnt/pdssd/db_work/* /tmp/finops_gce_results 2>/dev/null || true
  if [ -d /mnt/nvme/stage ]; then
    chmod 0777 /mnt/nvme/stage 2>/dev/null || true
  fi
  if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'e2e_clickhouse'; then
    CID=$(docker inspect --format '{{.Id}}' e2e_clickhouse 2>/dev/null || true)
    if [ -n "$CID" ] && [ "$CID" != "$CH_PATCHED" ]; then
      docker exec e2e_clickhouse bash -c 'cat << "XML" > /etc/clickhouse-server/users.d/finops_cgroup_cap.xml
<clickhouse>
  <profiles>
    <default>
      <max_memory_usage>11000000000</max_memory_usage>
      <max_bytes_before_external_group_by>6000000000</max_bytes_before_external_group_by>
      <max_bytes_before_external_sort>6000000000</max_bytes_before_external_sort>
    </default>
  </profiles>
</clickhouse>
XML' 2>/dev/null && CH_PATCHED="$CID" || true
    fi
  fi
  sleep 0.5
done
EOF

chmod +x /tmp/finops_runtime_guardian.sh
pkill -f '[f]inops_runtime_guardian.sh' 2>/dev/null || true
nohup /tmp/finops_runtime_guardian.sh >/tmp/guardian.log 2>&1 &
sleep 0.3
echo "GUARDIAN_PID=$(pgrep -f '[f]inops_runtime_guardian.sh' || echo NONE)"
echo "--- LATEST BENCH LOG ---"
tail -n 6 /tmp/gce_job_bench.log 2>/dev/null || tail -n 6 /tmp/job_bench*.log 2>/dev/null || ls -la /tmp/finops_gce_results
"""

with tempfile.TemporaryDirectory() as td:
    gp = Path(td) / "install_guard.sh"
    gp.write_text(guard_sh, encoding="utf-8", newline="\n")
    for tag, vm, zone in TARGETS:
        subprocess.run(GCLOUD_INV + ["compute", "scp", str(gp), f"{vm}:/tmp/install_guard.sh", f"--zone={zone}", f"--project={PRJ}", "--quiet"], check=False)
        r = subprocess.run(GCLOUD_INV + ["compute", "ssh", vm, f"--zone={zone}", f"--project={PRJ}", "--quiet", "--command=sudo bash /tmp/install_guard.sh"], capture_output=True, text=True)
        print(f"=== [{tag} ({vm})] ===")
        print(r.stdout.strip() or r.stderr.strip())
import base64, datetime, gzip, hashlib, pathlib, subprocess, sys, time

V2         = pathlib.Path(__file__).resolve().parents[2]
PAY_DIR    = V2 / "07_experiments_v2/gcp_cloud_payload"
SCRIPTS    = V2 / "07_experiments_v2/scripts"
RUNNER_PY  = PAY_DIR / "gcp_v2_runner.py"
RESTART_SH = PAY_DIR / "fast_restart_runner.sh"
WATCH_PY   = SCRIPTS / "watch_gcp_v2_cloud.py"

raw_bytes = RUNNER_PY.read_bytes()
assert len(raw_bytes.splitlines()) == 808, f"Unexpected line count: {len(raw_bytes.splitlines())}"
sha_full  = hashlib.sha256(raw_bytes).hexdigest()
gz_b64    = base64.b64encode(gzip.compress(raw_bytes, compresslevel=9)).decode("ascii")
stamp_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()

boot_script = f"""#!/usr/bin/env bash
# DEPLOY_UTC={stamp_utc} SHA256={sha_full[:16]}
set -e
export FINOPS_BUCKET="cascade-sql-v4-msu-2026-finops-v2-lake"
exec > /var/log/finops_v2_fast_restart.log 2>&1

shutdown -c || true
shutdown -h +360 "FINOPS-V2 6h maximum billing cap" &

mkdir -p /mnt/gcs_lake /mnt/bench/stage /mnt/bench/results /mnt/bench/duck_tmp
mountpoint -q /mnt/gcs_lake || gcsfuse --implicit-dirs -o allow_other "${{FINOPS_BUCKET}}" /mnt/gcs_lake
systemctl start docker || true

pkill -f gcp_v2_runner.py || true
echo '{gz_b64}' | base64 -d | gunzip > /root/gcp_v2_runner.py
echo "{sha_full}  /root/gcp_v2_runner.py" | sha256sum -c -
nohup /opt/finops_venv/bin/python /root/gcp_v2_runner.py > /var/log/finops_v2_runner.out 2>&1 &
"""
RESTART_SH.write_text(boot_script, encoding="utf-8", newline="\n")
print(f"=== [1/3] Compressed startup-script from ~74 KB down to {len(boot_script)/1024:.1f} KB (SHA-256={sha_full[:16]}) ===", flush=True)

subprocess.run(["gcloud.cmd", "storage", "rm", "gs://cascade-sql-v4-msu-2026-finops-v2-lake/live/status.json"],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

print("=== [2/3] Updating GCE Metadata (with Transient-500 Retry) & Resetting VM ===", flush=True)
for attempt in range(1, 5):
    res = subprocess.run([
        "gcloud.cmd", "compute", "instances", "add-metadata", "finops-v2-n2-std-8",
        "--project=cascade-sql-v4-msu-2026", "--zone=asia-southeast1-b",
        f"--metadata-from-file=startup-script={RESTART_SH}"
    ])
    if res.returncode == 0:
        break
    print(f"  [RETRY {attempt}/4] GCE API transient error, retrying in {attempt * 4}s...", flush=True)
    time.sleep(attempt * 4)
else:
    raise RuntimeError("GCE add-metadata failed after 4 attempts")

subprocess.run([
    "gcloud.cmd", "compute", "instances", "reset", "finops-v2-n2-std-8",
    "--project=cascade-sql-v4-msu-2026", "--zone=asia-southeast1-b", "--quiet"
], check=True)

print("  [OK] Metadata updated & VM reset! Waiting 25s for reboot...", flush=True)
time.sleep(25)

print("\n=== [3/3] Monitoring Live Cloud Campaign From 380/636 -> 636/636 ===", flush=True)
subprocess.run([sys.executable, str(WATCH_PY)])
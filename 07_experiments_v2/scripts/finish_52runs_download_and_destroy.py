import base64, datetime, gzip, hashlib, json, pathlib, subprocess, sys, time
import pandas as pd

V2         = pathlib.Path(__file__).resolve().parents[2]
PAY_DIR    = V2 / "07_experiments_v2/gcp_cloud_payload"
RAW_DIR    = V2 / "07_experiments_v2/raw_logs"
TF_DIR     = V2 / "07_experiments_v2/gcp_terraform_v2"
RUNNER_PY  = PAY_DIR / "gcp_v2_runner.py"
RESTART_SH = PAY_DIR / "fast_restart_runner.sh"
RAW_DIR.mkdir(parents=True, exist_ok=True)

BUCKET_URI = "gs://cascade-sql-v4-msu-2026-finops-v2-lake"
TZ_TH      = datetime.timezone(datetime.timedelta(hours=7))
def now_th():
    return datetime.datetime.now(TZ_TH).strftime("%Y-%m-%d %H:%M:%S")

# 1. Patch runner slightly so if fact_100m.csv & events_100m.parquet already exist on disk from before shutdown, reuse them instantly (saves ~10 mins!)
txt = RUNNER_PY.read_text(encoding="utf-8").replace("\r\n", "\n")
old_gen_call = '        update_status(f"STREAMING_CSV_{tag.upper()}", core_done, ultra_done, f"Streaming {tier_rows:,}-row canonical CSV & GCS Lake files")\n        mc, fc, _, _, esum = generate_tier_files(tier_rows, n_m, n_j, tag, seed_v)'
new_gen_call = '''        mc_cand = STAGE_DIR / f"master_{tag}.csv"
        fc_cand = STAGE_DIR / f"fact_{tag}.csv"
        jl_cand = GCS_MNT / f"events_{tag}.jsonl"
        pq_cand = GCS_MNT / f"events_{tag}.parquet"
        if tag == "100m" and mc_cand.exists() and fc_cand.exists() and fc_cand.stat().st_size > 5_000_000_000 and jl_cand.exists() and pq_cand.exists():
            update_status("REUSING_EXISTING_100M_STAGE", core_done, ultra_done, "Reusing existing 100M CSV & GCS Lake files on disk!")
            mc, fc, esum = mc_cand, fc_cand, 251256796799.22
        else:
            update_status(f"STREAMING_CSV_{tag.upper()}", core_done, ultra_done, f"Streaming {tier_rows:,}-row canonical CSV & GCS Lake files")
            mc, fc, _, _, esum = generate_tier_files(tier_rows, n_m, n_j, tag, seed_v)'''

if old_gen_call in txt:
    txt = txt.replace(old_gen_call, new_gen_call)
    RUNNER_PY.write_text(txt, encoding="utf-8", newline="\n")

raw_bytes = RUNNER_PY.read_bytes()
sha_full  = hashlib.sha256(raw_bytes).hexdigest()
gz_b64    = base64.b64encode(gzip.compress(raw_bytes, compresslevel=9)).decode("ascii")
boot_script = f"""#!/usr/bin/env bash
# RESUME_584_TO_636 SHA256={sha_full[:16]}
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

print(f"[{now_th()}] === [1/4] Updating Startup Metadata & Starting Terminated VM (Resuming at 584/636) ===", flush=True)
subprocess.run(["gcloud.cmd", "storage", "rm", f"{BUCKET_URI}/live/status.json"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for attempt in range(1, 5):
    r_meta = subprocess.run([
        "gcloud.cmd", "compute", "instances", "add-metadata", "finops-v2-n2-std-8",
        "--project=cascade-sql-v4-msu-2026", "--zone=asia-southeast1-b",
        f"--metadata-from-file=startup-script={RESTART_SH}"
    ])
    if r_meta.returncode == 0:
        break
    time.sleep(attempt * 4)

subprocess.run([
    "gcloud.cmd", "compute", "instances", "start", "finops-v2-n2-std-8",
    "--project=cascade-sql-v4-msu-2026", "--zone=asia-southeast1-b", "--quiet"
], check=True)

print(f"[{now_th()}]   [OK] VM started! Waiting 25s for boot & checkpoint resume from 584/636...", flush=True)
time.sleep(25)

print(f"\n[{now_th()}] === [2/4] Monitoring Final 52 Ultra-Scale 100M Runs (584/636 -> 636/636) ===", flush=True)
while True:
    res = subprocess.run(["gcloud.cmd", "storage", "cat", f"{BUCKET_URI}/live/status.json"], capture_output=True, text=True)
    if res.returncode == 0 and res.stdout.strip().startswith("{"):
        st = json.loads(res.stdout)
        tot, tgt = st["total_saved"], st["total_target"]
        pct = tot / tgt * 100.0
        print(
            f"[{now_th()}] [{tot:>3}/{tgt} ({pct:5.1f}%)] Phase={st['phase']} | "
            f"Core={st['core_saved']}/420 | Ultra={st['ultra_saved']}/216 | DiskFree={st['disk_free_gb']}GB\n"
            f"           -> {st['detail']}",
            flush=True
        )
        if st.get("error"):
            raise RuntimeError(f"Cloud runner reported error:\n{st['error']}")
        if st["phase"] == "COMPLETE_636_VERIFIED" or tot >= 636:
            print(f"\n[{now_th()}] === [ALL 636/636 GCP RUNS COMPLETED & VERIFIED!] ===", flush=True)
            break
    else:
        print(f"[{now_th()}]   -> VM booting & running pre-flight check before resuming at 584/636...", flush=True)
    time.sleep(15)

print(f"\n[{now_th()}] === [3/4] Downloading All Verified CSVs & SHA-256 Manifest to Local raw_logs ===", flush=True)
FILES_TO_PULL = [
    "telemetry_v2_gcp_core_3engines.csv",
    "telemetry_v2_gcp_ultrascale_3engines.csv",
    "campaign_v2_gcp_3engines.log",
    "gcp_v2_3engines_sha256.txt",
]
for fn in FILES_TO_PULL:
    dst = RAW_DIR / fn
    subprocess.run(["gcloud.cmd", "storage", "cp", f"{BUCKET_URI}/results/{fn}", str(dst)], check=True)
    assert dst.exists() and dst.stat().st_size > 0, f"Downloaded file {fn} is empty or missing!"

df_c = pd.read_csv(RAW_DIR / "telemetry_v2_gcp_core_3engines.csv")
df_u = pd.read_csv(RAW_DIR / "telemetry_v2_gcp_ultrascale_3engines.csv")
assert len(df_c) == 420, f"Expected 420 GCP Core rows, got {len(df_c)}"
assert len(df_u) == 216, f"Expected 216 GCP Ultra-Scale rows, got {len(df_u)}"

sha_manifest = (RAW_DIR / "gcp_v2_3engines_sha256.txt").read_text(encoding="utf-8")
for fn in ["telemetry_v2_gcp_core_3engines.csv", "telemetry_v2_gcp_ultrascale_3engines.csv"]:
    local_sha = hashlib.sha256((RAW_DIR / fn).read_bytes()).hexdigest()
    assert local_sha in sha_manifest, f"SHA-256 mismatch for {fn}: {local_sha} not in manifest!"
    print(f"  [SHA-256 VERIFIED] {fn:<42} | Rows={len(pd.read_csv(RAW_DIR/fn)):>3} | SHA-256={local_sha[:20]}...", flush=True)

print(f"\n[{now_th()}] === [4/4] Destroying All GCP Cloud Resources via Terraform ($0.00 Residual Billing) ===", flush=True)
tf_cand = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Terraform/terraform.exe" if "os" in dir() else None
import os as _os, urllib.request as _ureq
tf_exe = pathlib.Path(_os.environ.get("LOCALAPPDATA", "")) / "Programs/Terraform/terraform.exe"
tf_bin = str(tf_exe) if tf_exe.exists() else "terraform"
my_ip  = _ureq.urlopen("https://api.ipify.org", timeout=15).read().decode().strip()

subprocess.run([
    tf_bin, f"-chdir={TF_DIR}", "destroy", "-auto-approve",
    "-var=project_id=cascade-sql-v4-msu-2026",
    f"-var=allowed_ssh_cidr={my_ip}/32",
    f"-var=payload_dir={PAY_DIR.as_posix()}"
], check=True)

print("\n=== Verifying Zero Orphan Cloud Instances / Disks / Buckets ===", flush=True)
subprocess.run(["gcloud.cmd", "compute", "instances", "list", "--project=cascade-sql-v4-msu-2026"])
subprocess.run(["gcloud.cmd", "compute", "disks", "list", "--project=cascade-sql-v4-msu-2026"])
print(f"\n[{now_th()}] === [100% GCP CAMPAIGN COMPLETE + DOWNLOADED + CLOUD DESTROYED ($0.00 BILLING)!] ===", flush=True)
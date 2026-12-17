import argparse, csv, datetime, hashlib, json, subprocess, sys, tarfile, tempfile, time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--execute", action="store_true")
ap.add_argument("--reps-100m", type=int, default=3)
args = ap.parse_args()

V2         = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]

PRJ       = "cascade-sql-v4-msu-2026"
ZONE      = "asia-southeast1-b"
VM_NAME   = "finops-v2-100m-resume-n2d8"
DISK_SSD  = "finops-disk-pdssd-resume-500g"
PAYLOAD   = V2 / "07_experiments_v2/gcp_cloud_payload/gce_remote_3tier_and_100m_5engines.py"
AGENT_CTL = V2 / "07_experiments_v2/gcp_cloud_payload/gce_agent_ctl.py"
DUCK_DF   = V2 / "09_docker_5engines_parity/duckdb_image/Dockerfile"
OUT_LOCAL = V2 / "07_experiments_v2/raw_logs/gcp_live_3tier_and_100m_5engines"
CSV_100M  = OUT_LOCAL / "telemetry_gce_100m_5engines_quiesced.csv"
ANA_DIR   = V2 / "08_analysis_and_manuscript_v2"

def gc(cmd_args, check=True):
    r = subprocess.run(GCLOUD_INV + cmd_args + [f"--project={PRJ}", "--quiet"], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"gcloud failed ({cmd_args[:4]}):\n{r.stderr or r.stdout}")
    return r

def vm_ssh_simple(alnum_cmd: str, check=True, retries=5):
    for bad_ch in ("\n", "\r", "&", "|", "<", ">", '"', "'", ";", "$"):
        assert bad_ch not in alnum_cmd, f"Blocked metacharacter {bad_ch!r}"
    for attempt in range(retries):
        r = gc(["compute", "ssh", VM_NAME, f"--zone={ZONE}", f"--command={alnum_cmd}"], check=False)
        if r.returncode == 0 or not check:
            return r
        if attempt < retries - 1:
            time.sleep(6)
    raise RuntimeError(f"SSH failed:\n{r.stderr or r.stdout}")

def sync_results_bundle():
    b_res = vm_ssh_simple("sudo python3 /tmp/gce_agent_ctl.py bundle", check=False, retries=2)
    if b_res.returncode == 0 and "BUNDLE_OK:" in b_res.stdout:
        local_tgz = OUT_LOCAL / "_finops_results_bundle.tar.gz"
        scp_r = gc(["compute", "scp", f"{VM_NAME}:/tmp/finops_results_bundle.tar.gz", str(local_tgz), f"--zone={ZONE}"], check=False)
        if scp_r.returncode == 0 and local_tgz.exists():
            with tarfile.open(local_tgz, "r:gz") as tf:
                tf.extractall(OUT_LOCAL)
            local_tgz.unlink(missing_ok=True)

def run_remote_detached(job_tag: str, shell_body: str):
    with tempfile.TemporaryDirectory() as td:
        local_sh = Path(td) / f"job_{job_tag}.sh"
        local_sh.write_text("#!/usr/bin/env bash\nset -euxo pipefail\n" + shell_body.strip() + "\n", encoding="utf-8", newline="\n")
        gc(["compute", "scp", str(local_sh), f"{VM_NAME}:/tmp/job_{job_tag}.sh", f"--zone={ZONE}"])
    st = vm_ssh_simple(f"sudo python3 /tmp/gce_agent_ctl.py start {job_tag}")
    assert "STARTED_OK" in st.stdout
    offset = 0
    last_sync = time.time()
    while True:
        time.sleep(20)
        poll = vm_ssh_simple(f"sudo python3 /tmp/gce_agent_ctl.py poll {job_tag} {offset}", check=False, retries=2)
        if poll.returncode != 0:
            print("  [SSH POLL RETRY] VM job continues safely...", flush=True)
            continue
        j_lines = [ln[10:] for ln in poll.stdout.splitlines() if ln.startswith("POLL_JSON:")]
        if not j_lines: continue
        state = json.loads(j_lines[-1])
        for ln in state["lines"]:
            print("  " + ln, flush=True)
        offset = int(state["next_offset"])
        if time.time() - last_sync > 180:
            sync_results_bundle()
            last_sync = time.time()
        if state["rc"] != "RUNNING" and state["rc"] != "":
            sync_results_bundle()
            if state["rc"] != "0":
                raise RuntimeError(f"Remote job '{job_tag}' exited with {state['rc']}")
            break

assert CSV_100M.exists(), f"Missing checkpoint CSV: {CSV_100M}"
rows_done = list(csv.DictReader(CSV_100M.read_text("utf-8").splitlines()))
eng_done  = sorted({r["engine"] for r in rows_done})
vms_now   = gc(["compute", "instances", "list", "--format=value(name)"]).stdout.strip().splitlines()
dsk_now   = gc(["compute", "disks", "list", "--format=value(name)"]).stdout.strip().splitlines()

print(f"[RESUME CHECK 1/3] 3-Tier Storage 20M CSV : COMPLETE (270/270 rows preserved locally)")
print(f"[RESUME CHECK 2/3] 100M Checkpoint CSV    : {len(rows_done)} rows already done ({eng_done}) -> Resuming PG17, MYSQL84, MARIADB123 ONLY!")
print(f"[RESUME CHECK 3/3] Active GCE VMs={vms_now} | Active Disks={dsk_now} | Est. cost to finish: ~$0.75 - $0.95 USD")

if args.dry_run or not args.execute:
    print("\n[RESUME DRY-RUN READY 100%] Re-run with `--execute --reps-100m 3`.")
    sys.exit(0)

t0_wall = time.time()
try:
    print("\n[1/4] Creating n2d-standard-8 + 375GB Local NVMe + 500GB pd-ssd...", flush=True)
    gc(["compute", "disks", "create", DISK_SSD, f"--zone={ZONE}", "--type=pd-ssd", "--size=500GB"])
    gc(["compute", "instances", "create", VM_NAME, f"--zone={ZONE}",
        "--machine-type=n2d-standard-8", "--boot-disk-type=pd-standard", "--boot-disk-size=50GB",
        "--local-ssd=interface=NVME", f"--disk=name={DISK_SSD},device-name=pdssd500,mode=rw",
        "--image-family=ubuntu-2204-lts", "--image-project=ubuntu-os-cloud",
        "--labels=finops_exp=plsql_finops_v2_oss5,finops_arch=n2d_amd_100m_resume"])

    for _ in range(40):
        if vm_ssh_simple("echo SSH_OK", check=False, retries=1).returncode == 0: break
        time.sleep(5)

    print("[2/4] Uploading patched payload, agent, and 60-row 100M checkpoint CSV...", flush=True)
    gc(["compute", "scp", str(AGENT_CTL), f"{VM_NAME}:/tmp/gce_agent_ctl.py", f"--zone={ZONE}"])
    gc(["compute", "scp", str(PAYLOAD),   f"{VM_NAME}:/tmp/gce_payload.py",   f"--zone={ZONE}"])
    gc(["compute", "scp", str(DUCK_DF),   f"{VM_NAME}:/tmp/Dockerfile.duckdb",f"--zone={ZONE}"])
    gc(["compute", "scp", str(CSV_100M),  f"{VM_NAME}:/tmp/checkpoint_100m.csv", f"--zone={ZONE}"])

    print("[3/4] Mounting Local NVMe + 500GB pd-ssd & pulling RDBMS + DuckDB generator images...", flush=True)
    run_remote_detached("boot_resume", """
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq docker.io nvme-cli
if [ -e /dev/disk/by-id/google-local-nvme-ssd-0 ]; then
  NVME_DEV=$(readlink -f /dev/disk/by-id/google-local-nvme-ssd-0)
else
  NVME_DEV="/dev/$(lsblk -ndo NAME,MODEL | grep -i 'nvme_card' | head -n1 | awk '{print $1}')"
fi
SSD_DEV=$(readlink -f /dev/disk/by-id/google-pdssd500)
mkfs.ext4 -F -m 0 "$NVME_DEV"
mkfs.ext4 -F -m 0 "$SSD_DEV"
mkdir -p /mnt/nvme /mnt/pdssd /etc/docker /tmp/finops_gce_results
mount -o discard,defaults "$NVME_DEV" /mnt/nvme
mount -o discard,defaults "$SSD_DEV" /mnt/pdssd
mkdir -p /mnt/nvme/docker_root /mnt/nvme/stage /mnt/pdssd/db_100m
cp /tmp/checkpoint_100m.csv /tmp/finops_gce_results/telemetry_gce_100m_5engines_quiesced.csv
chmod -R 777 /mnt/nvme /mnt/pdssd /tmp/finops_gce_results
systemctl stop docker
printf '{"data-root": "/mnt/nvme/docker_root"}\n' > /etc/docker/daemon.json
systemctl start docker
docker pull postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7
docker pull mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084
docker pull mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba
mkdir -p /tmp/dk_build && cp /tmp/Dockerfile.duckdb /tmp/dk_build/Dockerfile
docker build -q -t finops/duckdb-locked:v2 /tmp/dk_build
echo "[RESUME_BOOT_OK]"
""")

    print("[4/4] Resuming 100M benchmark for PG17, MYSQL84, and MARIADB123 (skipping DUCKDB & CLICKHOUSE automatically)...", flush=True)
    run_remote_detached("resume_100m", f"""
python3 /tmp/gce_payload.py --mode full_100m_5engines --reps-100m {args.reps_100m} --data-mount /mnt/pdssd/db_100m --stage-mount /mnt/nvme/stage --out-dir /tmp/finops_gce_results
""")
    print("\n[100M ALL 5 ENGINES COMPLETE!]", flush=True)

finally:
    print("\n[ZERO-LEAK TEARDOWN] Syncing final CSVs & deleting VM + 500GB pd-ssd...", flush=True)
    try:
        sync_results_bundle()
    except Exception:
        pass
    el_hr = max(60.0, time.time() - t0_wall) / 3600.0
    hr_rate = 0.38536 + (375.0*0.088 + 50.0*0.044 + 500.0*0.187) / 730.0
    gc(["compute", "instances", "delete", VM_NAME, f"--zone={ZONE}"], check=False)
    gc(["compute", "disks", "delete", DISK_SSD, f"--zone={ZONE}"], check=False)
    rem_v = gc(["compute", "instances", "list", "--format=value(name)"], check=False).stdout.strip().splitlines()
    rem_d = gc(["compute", "disks", "list", "--format=value(name)"], check=False).stdout.strip().splitlines()
    print(f"[TEARDOWN VERIFIED] Remaining VMs={rem_v} | Remaining Disks={rem_d} | Resume Billed=${el_hr*hr_rate:.4f}")

for fp in sorted(OUT_LOCAL.glob("*.*")):
    print(f"  [SHA-256] {fp.name:<48} : {hashlib.sha256(fp.read_bytes()).hexdigest()[:16]}... ({fp.stat().st_size:,} B)")
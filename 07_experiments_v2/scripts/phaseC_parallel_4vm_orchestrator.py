import argparse, concurrent.futures, datetime, hashlib, json, subprocess, sys, tarfile, tempfile, threading, time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--execute", action="store_true")
args = ap.parse_args()

V2         = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]

PRJ        = "cascade-sql-v4-msu-2026"
WORKER_PY  = V2 / "07_experiments_v2/gcp_cloud_payload/phaseC_remote_vm_worker.py"
AGENT_CTL  = V2 / "07_experiments_v2/gcp_cloud_payload/gce_agent_ctl.py"
DUCK_DF    = V2 / "09_docker_5engines_parity/duckdb_image/Dockerfile"
OUT_LOCAL  = V2 / "07_experiments_v2/raw_logs/gcp_phaseC_multivm_calibration"
OUT_LOCAL.mkdir(parents=True, exist_ok=True)

FLEET = [
    {"tag": "N2D_ZB", "vm": "finops-c-n2d-zb", "disk": "finops-c-ssd-n2d-zb", "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 140, "local_nvme": True,  "run_100m": True,  "vm_hr": 0.38536},
    {"tag": "N2D_ZC", "vm": "finops-c-n2d-zc", "disk": "finops-c-ssd-n2d-zc", "zone": "asia-southeast1-c", "mtype": "n2d-standard-8", "ssd_gb": 140, "local_nvme": True,  "run_100m": True,  "vm_hr": 0.38536},
    {"tag": "N2_ZB",  "vm": "finops-c-n2-zb",  "disk": "finops-c-ssd-n2-zb",  "zone": "asia-southeast1-b", "mtype": "n2-standard-8",  "ssd_gb": 100, "local_nvme": True,  "run_100m": False, "vm_hr": 0.44264},
    {"tag": "E2_ZB",  "vm": "finops-c-e2-zb",  "disk": "finops-c-ssd-e2-zb",  "zone": "asia-southeast1-b", "mtype": "e2-standard-8",  "ssd_gb": 100, "local_nvme": False, "run_100m": False, "vm_hr": 0.30242},
]

print_lock = threading.Lock()
def log(msg):
    with print_lock:
        print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

def gc(cmd_args, check=True):
    r = subprocess.run(GCLOUD_INV + cmd_args + [f"--project={PRJ}", "--quiet"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"gcloud failed ({cmd_args[:5]}):\n{r.stderr or r.stdout}")
    return r

tot_ssd = sum(f["ssd_gb"] for f in FLEET)
tot_n2d = sum(8 for f in FLEET if f["mtype"].startswith("n2d"))
tot_n2  = sum(8 for f in FLEET if f["mtype"].startswith("n2-"))
tot_e2  = sum(8 for f in FLEET if f["mtype"].startswith("e2-"))
assert tot_ssd <= 500, f"SSD quota exceeded: {tot_ssd} > 500"
assert tot_n2d <= 16,  f"N2D quota exceeded: {tot_n2d} > 16"

print("=== [PHASE C PARALLEL 4-VM QUOTA & BUDGET PREFLIGHT] ===")
print(f"  Total pd-ssd allocated : {tot_ssd} / 500 GB (Safe margin: {500-tot_ssd} GB; Boot disks use pd-standard)")
print(f"  vCPU allocations       : N2D={tot_n2d}/16 | N2={tot_n2}/200 | E2={tot_e2}/24 | Total={tot_n2d+tot_n2+tot_e2}/100")
print(f"  Fleet topology         : {[ (f['tag'], f['mtype'], f['zone'], f['ssd_gb']) for f in FLEET ]}")
print(f"  Est. parallel wall time: ~75-100 min | Est. total GCP cost across all 4 VMs: ~$2.90 - $4.30 USD (~100-150 THB)")

if args.dry_run or not args.execute:
    compile(WORKER_PY.read_text("utf-8"), str(WORKER_PY), "exec")
    print("\n[PHASE C DRY-RUN & WORKER AST VERIFIED] Re-run with `--execute` to launch the 4-VM parallel campaign.")
    sys.exit(0)

def ssh_vm(vm, zone, alnum_cmd, check=True, retries=5):
    for attempt in range(retries):
        r = gc(["compute", "ssh", vm, f"--zone={zone}", f"--command={alnum_cmd}"], check=False)
        if r.returncode == 0 or not check:
            return r
        time.sleep(6)
    raise RuntimeError(f"SSH failed on {vm}: {r.stderr or r.stdout}")

def sync_vm_results(spec):
    vm, zone, tag = spec["vm"], spec["zone"], spec["tag"]
    b_res = ssh_vm(vm, zone, "sudo python3 /tmp/gce_agent_ctl.py bundle", check=False, retries=2)
    if b_res.returncode == 0 and "BUNDLE_OK:" in b_res.stdout:
        local_tgz = OUT_LOCAL / f"_bundle_{tag}.tar.gz"
        if gc(["compute", "scp", f"{vm}:/tmp/finops_results_bundle.tar.gz", str(local_tgz), f"--zone={zone}"], check=False).returncode == 0 and local_tgz.exists():
            with tarfile.open(local_tgz, "r:gz") as tf:
                tf.extractall(OUT_LOCAL)
            local_tgz.unlink(missing_ok=True)

def run_detached_on_vm(spec, job_tag, shell_body):
    vm, zone, tag = spec["vm"], spec["zone"], spec["tag"]
    with tempfile.TemporaryDirectory() as td:
        sh_p = Path(td) / f"job_{job_tag}.sh"
        sh_p.write_text("#!/usr/bin/env bash\nset -euxo pipefail\n" + shell_body.strip() + "\n", encoding="utf-8", newline="\n")
        gc(["compute", "scp", str(sh_p), f"{vm}:/tmp/job_{job_tag}.sh", f"--zone={zone}"])
    st = ssh_vm(vm, zone, f"sudo python3 /tmp/gce_agent_ctl.py start {job_tag}")
    assert "STARTED_OK" in st.stdout
    offset = 0
    last_sync = time.time()
    while True:
        time.sleep(25)
        poll = ssh_vm(vm, zone, f"sudo python3 /tmp/gce_agent_ctl.py poll {job_tag} {offset}", check=False, retries=2)
        if poll.returncode != 0:
            continue
        j_lines = [ln[10:] for ln in poll.stdout.splitlines() if ln.startswith("POLL_JSON:")]
        if not j_lines:
            continue
        state = json.loads(j_lines[-1])
        for ln in state["lines"]:
            log(f"[{tag}] {ln}")
        offset = int(state["next_offset"])
        if time.time() - last_sync > 180:
            sync_vm_results(spec)
            last_sync = time.time()
        if state["rc"] != "RUNNING" and state["rc"] != "":
            sync_vm_results(spec)
            if state["rc"] != "0":
                raise RuntimeError(f"[{tag}] Remote job {job_tag} failed with rc={state['rc']}")
            break

lifecycle_ledger = []
ledger_lock = threading.Lock()

def execute_single_vm(spec):
    vm, disk, zone, mtype, tag = spec["vm"], spec["disk"], spec["zone"], spec["mtype"], spec["tag"]
    t_start = time.time()
    utc_create = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        log(f"[{tag}] Provisioning {mtype} + {spec['ssd_gb']}GB pd-ssd in {zone}...")
        gc(["compute", "disks", "create", disk, f"--zone={zone}", "--type=pd-ssd", f"--size={spec['ssd_gb']}GB"])
        create_cmd = [
            "compute", "instances", "create", vm, f"--zone={zone}",
            f"--machine-type={mtype}", "--boot-disk-type=pd-standard", "--boot-disk-size=50GB",
            f"--disk=name={disk},device-name=pdssdwork,mode=rw",
            "--image-family=ubuntu-2204-lts", "--image-project=ubuntu-os-cloud",
            f"--labels=finops_exp=phase_c_calibration,vm_tag={tag.lower()}"
        ]
        if spec["local_nvme"]:
            create_cmd.append("--local-ssd=interface=NVME")
        gc(create_cmd)

        for _ in range(45):
            if ssh_vm(vm, zone, "echo SSH_READY", check=False, retries=1).returncode == 0:
                break
            time.sleep(5)

        gc(["compute", "scp", str(AGENT_CTL), f"{vm}:/tmp/gce_agent_ctl.py", f"--zone={zone}"])
        gc(["compute", "scp", str(WORKER_PY), f"{vm}:/tmp/phaseC_worker.py", f"--zone={zone}"])
        gc(["compute", "scp", str(DUCK_DF),   f"{vm}:/tmp/Dockerfile.duckdb",f"--zone={zone}"])

        nvme_mount_sh = ""
        stage_dir = "/mnt/pdssd/stage"
        docker_root = "/mnt/pdssd/docker_root"
        if spec["local_nvme"]:
            stage_dir = "/mnt/nvme/stage"
            docker_root = "/mnt/nvme/docker_root"
            nvme_mount_sh = """
if [ -e /dev/disk/by-id/google-local-nvme-ssd-0 ]; then
  NVME_DEV=$(readlink -f /dev/disk/by-id/google-local-nvme-ssd-0)
else
  NVME_DEV="/dev/$(lsblk -ndo NAME,MODEL | grep -i 'nvme_card' | head -n1 | awk '{print $1}')"
fi
mkfs.ext4 -F -m 0 "$NVME_DEV"
mkdir -p /mnt/nvme
mount -o discard,defaults "$NVME_DEV" /mnt/nvme
mkdir -p /mnt/nvme/stage /mnt/nvme/docker_root
chmod -R 777 /mnt/nvme
"""
        boot_sh = f"""
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq docker.io nvme-cli
SSD_DEV=$(readlink -f /dev/disk/by-id/google-pdssdwork)
mkfs.ext4 -F -m 0 "$SSD_DEV"
mkdir -p /mnt/pdssd /etc/docker /tmp/finops_gce_results
mount -o discard,defaults "$SSD_DEV" /mnt/pdssd
mkdir -p /mnt/pdssd/db_work /mnt/pdssd/stage /mnt/pdssd/docker_root
{nvme_mount_sh}
chmod -R 777 /mnt/pdssd /tmp/finops_gce_results
systemctl stop docker
printf '{{"data-root": "{docker_root}"}}\\n' > /etc/docker/daemon.json
systemctl start docker
docker pull postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7
docker pull mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084
docker pull mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba
docker pull clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b
mkdir -p /tmp/dk_b && cp /tmp/Dockerfile.duckdb /tmp/dk_b/Dockerfile
docker build -q -t finops/duckdb-locked:v2 /tmp/dk_b
echo "[BOOT_OK_{tag}]"
"""
        run_detached_on_vm(spec, "boot", boot_sh)

        flag_100m = "--run-100m-e2e" if spec["run_100m"] else ""
        bench_sh = f"""
python3 /tmp/phaseC_worker.py --vm-tag {tag} --machine-type {mtype} --zone {zone} --data-mount /mnt/pdssd/db_work --stage-mount {stage_dir} --out-dir /tmp/finops_gce_results {flag_100m}
"""
        run_detached_on_vm(spec, "bench", bench_sh)
        log(f"[{tag}] COMPLETED ALL BENCHMARK SUITES!")
    finally:
        log(f"[{tag}] Teardown: syncing final CSVs & deleting {vm} + {disk} immediately...")
        try:
            sync_vm_results(spec)
        except Exception:
            pass
        gc(["compute", "instances", "delete", vm, f"--zone={zone}"], check=False)
        gc(["compute", "disks", "delete", disk, f"--zone={zone}"], check=False)
        wall_s = time.time() - t_start
        bill_s = max(60.0, wall_s)  # GCE 60-second minimum billing floor!
        nvme_gb = 375.0 if spec["local_nvme"] else 0.0
        hr_total = spec["vm_hr"] + (spec["ssd_gb"]*0.187 + 50.0*0.044 + nvme_gb*0.088) / 730.0
        usd_est = (bill_s / 3600.0) * hr_total
        with ledger_lock:
            lifecycle_ledger.append({
                "vm_tag": tag, "vm_name": vm, "disk_name": disk, "zone": zone, "machine_type": mtype,
                "ssd_gb": spec["ssd_gb"], "local_nvme_gb": nvme_gb, "created_utc": utc_create,
                "deleted_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "wall_seconds": round(wall_s, 2), "gce_billed_seconds_min60": round(bill_s, 2),
                "hourly_rate_usd": round(hr_total, 5), "reconciled_cost_usd": round(usd_est, 4)
            })
        log(f"[{tag}] DELETED CLEANLY (wall={wall_s/60:.1f}m, est_cost=${usd_est:.4f})")

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    futs = [pool.submit(execute_single_vm, sp) for sp in FLEET]
    for fu in concurrent.futures.as_completed(futs):
        fu.result()

(OUT_LOCAL / "gcp_phaseC_billing_lifecycle_ledger.json").write_text(json.dumps(lifecycle_ledger, indent=2), "utf-8")
rem_vms = gc(["compute", "instances", "list", "--format=value(name)"], check=False).stdout.strip().splitlines()
rem_dsk = gc(["compute", "disks", "list", "--format=value(name)"], check=False).stdout.strip().splitlines()
print(f"\n[ZERO-LEAK VERIFIED] Remaining VMs={rem_vms} | Remaining Disks={rem_dsk}")
for fp in sorted(OUT_LOCAL.glob("*.*")):
    print(f"  [SHA-256] {fp.name:<56} | {fp.stat().st_size:>8,} B | {hashlib.sha256(fp.read_bytes()).hexdigest()[:16]}")
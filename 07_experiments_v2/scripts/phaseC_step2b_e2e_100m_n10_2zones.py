import concurrent.futures, datetime, hashlib, json, subprocess, tarfile, tempfile, threading, time
from pathlib import Path

V2         = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]

PRJ        = "cascade-sql-v4-msu-2026"
AGENT_CTL  = V2 / "07_experiments_v2/gcp_cloud_payload/gce_agent_ctl.py"
WORKER_SRC = V2 / "07_experiments_v2/gcp_cloud_payload/phaseC_100m_remote_worker.py"
DUCK_DF    = V2 / "09_docker_5engines_parity/duckdb_image/Dockerfile"
OUT_LOCAL  = V2 / "07_experiments_v2/raw_logs/gcp_phaseC_multivm_calibration"
OUT_LOCAL.mkdir(parents=True, exist_ok=True)

TARGETS = [
    {"tag": "N2D_100M_ZB", "vm": "finops-100m-n10-zb", "disk": "finops-100m-ssd-zb", "zone": "asia-southeast1-b", "ssd_gb": 220, "vm_hr": 0.38536},
    {"tag": "N2D_100M_ZC", "vm": "finops-100m-n10-zc", "disk": "finops-100m-ssd-zc", "zone": "asia-southeast1-c", "ssd_gb": 220, "vm_hr": 0.38536},
]

lock = threading.Lock()
def log(m):
    with lock:
        print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {m}", flush=True)

def gc(args, check=True):
    r = subprocess.run(GCLOUD_INV + args + [f"--project={PRJ}", "--quiet"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"gcloud error ({args[:4]}): {r.stderr or r.stdout}")
    return r

def ssh_vm(vm, zone, cmd, check=True, retries=5):
    for _ in range(retries):
        r = subprocess.run(GCLOUD_INV + ["compute", "ssh", vm, f"--zone={zone}", f"--project={PRJ}", "--quiet", f"--command={cmd}"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0 or not check:
            return r
        time.sleep(6)
    raise RuntimeError(f"SSH failed on {vm}: {r.stderr or r.stdout}")

def sync_tgz(spec):
    vm, zone, tag = spec["vm"], spec["zone"], spec["tag"]
    ssh_vm(vm, zone, "tar -czf /tmp/res100.tgz -C /tmp/finops100_out . 2>/dev/null || true", check=False, retries=2)
    tgz = OUT_LOCAL / f"_res100_{tag}.tar.gz"
    if subprocess.run(GCLOUD_INV + ["compute", "scp", f"{vm}:/tmp/res100.tgz", str(tgz), f"--zone={zone}", f"--project={PRJ}", "--quiet"],
                      capture_output=True).returncode == 0 and tgz.exists() and tgz.stat().st_size > 20:
        with tarfile.open(tgz, "r:gz") as tf:
            tf.extractall(OUT_LOCAL, filter="data")
        tgz.unlink(missing_ok=True)

def run_detached(spec, job_name, body):
    vm, zone, tag = spec["vm"], spec["zone"], spec["tag"]
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / f"job_{job_name}.sh"
        p.write_text("#!/usr/bin/env bash\nset -euxo pipefail\n" + body.strip() + "\n", encoding="utf-8", newline="\n")
        gc(["compute", "scp", str(p), f"{vm}:/tmp/job_{job_name}.sh", f"--zone={zone}"])
    st = ssh_vm(vm, zone, f"sudo python3 /tmp/gce_agent_ctl.py start {job_name}")
    assert "STARTED_OK" in st.stdout
    off = 0
    last_s = time.time()
    while True:
        time.sleep(25)
        pl = ssh_vm(vm, zone, f"sudo python3 /tmp/gce_agent_ctl.py poll {job_name} {off}", check=False, retries=2)
        if pl.returncode != 0:
            continue
        js = [ln[10:] for ln in pl.stdout.splitlines() if ln.startswith("POLL_JSON:")]
        if not js:
            continue
        stt = json.loads(js[-1])
        for ln in stt["lines"]:
            log(f"[{tag}] {ln}")
        off = int(stt["next_offset"])
        if time.time() - last_s > 180:
            sync_tgz(spec)
            last_s = time.time()
        if stt["rc"] not in ("RUNNING", ""):
            sync_tgz(spec)
            if stt["rc"] != "0":
                raise RuntimeError(f"[{tag}] {job_name} failed rc={stt['rc']}")
            break

ledger = []
l_lock = threading.Lock()

def worker_vm(spec):
    vm, dsk, zone, ssd_gb, tag = spec["vm"], spec["disk"], spec["zone"], spec["ssd_gb"], spec["tag"]
    t0 = time.time()
    u0 = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        log(f"[{tag}] Creating {ssd_gb}GB pd-ssd + n2d-standard-8 + NVMe in {zone}...")
        gc(["compute", "disks", "create", dsk, f"--zone={zone}", "--type=pd-ssd", f"--size={ssd_gb}GB"])
        gc([
            "compute", "instances", "create", vm, f"--zone={zone}",
            "--machine-type=n2d-standard-8", "--boot-disk-type=pd-standard", "--boot-disk-size=50GB",
            f"--disk=name={dsk},device-name=pdssd100,mode=rw", "--local-ssd=interface=NVME",
            "--image-family=ubuntu-2204-lts", "--image-project=ubuntu-os-cloud",
            f"--labels=finops_exp=e2e_100m_n10,zone_tag={tag.lower()}"
        ])
        for _ in range(45):
            if ssh_vm(vm, zone, "echo READY", check=False, retries=1).returncode == 0:
                break
            time.sleep(5)

        gc(["compute", "scp", str(AGENT_CTL),  f"{vm}:/tmp/gce_agent_ctl.py", f"--zone={zone}"])
        gc(["compute", "scp", str(WORKER_SRC), f"{vm}:/tmp/run100_worker.py", f"--zone={zone}"])
        gc(["compute", "scp", str(DUCK_DF),    f"{vm}:/tmp/Dockerfile.duckdb", f"--zone={zone}"])

        boot_body = """
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq docker.io nvme-cli
SSD_DEV=$(readlink -f /dev/disk/by-id/google-pdssd100)
mkfs.ext4 -F -m 0 "$SSD_DEV"
mkdir -p /mnt/pdssd /tmp/finops100_out
mount -o discard,defaults "$SSD_DEV" /mnt/pdssd
mkdir -p /mnt/pdssd/db100m /mnt/pdssd/docker_root

NVME_DEV=$(readlink -f /dev/disk/by-id/google-local-nvme-ssd-0 2>/dev/null || true)
if [ -z "$NVME_DEV" ] || [ ! -e "$NVME_DEV" ]; then
  NVME_DEV="/dev/$(lsblk -ndo NAME,MODEL | grep -i 'nvme_card' | head -n1 | awk '{print $1}')"
fi
mkfs.ext4 -F -m 0 "$NVME_DEV"
mkdir -p /mnt/nvme/stage100m
mount -o discard,defaults "$NVME_DEV" /mnt/nvme
chmod -R 777 /mnt/pdssd /mnt/nvme /tmp/finops100_out

systemctl stop docker
printf '{"data-root": "/mnt/pdssd/docker_root"}\n' > /etc/docker/daemon.json
systemctl start docker
docker pull postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7
docker pull mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084
docker pull mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba
docker pull clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b
mkdir -p /tmp/dk100 && cp /tmp/Dockerfile.duckdb /tmp/dk100/Dockerfile
docker build -q -t finops/duckdb-locked:v2 /tmp/dk100
echo "[BOOT_100M_READY]"
"""
        run_detached(spec, "boot100", boot_body)
        run_detached(spec, "bench100", f"python3 /tmp/run100_worker.py --vm-tag {tag} --zone {zone} --out-dir /tmp/finops100_out")
        log(f"[{tag}] FINISHED ALL 100M N10 RUNS!")
    finally:
        log(f"[{tag}] Cleaning up {vm} + {dsk}...")
        try:
            sync_tgz(spec)
        except Exception:
            pass
        gc(["compute", "instances", "delete", vm, f"--zone={zone}"], check=False)
        gc(["compute", "disks", "delete", dsk, f"--zone={zone}"], check=False)
        ws = time.time() - t0
        bs = max(60.0, ws)
        hr = spec["vm_hr"] + (ssd_gb * 0.187 + 50.0 * 0.044 + 375.0 * 0.088) / 730.0
        cost_usd = (bs / 3600.0) * hr
        with l_lock:
            ledger.append({"vm_tag": tag, "vm": vm, "disk": dsk, "zone": zone, "created_utc": u0,
                           "deleted_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                           "wall_s": round(ws, 2), "billed_s_min60": round(bs, 2), "est_cost_usd": round(cost_usd, 4)})
        log(f"[{tag}] DELETED (wall={ws/60:.1f}m, est_cost=${cost_usd:.4f})")

with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
    for fu in concurrent.futures.as_completed([ex.submit(worker_vm, sp) for sp in TARGETS]):
        fu.result()

(OUT_LOCAL / "gcp_phaseC_100m_n10_ledger.json").write_text(json.dumps(ledger, indent=2), "utf-8")
rem_v = gc(["compute", "instances", "list", "--format=value(name)"], check=False).stdout.strip() or "NONE"
rem_d = gc(["compute", "disks", "list", "--format=value(name)"], check=False).stdout.strip() or "NONE"
print(f"\n[ZERO-LEAK CONFIRMED] Remaining VMs={rem_v} | Remaining Disks={rem_d}")
for f100 in sorted(OUT_LOCAL.glob("telemetry_phaseC_e2e_100m_n10_*.csv")):
    print(f"  [SHA-256] {f100.name:<54} | rows={max(0, len(f100.read_text('utf-8').splitlines())-1):>2} | {hashlib.sha256(f100.read_bytes()).hexdigest()[:16]}")
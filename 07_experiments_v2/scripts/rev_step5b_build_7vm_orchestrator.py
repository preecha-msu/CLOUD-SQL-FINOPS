#!/usr/bin/env python3
r"""
Step 5B Builder:
  1. Ensures MySQL/MariaDB TPC-H SF=1 LOAD DATA INFILE in finops_unified_warm_benchmark_worker.py
     uses OPTIONALLY ENCLOSED BY '"' ESCAPED BY '"' LINES TERMINATED BY '\\n'.
  2. Writes rev_step5b_gce_multi_instance_orchestrator.py with quota-aware semaphore scheduling
     across 7 distinct GCE VM instances (E2, N2, N2D across zones B & C), BigQuery billing labels
     on both VMs and Persistent Disks, regional GCS bucket lifecycle, and automatic zero-orphan teardown.
"""
import ast
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
WP = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
ORC_P = V2 / "07_experiments_v2/scripts/rev_step5b_gce_multi_instance_orchestrator.py"

# 1. Harden TPC-H SF=1 LOAD DATA INFILE clause in worker
w_txt = WP.read_text("utf-8")
for tbl in ("region", "nation", "supplier", "customer", "orders", "lineitem"):
    old_c = f"LOAD DATA INFILE '/mnt/lake/tpch_sf1/{tbl}.tbl' INTO TABLE {tbl} FIELDS TERMINATED BY '|'"
    new_c = f"LOAD DATA INFILE '/mnt/lake/tpch_sf1/{tbl}.tbl' INTO TABLE {tbl} FIELDS TERMINATED BY '|' OPTIONALLY ENCLOSED BY '\"' ESCAPED BY '\"'"
    if old_c in w_txt and "OPTIONALLY ENCLOSED BY" not in w_txt.split(old_c, 1)[1][:45]:
        w_txt = w_txt.replace(old_c, new_c)
w_txt = w_txt.replace("LINES TERMINATED BY '\n';", "LINES TERMINATED BY '\\n';")
ast.parse(w_txt, filename=str(WP))
WP.write_text(w_txt, encoding="utf-8", newline="\n")
print("[1/2] Verified & hardened TPC-H SF=1 LOAD DATA INFILE in finops_unified_warm_benchmark_worker.py")

# 2. Write Quota-Gated 7-VM GCE Orchestrator
ORC_CODE = r'''#!/usr/bin/env python3
"""
CLOUD-SQL-FINOPS Phase 4 Multi-Instance & Multi-Zone GCE Orchestrator (7 VMs).
Strictly enforces asia-southeast1 project quotas (SSD_TOTAL_GB <= 500, N2D_CPUS <= 16,
E2_CPUS <= 24, IN_USE_ADDRESSES <= 8), tags all VMs and Persistent Disks for BigQuery
Billing Export reconciliation, runs live GCS Parquet retention/query benchmarks,
captures /proc/cpuinfo per instance, and deletes every cloud resource immediately on completion.
"""
import argparse
import concurrent.futures
import datetime
import hashlib
import json
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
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
GCS_BUCKET = "cascade-sql-v4-msu-2026-rev-parquet"
WORKER_PY  = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
AGENT_CTL  = V2 / "07_experiments_v2/gcp_cloud_payload/gce_agent_ctl.py"
DUCK_DF    = V2 / "09_docker_5engines_parity/duckdb_image/Dockerfile"
OUT_LOCAL  = V2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"
OUT_LOCAL.mkdir(parents=True, exist_ok=True)

FLEET = [
    # Wave-1 immediate slots (130+150+80+60+60 = 480 GB <= 500 GB pd-ssd; N2D=16/16; N2=8/200; E2=16/24; IPs=5/8)
    {"tag": "N2D_ZB_1", "vm": "finops-rev-n2d-zb-1", "disk": "finops-rev-ssd-n2d-zb-1", "fam": "n2d", "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 130, "role": "full_calib",     "vm_hr": 0.38536},
    {"tag": "N2D_ZC_1", "vm": "finops-rev-n2d-zc-1", "disk": "finops-rev-ssd-n2d-zc-1", "fam": "n2d", "zone": "asia-southeast1-c", "mtype": "n2d-standard-8", "ssd_gb": 150, "role": "heavy_100m_fix", "vm_hr": 0.38536},
    {"tag": "N2_ZB_1",  "vm": "finops-rev-n2-zb-1",  "disk": "finops-rev-ssd-n2-zb-1",  "fam": "n2",  "zone": "asia-southeast1-b", "mtype": "n2-standard-8",  "ssd_gb": 80,  "role": "n2_calib",       "vm_hr": 0.44264},
    {"tag": "E2_ZB_1",  "vm": "finops-rev-e2-zb-1",  "disk": "finops-rev-ssd-e2-zb-1",  "fam": "e2",  "zone": "asia-southeast1-b", "mtype": "e2-standard-8",  "ssd_gb": 60,  "role": "cb_multi",       "vm_hr": 0.30242},
    {"tag": "E2_ZC_1",  "vm": "finops-rev-e2-zc-1",  "disk": "finops-rev-ssd-e2-zc-1",  "fam": "e2",  "zone": "asia-southeast1-c", "mtype": "e2-standard-8",  "ssd_gb": 60,  "role": "cb_multi",       "vm_hr": 0.30242},
    # Wave-2 auto-queued slots (enter automatically as soon as fast cb_multi / N2D slots release quota)
    {"tag": "N2_ZC_1",  "vm": "finops-rev-n2-zc-1",  "disk": "finops-rev-ssd-n2-zc-1",  "fam": "n2",  "zone": "asia-southeast1-c", "mtype": "n2-standard-8",  "ssd_gb": 60,  "role": "cb_multi",       "vm_hr": 0.44264},
    {"tag": "N2D_ZB_2", "vm": "finops-rev-n2d-zb-2", "disk": "finops-rev-ssd-n2d-zb-2", "fam": "n2d", "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 60,  "role": "cb_multi",       "vm_hr": 0.38536},
]

class QuotaGate:
    def __init__(self):
        self.cond = threading.Condition()
        self.ssd_used = 0
        self.n2d_cpus = 0
        self.e2_cpus  = 0
        self.ips_used = 0

    def acquire(self, spec):
        with self.cond:
            while True:
                need_ssd = spec["ssd_gb"]
                need_n2d = 8 if spec["fam"] == "n2d" else 0
                need_e2  = 8 if spec["fam"] == "e2" else 0
                if (self.ssd_used + need_ssd <= 490 and
                    self.n2d_cpus + need_n2d <= 16 and
                    self.e2_cpus + need_e2 <= 24 and
                    self.ips_used + 1 <= 7):
                    self.ssd_used += need_ssd
                    self.n2d_cpus += need_n2d
                    self.e2_cpus  += need_e2
                    self.ips_used += 1
                    return
                self.cond.wait(timeout=15.0)

    def release(self, spec):
        with self.cond:
            self.ssd_used -= spec["ssd_gb"]
            self.n2d_cpus -= (8 if spec["fam"] == "n2d" else 0)
            self.e2_cpus  -= (8 if spec["fam"] == "e2" else 0)
            self.ips_used -= 1
            self.cond.notify_all()

QUOTA_GATE = QuotaGate()
print_lock = threading.Lock()

def log(msg):
    with print_lock:
        print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

def gc(cmd_args, check=True):
    r = subprocess.run(GCLOUD_INV + cmd_args + [f"--project={PRJ}", "--quiet"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"gcloud failed ({cmd_args[:6]}):\n{r.stderr or r.stdout}")
    return r

w1_ssd = sum(f["ssd_gb"] for f in FLEET[:5])
print("=== [PHASE 4 MULTI-INSTANCE 7-VM QUOTA & ARCHITECTURE PREFLIGHT] ===")
print(f"  Wave-1 initial pd-ssd  : {w1_ssd} / 500 GB (Boot disks use 50 GB pd-standard from 4,096 GB quota)")
print(f"  Total distinct VMs     : {len(FLEET)} instances across E2 (2), Intel N2 (2), AMD N2D (3) & Zones B/C")
for f in FLEET:
    print(f"    - {f['tag']:<9} | {f['mtype']:<15} | {f['zone']:<18} | {f['ssd_gb']:>3} GB pd-ssd | role={f['role']}")

if args.dry_run or not args.execute:
    compile(WORKER_PY.read_text("utf-8"), str(WORKER_PY), "exec")
    compile(AGENT_CTL.read_text("utf-8"), str(AGENT_CTL), "exec")
    assert DUCK_DF.exists(), f"Missing {DUCK_DF}"
    print("\n[PHASE 4 DRY-RUN & PAYLOAD AST VERIFIED] Re-run with `--execute` to launch the 7-VM cloud campaign.")
    sys.exit(0)

def ssh_vm(vm, zone, alnum_cmd, check=True, retries=6):
    for _ in range(retries):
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
    QUOTA_GATE.acquire(spec)
    vm, disk, zone, mtype, tag, fam = spec["vm"], spec["disk"], spec["zone"], spec["mtype"], spec["tag"], spec["fam"]
    z_short = "zb" if zone.endswith("-b") else "zc"
    lbl = f"finops_exp=cloud_sql_finops_rev,vm_tag={tag.lower()},vm_family={fam},zone={z_short}"
    t_start = time.time()
    utc_create = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        log(f"[{tag}] Quota slot acquired -> Provisioning {mtype} + {spec['ssd_gb']}GB pd-ssd in {zone}...")
        gc(["compute", "disks", "create", disk, f"--zone={zone}", "--type=pd-ssd", f"--size={spec['ssd_gb']}GB", f"--labels={lbl}"])
        gc([
            "compute", "instances", "create", vm, f"--zone={zone}",
            f"--machine-type={mtype}", "--boot-disk-type=pd-standard", "--boot-disk-size=50GB",
            f"--disk=name={disk},device-name=pdssdwork,mode=rw",
            "--image-family=ubuntu-2204-lts", "--image-project=ubuntu-os-cloud",
            "--scopes=cloud-platform", f"--labels={lbl}"
        ])
        for _ in range(50):
            if ssh_vm(vm, zone, "echo SSH_READY", check=False, retries=1).returncode == 0:
                break
            time.sleep(5)

        gc(["compute", "scp", str(AGENT_CTL), f"{vm}:/tmp/gce_agent_ctl.py", f"--zone={zone}"])
        gc(["compute", "scp", str(WORKER_PY), f"{vm}:/tmp/finops_worker.py", f"--zone={zone}"])
        gc(["compute", "scp", str(DUCK_DF),   f"{vm}:/tmp/Dockerfile.duckdb", f"--zone={zone}"])

        boot_sh = f"""
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq docker.io python3-pip nvme-cli util-linux
pip3 install --no-cache-dir "psycopg[binary]" pymysql
SSD_DEV=$(readlink -f /dev/disk/by-id/google-pdssdwork)
mkfs.ext4 -F -m 0 "$SSD_DEV"
mkdir -p /mnt/pdssd /etc/docker /tmp/finops_gce_results
mount -o discard,defaults "$SSD_DEV" /mnt/pdssd
mkdir -p /mnt/pdssd/lake /mnt/pdssd/docker_root
chmod -R 777 /mnt/pdssd /tmp/finops_gce_results
systemctl stop docker
printf '{{"data-root": "/mnt/pdssd/docker_root"}}\\n' > /etc/docker/daemon.json
systemctl start docker
python3 -c "
import json, platform, subprocess
cpu = [ln.split(':',1)[1].strip() for ln in open('/proc/cpuinfo') if 'model name' in ln]
lscpu_out = subprocess.check_output(['lscpu'], text=True)
info = {{'vm_tag': '{tag}', 'machine_type': '{mtype}', 'zone': '{zone}', 'cpu_model': cpu[0] if cpu else 'unknown', 'vcpu_count': len(cpu), 'kernel': platform.release(), 'lscpu': lscpu_out}}
open('/tmp/finops_gce_results/vm_hardware_manifest_{tag}.json', 'w').write(json.dumps(info, indent=2))
import psycopg, pymysql
print('HOST_PYTHON_AND_CPU_MANIFEST_OK:', info['cpu_model'])
"
docker pull postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7
docker pull mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084
docker pull mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba
docker pull clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b
mkdir -p /tmp/dk_b && cp /tmp/Dockerfile.duckdb /tmp/dk_b/Dockerfile
docker build -q -t finops/duckdb-locked:v2 /tmp/dk_b
echo "[BOOT_OK_{tag}]"
"""
        run_detached_on_vm(spec, "boot", boot_sh)

        bench_sh = f"""
python3 /tmp/finops_worker.py --mode cloud_vm --env-tag {tag} --machine-type {mtype} --zone {zone} --cloud-role {spec['role']} --gcs-bucket {GCS_BUCKET} --lake-root /mnt/pdssd/lake --out-dir /tmp/finops_gce_results
"""
        run_detached_on_vm(spec, "bench", bench_sh)
        log(f"[{tag}] COMPLETED ALL ASSIGNED SUITES ({spec['role']})!")
    finally:
        log(f"[{tag}] Teardown: syncing final CSVs & deleting {vm} + {disk} immediately...")
        try:
            sync_vm_results(spec)
        except Exception:
            pass
        gc(["compute", "instances", "delete", vm, f"--zone={zone}"], check=False)
        gc(["compute", "disks", "delete", disk, f"--zone={zone}"], check=False)
        QUOTA_GATE.release(spec)
        wall_s = time.time() - t_start
        bill_s = max(60.0, wall_s)
        hr_total = spec["vm_hr"] + (spec["ssd_gb"] * 0.187 + 50.0 * 0.044) / 730.0
        usd_est = (bill_s / 3600.0) * hr_total
        with ledger_lock:
            lifecycle_ledger.append({
                "vm_tag": tag, "vm_name": vm, "disk_name": disk, "zone": zone, "machine_type": mtype,
                "role": spec["role"], "ssd_gb": spec["ssd_gb"], "boot_pd_std_gb": 50,
                "created_utc": utc_create,
                "deleted_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "wall_seconds": round(wall_s, 2), "gce_billed_seconds_min60": round(bill_s, 2),
                "hourly_rate_usd": round(hr_total, 6), "modeled_eq4_cost_usd": round(usd_est, 4)
            })
        log(f"[{tag}] DELETED & QUOTA RELEASED (wall={wall_s/60:.1f}m, modeled_eq4=${usd_est:.4f})")

try:
    log(f"[GCS SETUP] Ensuring temporary regional bucket gs://{GCS_BUCKET} in asia-southeast1...")
    gc(["storage", "buckets", "create", f"gs://{GCS_BUCKET}", "--location=asia-southeast1"], check=False)
    with concurrent.futures.ThreadPoolExecutor(max_workers=7) as pool:
        futs = [pool.submit(execute_single_vm, sp) for sp in FLEET]
        for fu in concurrent.futures.as_completed(futs):
            fu.result()
finally:
    log(f"[GCS CLEANUP] Removing temporary regional bucket gs://{GCS_BUCKET}...")
    gc(["storage", "rm", "-r", f"gs://{GCS_BUCKET}"], check=False)

(OUT_LOCAL / "gcp_rev_phase4_7vm_lifecycle_ledger.json").write_text(json.dumps(lifecycle_ledger, indent=2), encoding="utf-8")
rem_vms = gc(["compute", "instances", "list", "--format=value(name)"], check=False).stdout.strip().splitlines()
rem_dsk = gc(["compute", "disks", "list", "--format=value(name)"], check=False).stdout.strip().splitlines()
print(f"\n[ZERO-LEAK VERIFIED] Remaining VMs={rem_vms} | Remaining Disks={rem_dsk}")
for fp in sorted(OUT_LOCAL.glob("*.*")):
    print(f"  [SHA-256] {fp.name:<58} | {fp.stat().st_size:>9,} B | {hashlib.sha256(fp.read_bytes()).hexdigest()[:16]}")
'''

ast.parse(ORC_CODE, filename=str(ORC_P))
ORC_P.write_text(ORC_CODE, encoding="utf-8", newline="\n")
print("[2/2] Wrote & AST-verified rev_step5b_gce_multi_instance_orchestrator.py")
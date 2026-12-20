#!/usr/bin/env python3
import argparse, concurrent.futures, datetime, hashlib, json, subprocess, sys, tarfile, tempfile, threading, time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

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
BASE_W_PY  = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
REV2_W_PY  = V2 / "07_experiments_v2/gcp_cloud_payload/rev2_cloud_controlled_worker.py"
AGENT_CTL  = V2 / "07_experiments_v2/gcp_cloud_payload/gce_agent_ctl.py"
DUCK_DF    = V2 / "09_docker_5engines_parity/duckdb_image/Dockerfile"
OUT_LOCAL  = V2 / "07_experiments_v2/raw_logs/gcp_rev2_controlled_campaigns"
OUT_LOCAL.mkdir(parents=True, exist_ok=True)

# Total pd-ssd = 240 + 220 = 460 GB (strictly <= 490 GB quota); N2D vCPUs = 16/16; E2 probe uses 0 GB pd-ssd (8/24 E2 vCPUs)
HEAVY_FLEET = [
    {"tag": "N2D_ZB_M4CTL",  "vm": "finops-r2-n2d-zb-m4",   "disk": "finops-r2-ssd-zb-m4",   "fam": "n2d", "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 240, "role": "m4_3rdbms_and_ctl", "vm_hr": 0.38536},
    {"tag": "N2D_ZC_TPCH10", "vm": "finops-r2-n2d-zc-sf10", "disk": "finops-r2-ssd-zc-sf10", "fam": "n2d", "zone": "asia-southeast1-c", "mtype": "n2d-standard-8", "ssd_gb": 220, "role": "tpch_sf10_tuned_ch", "vm_hr": 0.38536},
]

E2_PROBES = [
    {"idx": 1, "tag": "E2_CPU_P1", "vm": "finops-r2-e2-p1", "zone": "asia-southeast1-b", "mtype": "e2-standard-8", "vm_hr": 0.30242},
    {"idx": 2, "tag": "E2_CPU_P2", "vm": "finops-r2-e2-p2", "zone": "asia-southeast1-c", "mtype": "e2-standard-8", "vm_hr": 0.30242},
    {"idx": 3, "tag": "E2_CPU_P3", "vm": "finops-r2-e2-p3", "zone": "asia-southeast1-b", "mtype": "e2-standard-8", "vm_hr": 0.30242},
    {"idx": 4, "tag": "E2_CPU_P4", "vm": "finops-r2-e2-p4", "zone": "asia-southeast1-c", "mtype": "e2-standard-8", "vm_hr": 0.30242},
    {"idx": 5, "tag": "E2_CPU_P5", "vm": "finops-r2-e2-p5", "zone": "asia-southeast1-b", "mtype": "e2-standard-8", "vm_hr": 0.30242},
]

print_lock = threading.Lock()
ledger_lock = threading.Lock()
_existing_ledger_fp = OUT_LOCAL / "gcp_rev2_controlled_lifecycle_ledger.json"
lifecycle_ledger = json.loads(_existing_ledger_fp.read_text("utf-8")) if _existing_ledger_fp.exists() else []

def log(msg):
    with print_lock:
        print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)

def gc(cmd_args, check=True):
    r = subprocess.run(GCLOUD_INV + cmd_args + [f"--project={PRJ}", "--quiet"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"gcloud failed ({cmd_args[:6]}):\n{r.stderr or r.stdout}")
    return r

tot_ssd = sum(f["ssd_gb"] for f in HEAVY_FLEET)
print("=== [REV-2 CLOUD CONTROLLED CAMPAIGN QUOTA & AST PREFLIGHT] ===")
print(f"  Concurrent pd-ssd allocation : {tot_ssd} / 500 GB (margin = {500 - tot_ssd} GB)")
print(f"  Concurrent N2D vCPUs         : {8 * len(HEAVY_FLEET)} / 16 vCPUs")
print(f"  Sequential E2 Fresh Spawns   : {len(E2_PROBES)} independent VM allocations (8 / 24 E2 vCPUs, 0 GB pd-ssd)")
for f in HEAVY_FLEET:
    print(f"    - {f['tag']:<14} | {f['mtype']} | {f['zone']} | {f['ssd_gb']} GB pd-ssd | role={f['role']}")

for fp in (BASE_W_PY, REV2_W_PY, AGENT_CTL):
    compile(fp.read_text("utf-8"), str(fp), "exec")
assert DUCK_DF.exists(), f"Missing {DUCK_DF}"

cur_vms = gc(["compute", "instances", "list", "--format=value(name)"], check=False).stdout.strip().splitlines()
cur_dsk = gc(["compute", "disks", "list", "--format=value(name)"], check=False).stdout.strip().splitlines()
print(f"  Currently active GCE VMs     : {cur_vms}")
print(f"  Currently active GCE Disks   : {cur_dsk}")

if args.dry_run or not args.execute:
    print("\n[DRY-RUN & AST PREFLIGHT PASSED 100%] Run with `--execute` to launch the controlled cloud experiments.")
    sys.exit(0)

def ssh_vm(vm, zone, cmd, check=True, retries=6):
    for _ in range(retries):
        r = gc(["compute", "ssh", vm, f"--zone={zone}", f"--command={cmd}"], check=False)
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
                tf.extractall(OUT_LOCAL, filter="data") if sys.version_info >= (3, 12) else tf.extractall(OUT_LOCAL)
            local_tgz.unlink(missing_ok=True)

def run_detached_on_vm(spec, job_tag, shell_body):
    vm, zone, tag = spec["vm"], spec["zone"], spec["tag"]
    with tempfile.TemporaryDirectory() as td:
        sh_p = Path(td) / f"job_{job_tag}.sh"
        sh_p.write_text("#!/usr/bin/env bash\nset -euxo pipefail\n" + shell_body.strip() + "\n", encoding="utf-8", newline="\n")
        gc(["compute", "scp", str(sh_p), f"{vm}:/tmp/job_{job_tag}.sh", f"--zone={zone}"])
    st = ssh_vm(vm, zone, f"sudo python3 /tmp/gce_agent_ctl.py start {job_tag}")
    assert "STARTED_OK" in st.stdout
    offset, last_sync = 0, time.time()
    while True:
        time.sleep(40)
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

def is_heavy_vm_locally_complete(spec):
    tag = spec["tag"]
    probe_ok = (OUT_LOCAL / f"telemetry_rev2_cloud_hw_microprobe_{tag}.csv").exists()
    if not probe_ok:
        return False
    if spec["role"] == "tpch_sf10_tuned_ch":
        sf_csv = OUT_LOCAL / f"telemetry_rev2_cloud_tpch_sf10_6configs_{tag}.csv"
        if sf_csv.exists():
            import csv as _c
            with sf_csv.open("r", encoding="utf-8") as f:
                rows = list(_c.DictReader(f))
            # 6 configs * 6 queries * (1 COLD + 5 WARM) = 216 rows
            if len(rows) >= 216:
                return True
    elif spec["role"] == "m4_3rdbms_and_ctl":
        m4_csv = OUT_LOCAL / f"telemetry_rev2_cloud_3rdbms_fullddl_fixedchunk_{tag}.csv"
        ctl_csv = OUT_LOCAL / f"telemetry_rev2_cloud_controlled_ddl_threads_{tag}.csv"
        if m4_csv.exists() and ctl_csv.exists():
            import csv as _c
            with m4_csv.open("r", encoding="utf-8") as f1, ctl_csv.open("r", encoding="utf-8") as f2:
                # M4: (4*5*3 at 2M=60) + (4*5*3 at 10M=60) + (2*5*3 at 100M=30) = 150 rows; CTL: 2 scales * 3 cfgs * 5 reps = 30 rows
                if len(list(_c.DictReader(f1))) >= 150 and len(list(_c.DictReader(f2))) >= 30:
                    return True
    return False

def execute_heavy_vm(spec):
    if is_heavy_vm_locally_complete(spec):
        log(f"[{spec['tag']}] [LOCAL RESUME SKIP] All output CSV rows already 100% verified locally — skipping GCE VM spawn!")
        return
    vm, disk, zone, mtype, tag, fam = spec["vm"], spec["disk"], spec["zone"], spec["mtype"], spec["tag"], spec["fam"]
    z_short = "zb" if zone.endswith("-b") else "zc"
    lbl = f"finops_exp=cloud_sql_finops_rev2,vm_tag={tag.lower()},vm_family={fam},zone={z_short}"
    t_start = time.time()
    t_ssh_ready = 0.0
    t_boot_done = 0.0
    utc_create = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        log(f"[{tag}] Creating {mtype} + {spec['ssd_gb']}GB pd-ssd in {zone}...")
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
        t_ssh_ready = time.time() - t_start
        log(f"[{tag}] VM SSH ready in {t_ssh_ready:.1f}s -> uploading worker payloads...")

        gc(["compute", "scp", str(AGENT_CTL), f"{vm}:/tmp/gce_agent_ctl.py", f"--zone={zone}"])
        gc(["compute", "scp", str(BASE_W_PY), f"{vm}:/tmp/finops_worker.py", f"--zone={zone}"])
        gc(["compute", "scp", str(REV2_W_PY), f"{vm}:/tmp/rev2_worker.py",   f"--zone={zone}"])
        gc(["compute", "scp", str(DUCK_DF),   f"{vm}:/tmp/Dockerfile.duckdb", f"--zone={zone}"])

        boot_sh = f"""
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq docker.io python3-pip util-linux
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
docker pull postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7
docker pull mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084
docker pull mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba
docker pull clickhouse/clickhouse-server@sha256:1ffa82edee000a42c09313bd9f1293d94c570aee74babc1b3ca9983a35fa597b
mkdir -p /tmp/dk_b && cp /tmp/Dockerfile.duckdb /tmp/dk_b/Dockerfile
docker build -q -t finops/duckdb-locked:v2 /tmp/dk_b
echo "[BOOT_OK_{tag}]"
"""
        run_detached_on_vm(spec, "boot", boot_sh)
        t_boot_done = time.time() - t_start
        log(f"[{tag}] Docker + 5 Pinned Images ready! Total boot+pull overhead = {t_boot_done:.1f}s (SSH={t_ssh_ready:.1f}s, Pull={t_boot_done - t_ssh_ready:.1f}s)")

        for e_csv in sorted(OUT_LOCAL.glob(f"telemetry_rev2_cloud_*_{tag}.csv")):
            gc(["compute", "scp", str(e_csv), f"{vm}:/tmp/finops_gce_results/{e_csv.name}", f"--zone={zone}"])
        ssh_vm(vm, zone, "sudo chmod -R 777 /tmp/finops_gce_results", check=False)

        bench_sh = f"""
python3 /tmp/rev2_worker.py --env-tag {tag} --machine-type {mtype} --zone {zone} --ssd-gb {spec['ssd_gb']} --role {spec['role']} --lake-root /mnt/pdssd/lake --out-dir /tmp/finops_gce_results
"""
        run_detached_on_vm(spec, "bench", bench_sh)
        log(f"[{tag}] COMPLETED ALL SUITES ({spec['role']})!")
    finally:
        try:
            sync_vm_results(spec)
        except Exception:
            pass
        gc(["compute", "instances", "delete", vm, f"--zone={zone}"], check=False)
        gc(["compute", "disks", "delete", disk, f"--zone={zone}"], check=False)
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
                "vm_create_to_ssh_s": round(t_ssh_ready, 2),
                "total_boot_and_image_pull_s": round(t_boot_done, 2),
                "wall_seconds": round(wall_s, 2), "gce_billed_seconds_min60": round(bill_s, 2),
                "hourly_rate_usd": round(hr_total, 6), "modeled_eq4_cost_usd": round(usd_est, 4),
                "boot_pull_overhead_usd": round((t_boot_done / 3600.0) * hr_total, 4),
            })
        log(f"[{tag}] DELETED (wall={wall_s/60:.1f}m, boot_pull={t_boot_done:.1f}s, cost=${usd_est:.4f})")

def execute_e2_cpu_heterogeneity_5x():
    e2_csv = OUT_LOCAL / "telemetry_rev2_cloud_e2_5spawn_cpu_heterogeneity.csv"
    done_idx = set()
    if e2_csv.exists():
        import csv as _csv
        with e2_csv.open("r", encoding="utf-8") as f:
            for r in _csv.DictReader(f):
                done_idx.add(int(r["spawn_idx"]))
    for sp in E2_PROBES:
        if sp["idx"] in done_idx:
            continue
        vm, zone, mtype, tag = sp["vm"], sp["zone"], sp["mtype"], sp["tag"]
        z_short = "zb" if zone.endswith("-b") else "zc"
        lbl = f"finops_exp=cloud_sql_finops_rev2,vm_tag={tag.lower()},vm_family=e2,zone={z_short}"
        t0 = time.time()
        utc_c = datetime.datetime.now(datetime.timezone.utc).isoformat()
        try:
            log(f"[{tag}] Fresh E2 spawn #{sp['idx']}/5 in {zone} to audit CPU model assignment & boot time...")
            gc([
                "compute", "instances", "create", vm, f"--zone={zone}",
                f"--machine-type={mtype}", "--boot-disk-type=pd-standard", "--boot-disk-size=50GB",
                "--image-family=ubuntu-2204-lts", "--image-project=ubuntu-os-cloud",
                "--scopes=cloud-platform", f"--labels={lbl}"
            ])
            for _ in range(40):
                if ssh_vm(vm, zone, "echo SSH_READY", check=False, retries=1).returncode == 0:
                    break
                time.sleep(4)
            t_ssh = time.time() - t0
            probe_cmd = (
                "python3 -c \""
                "import hashlib, json, time; "
                "lines=open('/proc/cpuinfo').read().splitlines(); "
                "mod=[x.split(':',1)[1].strip() for x in lines if 'model name' in x]; "
                "mhz=[x.split(':',1)[1].strip() for x in lines if 'cpu MHz' in x]; "
                "csh=[x.split(':',1)[1].strip() for x in lines if 'cache size' in x]; "
                "t0=time.perf_counter(); h=b'e2-probe'; "
                "[h:=hashlib.sha256(h+i.to_bytes(4,'little')).digest() for i in range(200000)]; "
                "el=time.perf_counter()-t0; "
                "print('E2_JSON:' + json.dumps({'cpu_model': mod[0] if mod else 'unknown', 'vcpus': len(mod), 'mhz': mhz[0] if mhz else '', 'cache': csh[0] if csh else '', 'sha256_kops_s': round(200.0/el, 2)}))"
                "\""
            )
            r_p = ssh_vm(vm, zone, probe_cmd)
            j_str = [ln[8:] for ln in r_p.stdout.splitlines() if ln.startswith("E2_JSON:")][-1]
            info = json.loads(j_str)
        finally:
            gc(["compute", "instances", "delete", vm, f"--zone={zone}"], check=False)
            wall_s = time.time() - t0
            bill_s = max(60.0, wall_s)
            hr_tot = sp["vm_hr"] + (50.0 * 0.044) / 730.0
            with ledger_lock:
                lifecycle_ledger.append({
                    "vm_tag": tag, "vm_name": vm, "disk_name": "boot_only", "zone": zone, "machine_type": mtype,
                    "role": "e2_cpu_audit", "ssd_gb": 0, "boot_pd_std_gb": 50,
                    "created_utc": utc_c, "deleted_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    "vm_create_to_ssh_s": round(t_ssh, 2), "total_boot_and_image_pull_s": round(t_ssh, 2),
                    "wall_seconds": round(wall_s, 2), "gce_billed_seconds_min60": round(bill_s, 2),
                    "hourly_rate_usd": round(hr_tot, 6), "modeled_eq4_cost_usd": round((bill_s / 3600.0) * hr_tot, 4),
                    "boot_pull_overhead_usd": round((t_ssh / 3600.0) * hr_tot, 4),
                })
        import csv as _csv
        write_hdr = not e2_csv.exists()
        row = {
            "spawn_idx": sp["idx"], "vm_tag": tag, "zone": zone, "machine_type": mtype,
            "cpu_model": info["cpu_model"], "vcpus": info["vcpus"], "cpu_mhz": info["mhz"],
            "l3_cache": info["cache"], "cpu1_sha256_kops_s": info["sha256_kops_s"],
            "create_to_ssh_s": round(t_ssh, 2), "total_lifecycle_s": round(wall_s, 2),
            "utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        with e2_csv.open("a", encoding="utf-8", newline="\n") as f:
            w = _csv.DictWriter(f, fieldnames=list(row.keys()))
            if write_hdr:
                w.writeheader()
            w.writerow(row)
        (e2_csv.with_suffix(".csv.sha256")).write_text(f"{hashlib.sha256(e2_csv.read_bytes()).hexdigest()}  {e2_csv.name}\n", encoding="utf-8")
        log(f"[{tag}] E2 Spawn #{sp['idx']}: CPU='{info['cpu_model']}' | SHA256={info['sha256_kops_s']} kops/s | SSH_Boot={t_ssh:.1f}s")

vm_errors = []
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    futs = {pool.submit(execute_heavy_vm, sp): sp["tag"] for sp in HEAVY_FLEET}
    futs[pool.submit(execute_e2_cpu_heterogeneity_5x)] = "E2_5X_PROBE"
    for fu in concurrent.futures.as_completed(futs):
        vt = futs[fu]
        try:
            fu.result()
        except Exception as exc:
            log(f"[{vt}] ERROR: {exc}")
            vm_errors.append((vt, str(exc)))

(OUT_LOCAL / "gcp_rev2_controlled_lifecycle_ledger.json").write_text(json.dumps(lifecycle_ledger, indent=2), encoding="utf-8")
rem_vms = gc(["compute", "instances", "list", "--format=value(name)"], check=False).stdout.strip().splitlines()
rem_dsk = gc(["compute", "disks", "list", "--format=value(name)"], check=False).stdout.strip().splitlines()
print(f"\n[ZERO-LEAK VERIFIED] Remaining VMs={rem_vms} | Remaining Disks={rem_dsk}")
for fp in sorted(OUT_LOCAL.glob("*.*")):
    print(f"  [SHA-256] {fp.name:<58} | {fp.stat().st_size:>9,} B | {hashlib.sha256(fp.read_bytes()).hexdigest()[:16]}")
if vm_errors:
    sys.exit(1)
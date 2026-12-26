import ast
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
SCRIPTS = EXP / "scripts"

# 1. Upgrade gce_agent_ctl.py (backward-compatible custom bundle directory support)
agent_path = PAYLOAD / "gce_agent_ctl.py"
agent_code = '''#!/usr/bin/env python3
"""Zero-metacharacter remote job controller for Windows-to-GCE SSH orchestration."""
import json, os, subprocess, sys, tarfile
from pathlib import Path

cmd = sys.argv[1]

if cmd == "start":
    tag = sys.argv[2]
    sh_p  = Path(f"/tmp/job_{tag}.sh")
    log_p = Path(f"/tmp/job_{tag}.log")
    rc_p  = Path(f"/tmp/job_{tag}.rc")
    rc_p.unlink(missing_ok=True)
    log_p.unlink(missing_ok=True)
    os.chmod(sh_p, 0o755)
    subprocess.Popen(
        [sys.executable, __file__, "_exec", tag],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        close_fds=True, start_new_session=True
    )
    print("STARTED_OK")

elif cmd == "_exec":
    tag = sys.argv[2]
    sh_p  = Path(f"/tmp/job_{tag}.sh")
    log_p = Path(f"/tmp/job_{tag}.log")
    rc_p  = Path(f"/tmp/job_{tag}.rc")
    rc = 1
    try:
        with log_p.open("w", encoding="utf-8", buffering=1) as lf:
            r = subprocess.run(["bash", str(sh_p)], stdout=lf, stderr=subprocess.STDOUT, text=True)
            rc = r.returncode
    except Exception as exc:
        with log_p.open("a", encoding="utf-8") as lf:
            lf.write(f"\\n[EXEC_EXCEPTION] {exc}\\n")
        rc = 1
    tmp_rc = Path(f"/tmp/job_{tag}.rc.tmp")
    tmp_rc.write_text(str(rc), encoding="utf-8")
    tmp_rc.replace(rc_p)

elif cmd == "poll":
    tag = sys.argv[2]
    offset = int(sys.argv[3])
    log_p = Path(f"/tmp/job_{tag}.log")
    rc_p  = Path(f"/tmp/job_{tag}.rc")
    lines = log_p.read_text(encoding="utf-8", errors="replace").splitlines() if log_p.exists() else []
    rc = rc_p.read_text(encoding="utf-8").strip() if rc_p.exists() else "RUNNING"
    print("POLL_JSON:" + json.dumps({"next_offset": len(lines), "rc": rc, "lines": lines[offset:]}))

elif cmd == "bundle":
    src_dir = sys.argv[2] if len(sys.argv) > 2 else "/tmp/finops_gce_results"
    src = Path(src_dir)
    dst = Path("/tmp/finops_results_bundle.tar.gz")
    files = sorted(p for p in src.glob("*.*") if p.is_file()) if src.exists() else []
    if not files:
        print("EMPTY")
    else:
        with tarfile.open(dst, "w:gz") as tf:
            for fp in files:
                tf.add(fp, arcname=fp.name)
        print(f"BUNDLE_OK:{len(files)}")
'''
ast.parse(agent_code, filename=str(agent_path))
agent_path.write_text(agent_code, encoding="utf-8", newline="\n")
print(f"[AST OK] Updated {agent_path.relative_to(V2)} ({agent_path.stat().st_size} B)")

# 2. Rewrite rev3_step05_gce_orchestrator.py with Bundled-Python SDK + Detached gce_agent_ctl Poll/Bundle
orch_path = SCRIPTS / "rev3_step05_gce_orchestrator.py"
orch_code = r'''#!/usr/bin/env python3
import argparse, concurrent.futures, datetime, hashlib, json, subprocess, sys, tarfile, tempfile, threading, time
from pathlib import Path

V2         = Path(__file__).resolve().parents[2]
EXP        = V2 / "07_experiments_v2"
PAYLOAD    = EXP / "gcp_cloud_payload"
OUT_HOST   = EXP / "raw_logs/gcp_rev3_empirical_closure"
PROJECT    = "cascade-sql-v4-msu-2026"

SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]

AGENT_CTL  = PAYLOAD / "gce_agent_ctl.py"
WORKER_ALL = PAYLOAD / "finops_unified_warm_benchmark_worker.py"
WORKER_R3  = PAYLOAD / "rev3_cloud_worker.py"
BOOT_SH    = PAYLOAD / "rev3_remote_bootstrap.sh"

RATE_N2D_8 = 0.38536
RATE_PD_SSD_GIB_H = 0.187 / 730.0
RATE_PD_STD_GIB_H = 0.044 / 730.0
RATE_LOCAL_NVME_375G_H = (0.088 * 375.0) / 730.0

WAVES = [
    [
        {"tag": "N2D_W1A_CTL",   "vm": "finops-r3-w1a-ctl",   "disk": "finops-r3-ssd-w1a", "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 240, "local_nvme": False, "role": "w1a_ctl_tpch"},
        {"tag": "N2D_W1B_150NV", "vm": "finops-r3-w1b-150nv", "disk": "finops-r3-ssd-w1b", "zone": "asia-southeast1-c", "mtype": "n2d-standard-8", "ssd_gb": 150, "local_nvme": True,  "role": "w1b_disk150_nvme"},
    ],
    [
        {"tag": "N2D_W2_480E2E", "vm": "finops-r3-w2-480e2e", "disk": "finops-r3-ssd-w2",  "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 480, "local_nvme": False, "role": "w2_disk480_e2e"},
    ],
]

print_lock = threading.Lock()
def log(msg: str):
    with print_lock:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        print(f"[{ts}] {msg}", flush=True)

def gc(cmd_args, check=True, timeout=600):
    r = subprocess.run(
        GCLOUD_INV + cmd_args + [f"--project={PROJECT}", "--quiet"],
        capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace"
    )
    if check and r.returncode != 0:
        raise RuntimeError(f"gcloud failed ({cmd_args[:5]}):\n{(r.stderr or r.stdout)[-1200:]}")
    return r

def ssh_simple(vm: str, zone: str, alnum_cmd: str, check=True, retries=5, timeout=90):
    for bad_ch in ("\n", "\r", "&", "|", "<", ">", '"', "'", ";", "$"):
        assert bad_ch not in alnum_cmd, f"Blocked metacharacter {bad_ch!r} in SSH command: {alnum_cmd}"
    for attempt in range(retries):
        try:
            r = gc(["compute", "ssh", vm, f"--zone={zone}", f"--command={alnum_cmd}"], check=False, timeout=timeout)
            if r.returncode == 0 or not check:
                return r
        except subprocess.TimeoutExpired:
            pass
        if attempt < retries - 1:
            time.sleep(6)
    raise RuntimeError(f"SSH command failed on {vm} after {retries} attempts: {alnum_cmd}")

def sync_vm_bundle(vm: str, zone: str, tag: str):
    OUT_HOST.mkdir(parents=True, exist_ok=True)
    b_res = ssh_simple(vm, zone, "sudo python3 /tmp/gce_agent_ctl.py bundle /mnt/pd_ssd/rev3_results", check=False, retries=3)
    if b_res.returncode == 0 and "BUNDLE_OK:" in b_res.stdout:
        local_tgz = OUT_HOST / f"_bundle_{tag}.tar.gz"
        scp_r = gc(["compute", "scp", f"{vm}:/tmp/finops_results_bundle.tar.gz", str(local_tgz), f"--zone={zone}"], check=False, timeout=300)
        if scp_r.returncode == 0 and local_tgz.exists():
            with tarfile.open(local_tgz, "r:gz") as tf:
                tf.extractall(OUT_HOST)
            local_tgz.unlink(missing_ok=True)

def run_detached_job(vm: str, zone: str, tag: str, job_name: str, shell_body: str, sync_results=False):
    with tempfile.TemporaryDirectory() as td:
        local_sh = Path(td) / f"job_{job_name}.sh"
        local_sh.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + shell_body.strip() + "\n", encoding="utf-8", newline="\n")
        gc(["compute", "scp", str(local_sh), f"{vm}:/tmp/job_{job_name}.sh", f"--zone={zone}"], timeout=180)

    st = ssh_simple(vm, zone, f"sudo python3 /tmp/gce_agent_ctl.py start {job_name}", retries=5)
    assert "STARTED_OK" in st.stdout, f"[{tag}] Failed to start detached job {job_name}: {st.stdout} {st.stderr}"
    log(f"[{tag}] Detached job '{job_name}' STARTED_OK on {vm}.")

    offset = 0
    last_sync = time.time()
    consec_net_miss = 0
    while True:
        time.sleep(25)
        try:
            poll = ssh_simple(vm, zone, f"sudo python3 /tmp/gce_agent_ctl.py poll {job_name} {offset}", check=False, retries=2, timeout=60)
        except Exception:
            poll = None
        if poll is None or poll.returncode != 0:
            consec_net_miss += 1
            log(f"[{tag}] Transient SSH poll miss #{consec_net_miss} (detached job '{job_name}' continues safely on VM)...")
            continue
        consec_net_miss = 0
        j_lines = [ln[10:] for ln in poll.stdout.splitlines() if ln.startswith("POLL_JSON:")]
        if not j_lines:
            continue
        state = json.loads(j_lines[-1])
        for ln in state["lines"]:
            log(f"[{tag}] {ln}")
        offset = int(state["next_offset"])

        if sync_results and (time.time() - last_sync > 180):
            sync_vm_bundle(vm, zone, tag)
            last_sync = time.time()

        if state["rc"] != "RUNNING" and state["rc"] != "":
            if sync_results:
                sync_vm_bundle(vm, zone, tag)
            if state["rc"] != "0":
                raise RuntimeError(f"[{tag}] Detached job '{job_name}' exited with non-zero rc={state['rc']}")
            log(f"[{tag}] Detached job '{job_name}' finished with rc=0!")
            break

def fetch_server_side_audit_logs(out_json: Path):
    log("=== [AUDIT] Querying Server-Side GCP Cloud Audit Logs (compute.instances & disks insert/delete) ===")
    flt = (
        'logName:"cloudaudit.googleapis.com%2Factivity" AND '
        '(protoPayload.methodName="v1.compute.instances.insert" OR '
        'protoPayload.methodName="v1.compute.instances.delete" OR '
        'protoPayload.methodName="v1.compute.disks.insert" OR '
        'protoPayload.methodName="v1.compute.disks.delete")'
    )
    r = gc(["logging", "read", flt, "--limit=250", "--format=json"], check=False, timeout=120)
    if r.returncode == 0 and r.stdout.strip().startswith("["):
        entries = json.loads(r.stdout)
        slim = [
            {
                "timestamp": e.get("timestamp"),
                "method": e.get("protoPayload", {}).get("methodName"),
                "resource": e.get("protoPayload", {}).get("resourceName"),
                "principal": e.get("protoPayload", {}).get("authenticationInfo", {}).get("principalEmail"),
                "operation_last": e.get("operation", {}).get("last"),
            }
            for e in entries
        ]
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(slim, indent=2), encoding="utf-8")
        dg = hashlib.sha256(out_json.read_bytes()).hexdigest()
        Path(str(out_json) + ".sha256").write_text(f"{dg}  {out_json.name}\n", encoding="utf-8")
        log(f"[AUDIT OK] Archived {len(slim)} server-side Cloud Audit Log events -> {out_json.name}")

def run_vm_slot(spec: dict) -> dict:
    tag, vm, disk, zone, ssd_gb, use_nvme, role = (
        spec["tag"], spec["vm"], spec["disk"], spec["zone"], spec["ssd_gb"], spec["local_nvme"], spec["role"]
    )
    t_create0 = None
    utc_create = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        gc(["compute", "instances", "delete", vm, f"--zone={zone}"], check=False, timeout=180)
        gc(["compute", "disks", "delete", disk, f"--zone={zone}"], check=False, timeout=180)

        log(f"[{tag}] Provisioning {ssd_gb}GB pd-ssd + {spec['mtype']} (local_nvme={use_nvme}) in {zone}...")
        t_create0 = time.time()
        lbl = f"finops_exp=cloud_sql_finops_rev3,vm_tag={tag.lower()}"
        gc(["compute", "disks", "create", disk, f"--zone={zone}", "--type=pd-ssd", f"--size={ssd_gb}GB", f"--labels={lbl}"])
        inst_cmd = [
            "compute", "instances", "create", vm, f"--zone={zone}", f"--machine-type={spec['mtype']}",
            "--image-family=ubuntu-2404-lts-amd64", "--image-project=ubuntu-os-cloud",
            "--boot-disk-type=pd-standard", "--boot-disk-size=50GB",
            f"--disk=name={disk},device-name=pdssd,mode=rw,auto-delete=yes",
            f"--labels={lbl}",
        ]
        if use_nvme:
            inst_cmd.append("--local-ssd=interface=NVME")
        gc(inst_cmd)

        t_ssh = None
        for _ in range(45):
            r_s = ssh_simple(vm, zone, "echo SSH_OK", check=False, retries=1, timeout=35)
            if r_s.returncode == 0 and "SSH_OK" in r_s.stdout:
                t_ssh = time.time()
                break
            time.sleep(5)
        if t_ssh is None:
            raise RuntimeError(f"[{tag}] SSH readiness timeout")
        boot_ssh_s = round(t_ssh - t_create0, 2)
        log(f"[{tag}] SSH ready in {boot_ssh_s}s. Uploading gce_agent_ctl + workers via SCP...")

        ssh_simple(vm, zone, "mkdir -p /tmp/finops_payload", retries=4)
        gc(["compute", "scp", str(AGENT_CTL), f"{vm}:/tmp/gce_agent_ctl.py", f"--zone={zone}"], timeout=180)
        files_up = [str(BOOT_SH), str(WORKER_ALL), str(WORKER_R3)]
        vp = EXP / "VERSION_PARITY_MANIFEST.json"
        if vp.exists():
            files_up.append(str(vp))
        gc(["compute", "scp"] + files_up + [f"{vm}:/tmp/finops_payload/", f"--zone={zone}"], timeout=300)

        nv_flag = "1" if use_nvme else "0"
        run_detached_job(
            vm, zone, tag, "boot_r3",
            f"cp -f /tmp/finops_payload/* $HOME/payload/ 2>/dev/null || (mkdir -p $HOME/payload && cp -f /tmp/finops_payload/* $HOME/payload/)\n"
            f"bash /tmp/finops_payload/rev3_remote_bootstrap.sh {nv_flag}\n"
            f"cp -f /tmp/finops_payload/* $HOME/payload/\n",
            sync_results=False,
        )
        t_pull_done = time.time()

        run_detached_job(
            vm, zone, tag, "bench_r3",
            f"cd /tmp/finops_payload\n"
            f"python3 -u rev3_cloud_worker.py --role {role} --env-tag {tag} --ssd-gib {ssd_gb} "
            f"--pd-mount /mnt/pd_ssd --nvme-mount /mnt/local_nvme --out-dir /mnt/pd_ssd/rev3_results\n",
            sync_results=True,
        )

        # Also copy remote job log for complete provenance
        gc(["compute", "scp", f"{vm}:/tmp/job_bench_r3.log", str(OUT_HOST / f"rev3_worker_{tag}.log"), f"--zone={zone}"], check=False, timeout=180)
        log(f"[{tag}] ALL SUITES COMPLETE & SYNCED!")
        return {
            "vm_tag": tag, "vm_name": vm, "disk_name": disk, "zone": zone, "machine_type": spec["mtype"],
            "role": role, "ssd_gib": ssd_gb, "local_nvme_gib": 375 if use_nvme else 0, "boot_pd_std_gib": 50,
            "created_utc": utc_create, "create_to_ssh_s": boot_ssh_s,
            "boot_and_setup_s": round(t_pull_done - t_create0, 2),
            "created_epoch": t_create0, "status": "SUCCESS",
        }
    finally:
        log(f"[{tag}] Final sync & reaping VM {vm} + disk {disk}...")
        try:
            sync_vm_bundle(vm, zone, tag)
        except Exception:
            pass
        gc(["compute", "instances", "delete", vm, f"--zone={zone}"], check=False, timeout=300)
        gc(["compute", "disks", "delete", disk, f"--zone={zone}"], check=False, timeout=180)
        t_del = time.time()
        if t_create0 is not None:
            wall_s = round(t_del - t_create0, 2)
            billed_s = max(60.0, wall_s)
            hr_rate = RATE_N2D_8 + ssd_gb * RATE_PD_SSD_GIB_H + 50.0 * RATE_PD_STD_GIB_H + (RATE_LOCAL_NVME_375G_H if use_nvme else 0.0)
            log(f"[{tag}] Reaped cleanly. Lifecycle={wall_s:.1f}s | Rate=${hr_rate:.5f}/h | Cost=${billed_s/3600.0*hr_rate:.4f}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    OUT_HOST.mkdir(parents=True, exist_ok=True)
    for req_p in (AGENT_CTL, WORKER_ALL, WORKER_R3, BOOT_SH):
        assert req_p.exists(), f"Missing payload file: {req_p}"
        if req_p.suffix == ".py":
            compile(req_p.read_text("utf-8"), str(req_p), "exec")

    vms_now = gc(["compute", "instances", "list", "--format=value(name)"]).stdout.strip().splitlines()
    dsk_now = gc(["compute", "disks", "list", "--filter=name~'finops-r3'", "--format=value(name)"]).stdout.strip().splitlines()

    print("=== [REV-3 DETACHED ZERO-METACHARACTER GCE 2-WAVE PLANNER] ===", flush=True)
    print(f"  Direct Bundled-Python SDK Invoker (bypasses cmd.exe) : {BUNDLED_PY.exists() and GCLOUD_PY.exists()} ({GCLOUD_INV[0]})", flush=True)
    print(f"  Payload & Agent AST Verification                     : PASSED 100%", flush=True)
    print(f"  Active GCE VMs={vms_now} | Active Rev3 Disks={dsk_now}", flush=True)
    for wi, wave in enumerate(WAVES, 1):
        tot_ssd = sum(s["ssd_gb"] for s in wave)
        tot_vcpu = len(wave) * 8
        print(f"  Wave {wi}: VMs={len(wave)} | N2D_vCPUs={tot_vcpu}/16 | PD_SSD={tot_ssd}/500 GiB | Roles={[s['role'] for s in wave]}", flush=True)
        assert tot_ssd <= 500 and tot_vcpu <= 16

    if args.dry_run or not args.execute:
        print("\n[DRY-RUN PASSED 100% — DETACHED POLL & TAR-BUNDLE SYNC LOCKED] Re-run with --execute.", flush=True)
        return

    ledger = []
    for wi, wave in enumerate(WAVES, 1):
        log(f">>> STARTING LIVE GCE WAVE {wi}/{len(WAVES)} <<<")
        t_w0 = time.time()
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(wave)) as ex:
            futs = [ex.submit(run_vm_slot, sp) for sp in wave]
            for f in concurrent.futures.as_completed(futs):
                res = f.result()
                wall_s = round(time.time() - res["created_epoch"], 2)
                hr = RATE_N2D_8 + res["ssd_gib"] * RATE_PD_SSD_GIB_H + 50.0 * RATE_PD_STD_GIB_H + (RATE_LOCAL_NVME_375G_H if res["local_nvme_gib"] else 0.0)
                res["deleted_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
                res["wall_seconds"] = wall_s
                res["billed_seconds_min60"] = max(60.0, wall_s)
                res["hourly_rate_usd"] = round(hr, 5)
                res["lifecycle_cost_usd"] = round(max(60.0, wall_s) / 3600.0 * hr, 4)
                ledger.append(res)
        log(f">>> WAVE {wi} COMPLETE in {(time.time()-t_w0)/60.0:.1f} min <<<")

    led_p = OUT_HOST / "gcp_rev3_lifecycle_ledger.json"
    led_p.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    dg = hashlib.sha256(led_p.read_bytes()).hexdigest()
    Path(str(led_p) + ".sha256").write_text(f"{dg}  {led_p.name}\n", encoding="utf-8")
    fetch_server_side_audit_logs(OUT_HOST / "gcp_server_side_cloud_audit_logs_reconciliation.json")
    log(f"[ALL REV-3 LIVE CLOUD WAVES COMPLETE] Total Spend = ${sum(x['lifecycle_cost_usd'] for x in ledger):.4f}")

if __name__ == "__main__":
    main()
'''
ast.parse(orch_code, filename=str(orch_path))
orch_path.write_text(orch_code, encoding="utf-8", newline="\n")
print(f"[AST OK] Updated {orch_path.relative_to(V2)} ({orch_path.stat().st_size:,} B)")
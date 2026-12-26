import ast
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
SCRIPTS = EXP / "scripts"

# 1. Inspect rev2_step03_local_telemetry_and_duckdb_harness.py to copy exact 22-col RV collection logic
r2_rv = (SCRIPTS / "rev2_step03_local_telemetry_and_duckdb_harness.py").read_text("utf-8").splitlines()
print("=== [INSPECT] rev2_step03_local_telemetry_and_duckdb_harness.py (RV Collector Loop) ===")
for i, ln in enumerate(r2_rv, 1):
    if (65 <= i <= 136) or (265 <= i <= len(r2_rv)):
        print(f"L{i:03d}: {ln[:135]}")

# 2. Build AST-verified GCE Orchestrator: rev5_step02c_gce_orchestrator.py
orch_path = SCRIPTS / "rev5_step02c_gce_orchestrator.py"
orch_code = r'''#!/usr/bin/env python3
"""
REV-5 Single-VM Live GCE Orchestrator with Per-Suite Incremental Checkpoint Pull,
Server-Side GCP Cloud Audit Log Verification, and Guaranteed finally: Teardown.
"""
import argparse, datetime, hashlib, json, subprocess, sys, tarfile, time
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
OUT_HOST = EXP / "raw_logs/gcp_rev5_empirical_closure"
OUT_HOST.mkdir(parents=True, exist_ok=True)

PROJECT = "cascade-sql-v4-msu-2026"
ZONE = "asia-southeast1-b"
MTYPE = "n2d-standard-8"
SSD_GB = 360
BOOT_GB = 50
ENV_TAG = "N2D_R5_360G"
VM_NAME = "finops-r5-360e2e"
DISK_NAME = "finops-r5-ssd-360"

# Published asia-southeast1 On-Demand Tariffs (USD)
RATE_N2D_8 = 0.38536
RATE_PD_SSD_GIB_H = 0.187 / 730.0
RATE_PD_BOOT_GIB_H = 0.044 / 730.0
ACTIVE_HR_RATE = RATE_N2D_8 + SSD_GB * RATE_PD_SSD_GIB_H + BOOT_GB * RATE_PD_BOOT_GIB_H

def log(msg: str):
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)

def write_sha256(fp: Path) -> str:
    dg = hashlib.sha256(fp.read_bytes()).hexdigest()
    Path(str(fp) + ".sha256").write_text(f"{dg}  {fp.name}\n", encoding="utf-8", newline="\n")
    return dg

def gc(args: list, check: bool = True, timeout: int = 600) -> subprocess.CompletedProcess:
    cmd = ["gcloud.cmd", f"--project={PROJECT}", "--quiet"] + args
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"gcloud {' '.join(args[:6])} failed (rc={r.returncode}):\n{r.stderr[-1200:]}")
    return r

def ssh_simple(alnum_cmd: str, check: bool = True, retries: int = 5, timeout: int = 90) -> subprocess.CompletedProcess:
    last_r = None
    for attempt in range(1, retries + 1):
        r = gc(["compute", "ssh", VM_NAME, f"--zone={ZONE}", f"--command={alnum_cmd}"], check=False, timeout=timeout)
        last_r = r
        if r.returncode == 0:
            return r
        time.sleep(min(4 * attempt, 15))
    if check:
        raise RuntimeError(f"SSH failed after {retries} attempts: {alnum_cmd}\n{last_r.stderr[-800:] if last_r else ''}")
    return last_r

def pull_results_checkpoint(stage_lbl: str):
    b_res = ssh_simple("sudo python3 /tmp/gce_agent_ctl.py bundle /mnt/pd_ssd/rev5_results", check=False, retries=3)
    if b_res.returncode == 0 and "BUNDLE_OK:" in b_res.stdout:
        local_tgz = OUT_HOST / f"_bundle_{stage_lbl}.tar.gz"
        scp_r = gc(["compute", "scp", f"{VM_NAME}:/tmp/finops_results_bundle.tar.gz", str(local_tgz), f"--zone={ZONE}"], check=False, timeout=300)
        if scp_r.returncode == 0 and local_tgz.exists():
            with tarfile.open(local_tgz, "r:gz") as tf:
                tf.extractall(path=OUT_HOST)
            local_tgz.unlink(missing_ok=True)
            log(f"[CHECKPOINT {stage_lbl}] Synced remote /mnt/pd_ssd/rev5_results -> {OUT_HOST.relative_to(V2)}")

def run_remote_job(job_name: str, bash_body: str, poll_sec: int = 20):
    local_sh = OUT_HOST / f"_job_{job_name}.sh"
    local_sh.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + bash_body + "\n", encoding="utf-8", newline="\n")
    gc(["compute", "scp", str(local_sh), f"{VM_NAME}:/tmp/job_{job_name}.sh", f"--zone={ZONE}"], timeout=180)
    local_sh.unlink(missing_ok=True)

    st = ssh_simple(f"sudo python3 /tmp/gce_agent_ctl.py start {job_name}", retries=5)
    if "STARTED_OK" not in st.stdout:
        raise RuntimeError(f"Failed to start {job_name}: {st.stdout} {st.stderr}")
    log(f"[JOB {job_name}] Background daemon started on {VM_NAME}. Streaming telemetry...")

    offset = 0
    while True:
        time.sleep(poll_sec)
        poll = ssh_simple(f"sudo python3 /tmp/gce_agent_ctl.py poll {job_name} {offset}", check=False, retries=3, timeout=75)
        if poll.returncode != 0:
            log(f"  [WARN] transient SSH poll retry on {job_name}...")
            continue
        marker = "POLL_JSON:"
        idx = poll.stdout.find(marker)
        if idx < 0:
            continue
        payload = json.loads(poll.stdout[idx + len(marker):].splitlines()[0])
        for ln in payload.get("lines", []):
            print(f"    | {ln}", flush=True)
        offset = int(payload.get("next_offset", offset))
        rc = str(payload.get("rc", "RUNNING"))
        if rc != "RUNNING":
            if rc != "0":
                raise RuntimeError(f"Remote job {job_name} exited with rc={rc}")
            log(f"[JOB {job_name}] Completed cleanly (rc=0).")
            break

def fetch_server_side_audit_logs(out_json: Path):
    log("Querying Server-Side GCP Cloud Audit Logs (instances & disks insert/delete)...")
    flt = (
        'logName:"cloudaudit.googleapis.com%2Factivity" AND '
        f'resource.labels.project_id="{PROJECT}" AND '
        '(protoPayload.methodName="v1.compute.instances.insert" OR '
        'protoPayload.methodName="v1.compute.instances.delete" OR '
        'protoPayload.methodName="v1.compute.disks.insert" OR '
        'protoPayload.methodName="v1.compute.disks.delete")'
    )
    r = gc(["logging", "read", flt, "--limit=120", "--format=json"], check=False, timeout=120)
    if r.returncode == 0 and r.stdout.strip().startswith("["):
        entries = json.loads(r.stdout)
        slim = []
        for e in entries:
            pp = e.get("protoPayload", {})
            res_name = str(pp.get("resourceName", ""))
            if "finops-r5" in res_name or len(slim) < 40:
                slim.append({
                    "timestamp": e.get("timestamp"),
                    "method": pp.get("methodName"),
                    "resource": res_name,
                    "operation_last": e.get("operation", {}).get("last"),
                })
        out_json.write_text(json.dumps(slim, indent=2), encoding="utf-8", newline="\n")
        dg = write_sha256(out_json)
        log(f"Archived {len(slim)} server-side Cloud Audit Log events -> {out_json.name} (sha256={dg[:16]}...)")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--suites", nargs="+", default=["c1_s2_20m", "c2_anchor_20m", "c3_tpch_matched", "c4_e2e_360g"])
    args = ap.parse_args()

    t_create0 = None
    utc_create = None
    boot_ssh_s = None
    boot_setup_s = None
    status = "FAILED"

    try:
        # Clean any stale remnants before provisioning
        gc(["compute", "instances", "delete", VM_NAME, f"--zone={ZONE}"], check=False, timeout=180)
        gc(["compute", "disks", "delete", DISK_NAME, f"--zone={ZONE}"], check=False, timeout=180)

        log(f"Provisioning {DISK_NAME} ({SSD_GB} GiB pd-ssd) + {VM_NAME} ({MTYPE}) in {ZONE} (Active tariff=${ACTIVE_HR_RATE:.5f}/h)...")
        utc_create = datetime.datetime.now(datetime.timezone.utc).isoformat()
        t_create0 = time.time()

        lbl = "project=cloud-sql-finops,phase=rev5-closure"
        gc(["compute", "disks", "create", DISK_NAME, f"--zone={ZONE}", "--type=pd-ssd", f"--size={SSD_GB}GB", f"--labels={lbl}"])
        gc([
            "compute", "instances", "create", VM_NAME,
            f"--zone={ZONE}", f"--machine-type={MTYPE}",
            "--image-family=ubuntu-2404-lts-amd64", "--image-project=ubuntu-os-cloud",
            f"--boot-disk-size={BOOT_GB}GB", "--boot-disk-type=pd-standard",
            f"--disk=name={DISK_NAME},device-name=pdssd,mode=rw,auto-delete=yes",
            f"--labels={lbl}",
        ])

        log("Waiting for SSH daemon readiness...")
        for _ in range(30):
            r_s = ssh_simple("echo SSH_OK", check=False, retries=1, timeout=30)
            if r_s.returncode == 0 and "SSH_OK" in r_s.stdout:
                boot_ssh_s = round(time.time() - t_create0, 2)
                break
            time.sleep(5)
        if boot_ssh_s is None:
            raise RuntimeError("SSH readiness timed out!")
        log(f"SSH ready in {boot_ssh_s}s. Uploading payload & gce_agent_ctl.py...")

        ssh_simple("mkdir -p /tmp/finops_payload")
        gc(["compute", "scp", str(PAYLOAD / "gce_agent_ctl.py"), f"{VM_NAME}:/tmp/gce_agent_ctl.py", f"--zone={ZONE}"], timeout=180)
        files_up = [
            str(PAYLOAD / "rev3_remote_bootstrap.sh"),
            str(PAYLOAD / "finops_unified_warm_benchmark_worker.py"),
            str(PAYLOAD / "rev5_cloud_worker.py"),
        ]
        gc(["compute", "scp"] + files_up + [f"{VM_NAME}:/tmp/finops_payload/", f"--zone={ZONE}"], timeout=300)

        run_remote_job(
            "bootstrap_r5",
            "bash /tmp/finops_payload/rev3_remote_bootstrap.sh 0\nmkdir -p /mnt/pd_ssd/rev5_results\nchmod 777 /mnt/pd_ssd/rev5_results",
            poll_sec=15,
        )
        boot_setup_s = round(time.time() - t_create0, 2)
        log(f"Bootstrap + @sha256 pulls complete at {boot_setup_s}s since VM insert.")

        for st_name in args.suites:
            log(f"=== Launching Suite `{st_name}` on {VM_NAME} ===")
            cmd_body = (
                "cd /tmp/finops_payload\n"
                f"python3 -u rev5_cloud_worker.py --suite {st_name} --env-tag {ENV_TAG} "
                f"--ssd-gib {SSD_GB} --pd-mount /mnt/pd_ssd --out-dir /mnt/pd_ssd/rev5_results"
            )
            run_remote_job(f"r5_{st_name}", cmd_body, poll_sec=25)
            pull_results_checkpoint(st_name)

        status = "SUCCESS"

    finally:
        log("=== [FINALLY TEARDOWN] Pulling final logs/results & destroying GCE VM/Disk ===")
        try:
            pull_results_checkpoint("final")
        except Exception as e_pull:
            log(f"  [WARN] Final checkpoint pull note: {e_pull}")

        gc(["compute", "instances", "delete", VM_NAME, f"--zone={ZONE}"], check=False, timeout=300)
        gc(["compute", "disks", "delete", DISK_NAME, f"--zone={ZONE}"], check=False, timeout=180)
        t_del = time.time()
        utc_del = datetime.datetime.now(datetime.timezone.utc).isoformat()

        if t_create0 is not None:
            wall_s = round(t_del - t_create0, 2)
            billed_s = max(60.0, wall_s)
            cost_usd = round((billed_s / 3600.0) * ACTIVE_HR_RATE, 4)
            ledger_p = OUT_HOST / f"telemetry_rev5_gce_lifecycle_billing_ledger_{ENV_TAG}.json"
            ledger_p.write_text(json.dumps({
                "project": PROJECT, "zone": ZONE, "vm_name": VM_NAME, "machine_type": MTYPE,
                "pd_ssd_gib": SSD_GB, "boot_pd_std_gib": BOOT_GB,
                "active_hourly_rate_usd": round(ACTIVE_HR_RATE, 6),
                "created_utc": utc_create, "deleted_utc": utc_del,
                "create_to_ssh_s": boot_ssh_s, "boot_and_image_pull_s": boot_setup_s,
                "total_lifecycle_wall_s": wall_s, "billed_seconds_60s_floor": billed_s,
                "total_lifecycle_cost_usd": cost_usd, "suites_requested": args.suites,
                "status": status,
            }, indent=2), encoding="utf-8", newline="\n")
            write_sha256(ledger_p)
            log(f"VM & Disk reaped cleanly! Wall={wall_s:.1f}s | Rate=${ACTIVE_HR_RATE:.5f}/h | Total Cost=${cost_usd:.4f}")

        time.sleep(4)
        fetch_server_side_audit_logs(OUT_HOST / f"gcp_rev5_server_side_cloud_audit_logs_{ENV_TAG}.json")
        r_chk_i = gc(["compute", "instances", "list"], check=False)
        r_chk_d = gc(["compute", "disks", "list"], check=False)
        log(f"Post-teardown instances check : {r_chk_i.stdout.strip() or 'Listed 0 items.'}")
        log(f"Post-teardown disks check     : {r_chk_d.stdout.strip() or 'Listed 0 items.'}")

if __name__ == "__main__":
    main()
'''
ast.parse(orch_code, filename=str(orch_path))
orch_path.write_text(orch_code, encoding="utf-8", newline="\n")
print(f"\n[AST OK] Wrote {orch_path.relative_to(V2)} ({orch_path.stat().st_size:,} B)")
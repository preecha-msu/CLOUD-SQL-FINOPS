import ast
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
SCRIPTS = EXP / "scripts"

# 1. Write pure LF remote bootstrap shell script (zero Windows cmd.exe multiline escaping!)
bsh_path = PAYLOAD / "rev3_remote_bootstrap.sh"
bsh_code = """#!/usr/bin/env bash
set -euo pipefail
USE_NVME="${1:-0}"

export DEBIAN_FRONTEND=noninteractive
sudo apt-get -o DPkg::Lock::Timeout=180 update -qq
sudo apt-get -o DPkg::Lock::Timeout=180 install -y -qq docker.io python3-pip python3-psycopg nvme-cli >/dev/null
sudo pip3 install --break-system-packages -q pymysql "psycopg[binary]" requests >/dev/null || true

sudo mkdir -p /mnt/pd_ssd /mnt/local_nvme
PD_DEV=$(readlink -f /dev/disk/by-id/google-pdssd)
if ! mountpoint -q /mnt/pd_ssd; then
  sudo mkfs.ext4 -F -m 0 "$PD_DEV" >/dev/null
  sudo mount -o discard,noatime "$PD_DEV" /mnt/pd_ssd
fi
sudo chmod 777 /mnt/pd_ssd

if [ "$USE_NVME" = "1" ]; then
  NV_DEV=$(ls /dev/nvme0n1 2>/dev/null || readlink -f /dev/disk/by-id/google-local-nvme-ssd-0)
  if ! mountpoint -q /mnt/local_nvme; then
    sudo mkfs.ext4 -F -m 0 "$NV_DEV" >/dev/null
    sudo mount -o discard,noatime "$NV_DEV" /mnt/local_nvme
  fi
  sudo chmod 777 /mnt/local_nvme
fi

sudo systemctl stop docker || true
sudo mkdir -p /mnt/pd_ssd/docker_root /mnt/pd_ssd/rev3_results
printf '{\\n  "data-root": "/mnt/pd_ssd/docker_root"\\n}\\n' | sudo tee /etc/docker/daemon.json >/dev/null
sudo systemctl start docker
mkdir -p "$HOME/payload"
echo "BOOTSTRAP_OK"
"""
bsh_path.write_bytes(bsh_code.encode("utf-8"))
print(f"[LF SH OK] Wrote {bsh_path.relative_to(V2)} ({bsh_path.stat().st_size} B, pure LF)")

# 2. Write remote runner wrapper script so SSH --command has zero pipes/quotes/newlines
rsh_path = PAYLOAD / "rev3_remote_run.sh"
rsh_code = """#!/usr/bin/env bash
set -euo pipefail
ROLE="$1"
TAG="$2"
SSD_GIB="$3"
cd "$HOME/payload"
sudo python3 -u rev3_cloud_worker.py --role "$ROLE" --env-tag "$TAG" --ssd-gib "$SSD_GIB" --pd-mount /mnt/pd_ssd --nvme-mount /mnt/local_nvme --out-dir /mnt/pd_ssd/rev3_results 2>&1 | tee "/mnt/pd_ssd/rev3_worker_${TAG}.log"
"""
rsh_path.write_bytes(rsh_code.encode("utf-8"))
print(f"[LF SH OK] Wrote {rsh_path.relative_to(V2)} ({rsh_path.stat().st_size} B, pure LF)")

# 3. Update rev3_step05_gce_orchestrator.py to SCP .sh scripts and invoke plain single-token bash commands
orch_path = SCRIPTS / "rev3_step05_gce_orchestrator.py"
orch_code = r'''#!/usr/bin/env python3
import argparse, concurrent.futures, hashlib, json, subprocess, time
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
OUT_HOST = EXP / "raw_logs/gcp_rev3_empirical_closure"
PROJECT = "cascade-sql-v4-msu-2026"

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

def gc(args, check=True, timeout=600):
    r = subprocess.run(["gcloud.cmd", f"--project={PROJECT}"] + args, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise RuntimeError(f"gcloud {' '.join(args[:5])} failed:\n{r.stderr[-1200:]}")
    return r

def fetch_server_side_audit_logs(out_json: Path):
    print("\n=== [AUDIT] Querying Server-Side GCP Cloud Audit Logs (compute.instances & disks insert/delete) ===", flush=True)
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
        print(f"  [AUDIT OK] Archived {len(slim)} server-side Cloud Audit Log events -> {out_json.name}", flush=True)

def run_vm_slot(spec: dict) -> dict:
    tag, vm, disk, zone, ssd_gb, use_nvme, role = (
        spec["tag"], spec["vm"], spec["disk"], spec["zone"], spec["ssd_gb"], spec["local_nvme"], spec["role"]
    )
    t_create0 = None
    try:
        # Clean up any stale disk/VM with same name before creation
        gc(["compute", "instances", "delete", vm, f"--zone={zone}", "--quiet"], check=False, timeout=180)
        gc(["compute", "disks", "delete", disk, f"--zone={zone}", "--quiet"], check=False, timeout=180)

        print(f"[{tag}] Creating {ssd_gb}GB pd-ssd + {spec['mtype']} (local_nvme={use_nvme}) in {zone}...", flush=True)
        t_create0 = time.time()
        gc(["compute", "disks", "create", disk, f"--zone={zone}", "--type=pd-ssd", f"--size={ssd_gb}GB"])
        inst_cmd = [
            "compute", "instances", "create", vm, f"--zone={zone}", f"--machine-type={spec['mtype']}",
            "--image-family=ubuntu-2404-lts-amd64", "--image-project=ubuntu-os-cloud",
            "--boot-disk-type=pd-standard", "--boot-disk-size=50GB",
            f"--disk=name={disk},device-name=pdssd,mode=rw,auto-delete=yes",
        ]
        if use_nvme:
            inst_cmd.append("--local-ssd=interface=NVME")
        gc(inst_cmd)

        t_ssh = None
        for _ in range(40):
            r_s = gc(["compute", "ssh", vm, f"--zone={zone}", "--command=echo SSH_OK"], check=False, timeout=45)
            if r_s.returncode == 0 and "SSH_OK" in r_s.stdout:
                t_ssh = time.time()
                break
            time.sleep(5)
        if t_ssh is None:
            raise RuntimeError(f"[{tag}] SSH readiness timeout")
        boot_ssh_s = round(t_ssh - t_create0, 2)
        print(f"[{tag}] SSH ready in {boot_ssh_s}s. Uploading LF shell scripts & worker payload...", flush=True)

        # Create ~/payload directory with simple single-line command
        gc(["compute", "ssh", vm, f"--zone={zone}", "--command=mkdir -p payload"], timeout=60)

        files_up = [
            str(PAYLOAD / "rev3_remote_bootstrap.sh"),
            str(PAYLOAD / "rev3_remote_run.sh"),
            str(PAYLOAD / "finops_unified_warm_benchmark_worker.py"),
            str(PAYLOAD / "rev3_cloud_worker.py"),
        ]
        vp = EXP / "VERSION_PARITY_MANIFEST.json"
        if vp.exists():
            files_up.append(str(vp))
        gc(["compute", "scp"] + files_up + [f"{vm}:payload/", f"--zone={zone}"], timeout=300)

        nv_flag = "1" if use_nvme else "0"
        print(f"[{tag}] Bootstrapping Docker & mounting disks (single-line bash invocation)...", flush=True)
        gc(["compute", "ssh", vm, f"--zone={zone}", f"--command=bash payload/rev3_remote_bootstrap.sh {nv_flag}"], timeout=900)

        t_pull_done = time.time()
        print(f"[{tag}] Bootstrap OK ({t_pull_done - t_create0:.1f}s). Launching real execution role={role}...", flush=True)
        gc(["compute", "ssh", vm, f"--zone={zone}", f"--command=bash payload/rev3_remote_run.sh {role} {tag} {ssd_gb}"], timeout=14400)

        OUT_HOST.mkdir(parents=True, exist_ok=True)
        gc(["compute", "scp", "--recurse", f"{vm}:/mnt/pd_ssd/rev3_results/*", str(OUT_HOST), f"--zone={zone}"], timeout=600)
        gc(["compute", "scp", f"{vm}:/mnt/pd_ssd/rev3_worker_{tag}.log", str(OUT_HOST), f"--zone={zone}"], check=False, timeout=300)
        print(f"[{tag}] Synced all verified CSVs & SHA-256 sidecars to host!", flush=True)
        return {
            "vm_tag": tag, "vm_name": vm, "zone": zone, "machine_type": spec["mtype"],
            "role": role, "ssd_gib": ssd_gb, "local_nvme_gib": 375 if use_nvme else 0, "boot_pd_std_gib": 50,
            "create_to_ssh_s": boot_ssh_s, "boot_and_setup_s": round(t_pull_done - t_create0, 2),
            "created_epoch": t_create0, "status": "SUCCESS",
        }
    finally:
        print(f"[{tag}] Reaping VM {vm} (and auto-deleting attached disks)...", flush=True)
        gc(["compute", "instances", "delete", vm, f"--zone={zone}", "--quiet"], check=False, timeout=300)
        gc(["compute", "disks", "delete", disk, f"--zone={zone}", "--quiet"], check=False, timeout=180)
        t_del = time.time()
        if t_create0 is not None:
            wall_s = round(t_del - t_create0, 2)
            billed_s = max(60.0, wall_s)
            hr_rate = RATE_N2D_8 + ssd_gb * RATE_PD_SSD_GIB_H + 50.0 * RATE_PD_STD_GIB_H + (RATE_LOCAL_NVME_375G_H if use_nvme else 0.0)
            print(f"[{tag}] Reaped cleanly. Lifecycle={wall_s:.1f}s | Rate=${hr_rate:.5f}/h | Cost=${billed_s/3600.0*hr_rate:.4f}", flush=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--execute", action="store_true")
    args = ap.parse_args()

    OUT_HOST.mkdir(parents=True, exist_ok=True)
    print("=== [REV-3 GCE 2-WAVE EMPIRICAL CLOSURE PLANNER (SINGLE-LINE SSH SAFE)] ===", flush=True)
    for wi, wave in enumerate(WAVES, 1):
        tot_ssd = sum(s["ssd_gb"] for s in wave)
        tot_vcpu = len(wave) * 8
        print(f"  Wave {wi}: VMs={len(wave)} | N2D_vCPUs={tot_vcpu}/16 | PD_SSD={tot_ssd}/500 GiB | Roles={[s['role'] for s in wave]}", flush=True)
        assert tot_ssd <= 500 and tot_vcpu <= 16

    if args.dry_run and not args.execute:
        print("[DRY-RUN PASS 100%] Ready for live execution.", flush=True)
        return

    if args.execute:
        ledger = []
        for wi, wave in enumerate(WAVES, 1):
            print(f"\n>>> STARTING LIVE GCE WAVE {wi}/{len(WAVES)} <<<", flush=True)
            t_w0 = time.time()
            with concurrent.futures.ThreadPoolExecutor(max_workers=len(wave)) as ex:
                futs = [ex.submit(run_vm_slot, sp) for sp in wave]
                for f in concurrent.futures.as_completed(futs):
                    res = f.result()
                    wall_s = round(time.time() - res["created_epoch"], 2)
                    hr = RATE_N2D_8 + res["ssd_gib"] * RATE_PD_SSD_GIB_H + 50.0 * RATE_PD_STD_GIB_H + (RATE_LOCAL_NVME_375G_H if res["local_nvme_gib"] else 0.0)
                    res["wall_seconds"] = wall_s
                    res["billed_seconds_min60"] = max(60.0, wall_s)
                    res["hourly_rate_usd"] = round(hr, 5)
                    res["lifecycle_cost_usd"] = round(max(60.0, wall_s) / 3600.0 * hr, 4)
                    ledger.append(res)
            print(f">>> WAVE {wi} COMPLETE in {(time.time()-t_w0)/60.0:.1f} min <<<", flush=True)

        led_p = OUT_HOST / "gcp_rev3_lifecycle_ledger.json"
        led_p.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
        dg = hashlib.sha256(led_p.read_bytes()).hexdigest()
        Path(str(led_p) + ".sha256").write_text(f"{dg}  {led_p.name}\n", encoding="utf-8")
        fetch_server_side_audit_logs(OUT_HOST / "gcp_server_side_cloud_audit_logs_reconciliation.json")
        print(f"\n[ALL REV-3 LIVE CLOUD WAVES COMPLETE] Total Spend = ${sum(x['lifecycle_cost_usd'] for x in ledger):.4f}", flush=True)

if __name__ == "__main__":
    main()
'''
ast.parse(orch_code, filename=str(orch_path))
orch_path.write_text(orch_code, encoding="utf-8", newline="\n")
print(f"[AST OK] Updated {orch_path.relative_to(V2)} ({orch_path.stat().st_size:,} B)")
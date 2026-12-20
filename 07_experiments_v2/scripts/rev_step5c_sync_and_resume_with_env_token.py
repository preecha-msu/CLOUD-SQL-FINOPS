#!/usr/bin/env python3
"""
Syncs completed results from active GCE VMs, deletes finished finops-rev-e2-zb-1 (+ its disk),
and pushes the AST-verified worker to remaining VMs (N2_ZB_1, N2D_ZB_1, N2D_ZC_1) using
fresh token from GCLOUD_TOKEN or `gcloud auth print-access-token`.
"""
import json, os, socket, subprocess, time, urllib.request
from pathlib import Path

V2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
WP  = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
OUT = V2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"
OUT.mkdir(parents=True, exist_ok=True)
PRJ = "cascade-sql-v4-msu-2026"
GCLOUD_CMD = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"

_orig_gai = socket.getaddrinfo
socket.getaddrinfo = lambda h, p, f=0, t=0, pr=0, fl=0: _orig_gai(h, p, socket.AF_INET, t, pr, fl)

tok = os.environ.get("GCLOUD_TOKEN", "").strip()
if not tok:
    r = subprocess.run([GCLOUD_CMD, "auth", "print-access-token"], capture_output=True, text=True, timeout=20)
    if r.returncode == 0:
        tok = r.stdout.strip()
if not tok:
    raise RuntimeError("No valid token found. Run `gcloud auth login preecha.n@msu.ac.th` first.")

hdr = {"Authorization": f"Bearer {tok}"}

def api_get(path):
    with urllib.request.urlopen(urllib.request.Request(f"https://compute.googleapis.com/compute/v1/{path}", headers=hdr), timeout=15) as r:
        return json.loads(r.read().decode())

def api_delete(path):
    req = urllib.request.Request(f"https://compute.googleapis.com/compute/v1/{path}", headers=hdr, method="DELETE")
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode())

agg = api_get(f"projects/{PRJ}/aggregated/instances")
ssh_exe = r"C:\Windows\System32\OpenSSH\ssh.exe"
scp_exe = r"C:\Windows\System32\OpenSSH\scp.exe"
ssh_key = Path.home() / ".ssh/google_compute_engine"
usr = os.environ.get("USERNAME", "ACER")

def ssh_q(ip, cmd, t=25):
    return subprocess.run(
        [ssh_exe, "-4", "-i", str(ssh_key), "-o", "BatchMode=yes",
         "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=NUL",
         "-o", "ConnectTimeout=6", f"{usr}@{ip}", cmd],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=t
    )

def scp_from_vm(ip, remote_glob, dst_dir):
    subprocess.run(
        [scp_exe, "-4", "-i", str(ssh_key), "-o", "BatchMode=yes",
         "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=NUL",
         "-o", "ConnectTimeout=8", f"{usr}@{ip}:{remote_glob}", str(dst_dir)],
        capture_output=True, text=True, timeout=30
    )

def scp_to_vm(ip, local_f, remote_p):
    subprocess.run(
        [scp_exe, "-4", "-i", str(ssh_key), "-o", "BatchMode=yes",
         "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=NUL",
         "-o", "ConnectTimeout=8", str(local_f), f"{usr}@{ip}:{remote_p}"],
        check=True, capture_output=True, text=True, timeout=30
    )

print("=== [1] SYNCING & PROCESSING ACTIVE GCE VMS ===")
found_any = False
for z_key, z_val in agg.get("items", {}).items():
    zone = z_key.split("/")[-1]
    for inst in z_val.get("instances", []):
        found_any = True
        vname = inst["name"]
        ips = [ac.get("natIP") for ni in inst.get("networkInterfaces", []) for ac in ni.get("accessConfigs", []) if ac.get("natIP")]
        print(f"  VM: {vname} | zone={zone} | status={inst['status']} | IP={ips}")
        if not ips:
            continue
        ip = ips[0]
        scp_from_vm(ip, "/tmp/finops_gce_results/*", OUT)
        if vname == "finops-rev-e2-zb-1":
            print(f"    -> {vname} already finished (BENCH_RC=0). Deleting VM & disk...")
            api_delete(f"projects/{PRJ}/zones/{zone}/instances/{vname}")
            time.sleep(8)
            try:
                api_delete(f"projects/{PRJ}/zones/{zone}/disks/finops-rev-ssd-e2-zb-1")
            except Exception as e:
                print("       disk delete note:", e)
        else:
            scp_to_vm(ip, WP, "/tmp/finops_worker.py")
            role = "heavy_100m_fix" if "zc-1" in vname else ("n2_calib" if "n2-zb-1" in vname else "full_calib")
            tag  = vname.replace("finops-rev-", "").upper().replace("-", "_")
            mtype = inst["machineType"].split("/")[-1]
            res_cmd = (
                "sudo docker rm -f finops_w_active 2>/dev/null || true; "
                "sudo docker volume rm -f finops_w_vol 2>/dev/null || true; "
                "sudo rm -f /tmp/job_bench.rc; "
                f"nohup sudo python3 -u /tmp/finops_worker.py --mode cloud_vm --env-tag {tag} "
                f"--machine-type {mtype} --zone {zone} --cloud-role {role} "
                f"--gcs-bucket cascade-sql-v4-msu-2026-rev-parquet "
                f"--lake-root /mnt/pdssd/lake --out-dir /tmp/finops_gce_results "
                f"> /tmp/job_bench.log 2>&1 < /dev/null & "
                "(wait $!; echo $? > /tmp/job_bench.rc) >/dev/null 2>&1 & "
                "echo RESUMED_OK"
            )
            r_res = ssh_q(ip, res_cmd, t=25)
            print(f"    -> Resumed ({role}): {r_res.stdout.strip() or r_res.stderr.strip()[:160]}")

if not found_any:
    print("  No active GCE instances currently running.")

print("\n=== [2] LOCAL FILES IN gcp_rev_phase4_multivm_warm ===")
for fp in sorted(OUT.glob("*")):
    if fp.is_file():
        print(f"  {fp.name:<58} | {fp.stat().st_size:>9,} B")
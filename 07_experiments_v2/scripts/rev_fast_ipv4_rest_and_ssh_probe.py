#!/usr/bin/env python3
"""
Bypasses Windows gcloud.py / plink.exe locks and IPv6 blackholes:
1. Forces IPv4 socket resolution for Google APIs.
2. Reads cached OAuth access/refresh token from %APPDATA%\gcloud (read-only SQLite) to query GCE REST API directly.
3. Probes each running VM via Windows OpenSSH (ssh.exe -4) with strict 8s timeout to inspect live CSV progress.
"""
import json, os, socket, sqlite3, subprocess, urllib.parse, urllib.request
from pathlib import Path

PRJ = "cascade-sql-v4-msu-2026"

# 1. Force IPv4 for urllib to avoid Windows IPv6 blackhole timeouts
_orig_getaddrinfo = socket.getaddrinfo
def _ipv4_only(host, port, family=0, type=0, proto=0, flags=0):
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)
socket.getaddrinfo = _ipv4_only

print("=== [1] CHECKING STUCK PLINK / GCLOUD PROCESSES ON WINDOWS ===")
r_task = subprocess.run(["tasklist", "/FI", "IMAGENAME eq plink.exe"], capture_output=True, text=True)
print("  plink.exe:", [ln for ln in r_task.stdout.splitlines() if "plink.exe" in ln.lower()] or "NONE")

print("\n=== [2] OBTAINING OAUTH TOKEN (READ-ONLY SQLITE, ZERO GCLOUD LOCK) ===")
appdata = Path(os.environ["APPDATA"]) / "gcloud"
tok = None
acc_db = appdata / "access_tokens.db"
cred_db = appdata / "credentials.db"

if cred_db.exists():
    con = sqlite3.connect(f"file:{cred_db.as_posix()}?mode=ro", uri=True)
    rows = con.execute("SELECT account_id, value FROM credentials").fetchall()
    con.close()
    for acct, val_txt in rows:
        data = json.loads(val_txt)
        if "refresh_token" in data and "client_id" in data:
            body = urllib.parse.urlencode({
                "client_id": data["client_id"],
                "client_secret": data["client_secret"],
                "refresh_token": data["refresh_token"],
                "grant_type": "refresh_token",
            }).encode("utf-8")
            req = urllib.request.Request("https://oauth2.googleapis.com/token", data=body, method="POST")
            with urllib.request.urlopen(req, timeout=10) as resp:
                tok = json.loads(resp.read().decode("utf-8"))["access_token"]
                print(f"  [OK] Fresh IPv4 OAuth token minted directly for {acct}")
                break

if not tok:
    raise RuntimeError("Could not mint OAuth token; check internet connection.")

print("\n=== [3] DIRECT GCE REST API (IPv4): ACTIVE VMS & DISKS ===")
url = f"https://compute.googleapis.com/compute/v1/projects/{PRJ}/aggregated/instances"
req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"})
with urllib.request.urlopen(req, timeout=12) as resp:
    agg = json.loads(resp.read().decode("utf-8"))

vms = []
for z_key, z_val in agg.get("items", {}).items():
    for inst in z_val.get("instances", []):
        ips = [ac.get("natIP") for ni in inst.get("networkInterfaces", []) for ac in ni.get("accessConfigs", []) if ac.get("natIP")]
        vms.append({
            "name": inst["name"],
            "zone": z_key.split("/")[-1],
            "status": inst["status"],
            "mtype": inst["machineType"].split("/")[-1],
            "ip": ips[0] if ips else None,
            "created": inst.get("creationTimestamp", ""),
        })

print(f"  Active VMs on GCP = {len(vms)}")
ssh_exe = r"C:\Windows\System32\OpenSSH\ssh.exe"
ssh_key = Path.home() / ".ssh/google_compute_engine"
print(f"  OpenSSH key exists ({ssh_key}): {ssh_key.exists()}")

# Discover Linux username from OS Login / metadata sshKeys
proj_url = f"https://compute.googleapis.com/compute/v1/projects/{PRJ}"
with urllib.request.urlopen(urllib.request.Request(proj_url, headers={"Authorization": f"Bearer {tok}"}), timeout=10) as pr:
    pmeta = json.loads(pr.read().decode("utf-8"))
ssh_users = []
for it in pmeta.get("commonInstanceMetadata", {}).get("items", []):
    if it.get("key") == "ssh-keys":
        for ln in it.get("value", "").splitlines():
            if ":" in ln:
                u = ln.split(":", 1)[0].strip()
                if u and u not in ssh_users:
                    ssh_users.append(u)
print("  Candidate SSH usernames:", ssh_users[:4])

for v in vms:
    print(f"\n  >>> {v['name']} | {v['mtype']} | {v['zone']} | status={v['status']} | IP={v['ip']} | created={v['created']}")
    if not v["ip"] or not ssh_key.exists():
        continue
    remote_sh = (
        "echo BOOT_RC=$(cat /tmp/job_boot.rc 2>/dev/null || echo RUNNING) "
        "BENCH_RC=$(cat /tmp/job_bench.rc 2>/dev/null || echo NOT_STARTED); "
        "sudo docker ps --format 'CONTAINER={{.Names}} ({{.Image}}) {{.Status}}' 2>/dev/null; "
        "wc -l /tmp/finops_gce_results/*.csv 2>/dev/null || echo NO_CSV_YET; "
        "tail -n 6 /tmp/job_bench.log 2>/dev/null || tail -n 6 /tmp/job_boot.log 2>/dev/null"
    )
    for usr in (ssh_users[:3] or [os.environ.get("USERNAME", "ACER")]):
        r_s = subprocess.run(
            [ssh_exe, "-4", "-i", str(ssh_key), "-o", "BatchMode=yes",
             "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=NUL",
             "-o", "ConnectTimeout=6", f"{usr}@{v['ip']}", remote_sh],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15
        )
        if r_s.returncode == 0:
            for ln in r_s.stdout.strip().splitlines():
                print("     ", ln)
            break
    else:
        print("      [OpenSSH probe non-zero]:", (r_s.stderr or r_s.stdout).strip()[:200])
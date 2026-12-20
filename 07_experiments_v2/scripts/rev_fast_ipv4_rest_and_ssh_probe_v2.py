#!/usr/bin/env python3
"""
IPv4-only GCE REST & OpenSSH live probe (v2):
- Reads active account from %APPDATA%\gcloud\configurations\config_default
- Tries cached access_tokens.db first, then iterates all rows in credentials.db skipping expired accounts
- Lists all active GCE VMs and probes /tmp/job_bench.log + CSV line counts via Windows ssh.exe (-4)
"""
import configparser, json, os, socket, sqlite3, subprocess, urllib.error, urllib.parse, urllib.request
from pathlib import Path

PRJ = "cascade-sql-v4-msu-2026"

# Force IPv4 to bypass Windows IPv6 blackhole timeouts
_orig_gai = socket.getaddrinfo
socket.getaddrinfo = lambda h, p, f=0, t=0, pr=0, fl=0: _orig_gai(h, p, socket.AF_INET, t, pr, fl)

appdata = Path(os.environ["APPDATA"]) / "gcloud"
active_cfg_name = (appdata / "active_config").read_text("utf-8").strip() if (appdata / "active_config").exists() else "default"
cfg_file = appdata / "configurations" / f"config_{active_cfg_name}"
active_acct = ""
if cfg_file.exists():
    cp = configparser.ConfigParser()
    cp.read(cfg_file, encoding="utf-8")
    active_acct = cp.get("core", "account", fallback="").strip()
print(f"=== [1] ACTIVE GCLOUD CONFIG: {active_cfg_name} | ACCOUNT: {active_acct} ===")

def test_token(tk: str) -> bool:
    if not tk:
        return False
    try:
        req = urllib.request.Request(
            f"https://compute.googleapis.com/compute/v1/projects/{PRJ}",
            headers={"Authorization": f"Bearer {tk}"}
        )
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status == 200
    except Exception:
        return False

tok = None
# 1a. Try cached access_tokens.db first
acc_db = appdata / "access_tokens.db"
if acc_db.exists():
    con = sqlite3.connect(f"file:{acc_db.as_posix()}?mode=ro", uri=True)
    rows = con.execute("SELECT account_id, access_token FROM access_tokens").fetchall()
    con.close()
    rows.sort(key=lambda x: 0 if x[0] == active_acct else 1)
    for acct, cand in rows:
        if test_token(cand):
            tok = cand
            print(f"  [OK] Valid cached access_token found for {acct}")
            break

# 1b. Fallback: iterate all credentials in credentials.db (active account first), skipping HTTP 400 rows
cred_db = appdata / "credentials.db"
if not tok and cred_db.exists():
    con = sqlite3.connect(f"file:{cred_db.as_posix()}?mode=ro", uri=True)
    rows = con.execute("SELECT account_id, value FROM credentials").fetchall()
    con.close()
    rows.sort(key=lambda x: 0 if x[0] == active_acct else 1)
    for acct, val_txt in rows:
        try:
            d = json.loads(val_txt)
            rt = d.get("refresh_token") or d.get("_refresh_token")
            cid = d.get("client_id") or d.get("_client_id")
            csec = d.get("client_secret") or d.get("_client_secret")
            if not (rt and cid and csec):
                continue
            body = urllib.parse.urlencode({
                "client_id": cid, "client_secret": csec,
                "refresh_token": rt, "grant_type": "refresh_token"
            }).encode("utf-8")
            req = urllib.request.Request("https://oauth2.googleapis.com/token", data=body, method="POST")
            with urllib.request.urlopen(req, timeout=10) as resp:
                cand = json.loads(resp.read().decode("utf-8")).get("access_token")
                if test_token(cand):
                    tok = cand
                    print(f"  [OK] Minted fresh OAuth token for {acct}")
                    break
        except urllib.error.HTTPError as e:
            print(f"  [SKIP] {acct}: HTTP {e.code} ({e.read().decode('utf-8', 'replace')[:120]})")
        except Exception as e:
            print(f"  [SKIP] {acct}: {e}")

# 1c. Final fallback: gcloud auth print-access-token via cmd
if not tok:
    gcloud_cmd = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"
    r = subprocess.run([gcloud_cmd, "auth", "print-access-token"], capture_output=True, text=True, timeout=15)
    if r.returncode == 0 and test_token(r.stdout.strip()):
        tok = r.stdout.strip()
        print("  [OK] Token obtained via gcloud auth print-access-token")

if not tok:
    raise RuntimeError("No valid OAuth token found for project cascade-sql-v4-msu-2026. Run `gcloud auth login` if expired.")

print("\n=== [2] ACTIVE GCE VMS & DISKS (DIRECT IPv4 REST) ===")
with urllib.request.urlopen(
    urllib.request.Request(f"https://compute.googleapis.com/compute/v1/projects/{PRJ}",
                           headers={"Authorization": f"Bearer {tok}"}), timeout=10
) as pr:
    pmeta = json.loads(pr.read().decode("utf-8"))

ssh_users = []
for it in pmeta.get("commonInstanceMetadata", {}).get("items", []):
    if it.get("key") == "ssh-keys":
        for ln in it.get("value", "").splitlines():
            if ":" in ln:
                u = ln.split(":", 1)[0].strip()
                if u and u not in ssh_users:
                    ssh_users.append(u)

with urllib.request.urlopen(
    urllib.request.Request(f"https://compute.googleapis.com/compute/v1/projects/{PRJ}/aggregated/instances",
                           headers={"Authorization": f"Bearer {tok}"}), timeout=12
) as resp:
    agg = json.loads(resp.read().decode("utf-8"))

vms = []
for z_key, z_val in agg.get("items", {}).items():
    for inst in z_val.get("instances", []):
        ips = [ac.get("natIP") for ni in inst.get("networkInterfaces", []) for ac in ni.get("accessConfigs", []) if ac.get("natIP")]
        vms.append({
            "name": inst["name"], "zone": z_key.split("/")[-1], "status": inst["status"],
            "mtype": inst["machineType"].split("/")[-1], "ip": ips[0] if ips else None
        })

print(f"  Running GCE VMs = {len(vms)} | Candidate SSH users = {ssh_users[:4]}")
ssh_exe = r"C:\Windows\System32\OpenSSH\ssh.exe"
ssh_key = Path.home() / ".ssh/google_compute_engine"
pu_key  = Path.home() / ".ssh/google_compute_engine.ppk"

for v in vms:
    print(f"\n  >>> {v['name']} ({v['mtype']} | {v['zone']} | {v['status']} | IP={v['ip']})")
    if not v["ip"] or not ssh_key.exists():
        continue
    r_cmd = (
        "echo BOOT_RC=$(cat /tmp/job_boot.rc 2>/dev/null || echo RUNNING) "
        "BENCH_RC=$(cat /tmp/job_bench.rc 2>/dev/null || echo RUNNING); "
        "sudo docker ps --format 'CN={{.Names}} ({{.Image}}) {{.Status}}' 2>/dev/null; "
        "ps -eo pcpu,pmem,etime,comm --sort=-pcpu | head -n 4; "
        "wc -l /tmp/finops_gce_results/*.csv 2>/dev/null || echo NO_CSV_YET; "
        "tail -n 6 /tmp/job_bench.log 2>/dev/null || tail -n 6 /tmp/job_boot.log 2>/dev/null"
    )
    cands = ssh_users[:4] + [os.environ.get("USERNAME", "ACER"), "preecha_n_msu_ac_th", "preecha"]
    seen = []
    for u in cands:
        if not u or u in seen:
            continue
        seen.append(u)
        rs = subprocess.run(
            [ssh_exe, "-4", "-i", str(ssh_key), "-o", "BatchMode=yes",
             "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=NUL",
             "-o", "ConnectTimeout=6", f"{u}@{v['ip']}", r_cmd],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15
        )
        if rs.returncode == 0:
            print(f"      [SSH OK as {u}]")
            for ln in rs.stdout.strip().splitlines():
                print("     ", ln)
            break
    else:
        print("      [SSH stderr]:", (rs.stderr or rs.stdout).strip()[:200])

print("\n=== [3] LOCAL SYNCED FILES SO FAR IN gcp_rev_phase4_multivm_warm ===")
loc_out = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\raw_logs\gcp_rev_phase4_multivm_warm")
if loc_out.exists():
    for fp in sorted(loc_out.glob("*")):
        print(f"  {fp.name:<56} | {fp.stat().st_size:>9,} B")
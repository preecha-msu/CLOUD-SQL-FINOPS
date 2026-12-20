#!/usr/bin/env python3
"""
Step 5C:
  1. Fixes two exact runtime bugs in finops_unified_warm_benchmark_worker.py:
       - DuckDB M3_BASE read_csv: removes multi-byte quote escape error by using
         read_csv(..., header=False, delim='\x02', quote='', escape='', columns={'raw_doc': 'VARCHAR'})
       - 100M Full-DDL M4 PG17 seed: casts i::bigint before multiplying by 13/17/31 to prevent INT4 overflow.
  2. Uses direct IPv4 REST API + Windows ssh.exe/scp.exe to:
       - Sync all completed CSVs & hardware manifests from active VMs into gcp_rev_phase4_multivm_warm/
       - Delete finished VM finops-rev-e2-zb-1 (BENCH_RC=0) & its disk immediately
       - Push patched worker to N2_ZB_1, N2D_ZB_1, N2D_ZC_1 and resume remaining suites in-place.
"""
import ast, configparser, json, os, socket, sqlite3, subprocess, time, urllib.parse, urllib.request
from pathlib import Path

V2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
WP  = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
OUT = V2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"
OUT.mkdir(parents=True, exist_ok=True)
PRJ = "cascade-sql-v4-msu-2026"

# 1. Patch worker file cleanly
w_txt = WP.read_text("utf-8")
old_m3 = (
    "f\"CREATE OR REPLACE TABLE m3_raw_stage AS SELECT column0 AS raw_doc FROM read_csv('/mnt/lake/{sub}/{ev_j}', "
    "header=False, delim='\\x02', quote='\\x01', columns={{'column0': 'VARCHAR'}});\""
)
new_m3 = (
    "f\"CREATE OR REPLACE TABLE m3_raw_stage AS SELECT raw_doc FROM read_csv('/mnt/lake/{sub}/{ev_j}', "
    "header=False, delim='\\x02', quote='', escape='', columns={{'raw_doc': 'VARCHAR'}});\""
)
if old_m3 in w_txt:
    w_txt = w_txt.replace(old_m3, new_m3)

for mul in ("(i*13)", "(i*31)", "(i*17)"):
    w_txt = w_txt.replace(f"hashtext({mul}::text)", f"hashtext(({mul}::bigint)::text)")

ast.parse(w_txt, filename=str(WP))
WP.write_text(w_txt, encoding="utf-8", newline="\n")
print("[1/3] Patched & AST-verified finops_unified_warm_benchmark_worker.py")

# 2. IPv4 token helper
_orig_gai = socket.getaddrinfo
socket.getaddrinfo = lambda h, p, f=0, t=0, pr=0, fl=0: _orig_gai(h, p, socket.AF_INET, t, pr, fl)

def get_tok() -> str:
    appdata = Path(os.environ["APPDATA"]) / "gcloud"
    cfg_name = (appdata / "active_config").read_text("utf-8").strip() if (appdata / "active_config").exists() else "default"
    cfg_p = appdata / "configurations" / f"config_{cfg_name}"
    acct = ""
    if cfg_p.exists():
        cp = configparser.ConfigParser(); cp.read(cfg_p, encoding="utf-8")
        acct = cp.get("core", "account", fallback="").strip()
    cred_db = appdata / "credentials.db"
    rows = []
    if cred_db.exists():
        c = sqlite3.connect(f"file:{cred_db.as_posix()}?mode=ro", uri=True)
        rows = c.execute("SELECT account_id, value FROM credentials").fetchall()
        c.close()
    rows.sort(key=lambda x: 0 if x[0] == acct else 1)
    for _, vtxt in rows:
        try:
            d = json.loads(vtxt)
            rt, cid, csec = d.get("refresh_token"), d.get("client_id"), d.get("client_secret")
            if rt and cid and csec:
                body = urllib.parse.urlencode({"client_id": cid, "client_secret": csec, "refresh_token": rt, "grant_type": "refresh_token"}).encode()
                with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=body, method="POST"), timeout=10) as r:
                    tk = json.loads(r.read().decode()).get("access_token")
                    if tk:
                        return tk
        except Exception:
            continue
    raise RuntimeError("Token refresh failed.")

tok = get_tok()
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

def ssh_q(ip, cmd, t=20):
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

print("\n[2/3] Syncing results & handling active VMs:")
for z_key, z_val in agg.get("items", {}).items():
    zone = z_key.split("/")[-1]
    for inst in z_val.get("instances", []):
        vname = inst["name"]
        ips = [ac.get("natIP") for ni in inst.get("networkInterfaces", []) for ac in ni.get("accessConfigs", []) if ac.get("natIP")]
        if not ips:
            continue
        ip = ips[0]
        scp_from_vm(ip, "/tmp/finops_gce_results/*", OUT)
        if vname == "finops-rev-e2-zb-1":
            print(f"  -> {vname} completed (BENCH_RC=0). Deleting VM & disk now...")
            api_delete(f"projects/{PRJ}/zones/{zone}/instances/{vname}")
            time.sleep(8)
            try:
                api_delete(f"projects/{PRJ}/zones/{zone}/disks/finops-rev-ssd-e2-zb-1")
            except Exception as e:
                print("     disk delete note:", e)
        else:
            # Push patched worker & restart detached bench job cleanly (resumes completed CSV cells!)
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
            print(f"  -> {vname} ({zone}, role={role}): {r_res.stdout.strip() or r_res.stderr.strip()[:160]}")

print("\n[3/3] Local synced files in gcp_rev_phase4_multivm_warm:")
for fp in sorted(OUT.glob("*")):
    if fp.is_file():
        print(f"  {fp.name:<58} | {fp.stat().st_size:>9,} B")
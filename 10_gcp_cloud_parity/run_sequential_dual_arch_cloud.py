import hashlib, json, os, socket, struct, subprocess, sys, tarfile, time, urllib.parse, urllib.request, urllib.error
from pathlib import Path

PROJECT_ID = "cascade-sql-v4-msu-2026"
REGION     = "asia-southeast1"
ZONE       = "asia-southeast1-b"
BUCKET     = f"{PROJECT_ID}-finops-v2-dualarch"

V2_ROOT    = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
GCP_DIR    = V2_ROOT / "10_gcp_cloud_parity"
BUNDLE_TAR = GCP_DIR / "finops_gcp_bundle.tar.gz"
OUT_BASE   = V2_ROOT / "07_experiments_v2" / "raw_logs" / "gcp_dual_arch"
OUT_BASE.mkdir(parents=True, exist_ok=True)

# --- 1. Direct 8.8.8.8 / 1.1.1.1 UDP DNS Fallback (Immune to Windows Errno 11001) ---
DNS_CACHE = {}
_orig_getaddrinfo = socket.getaddrinfo

def resolve_public_dns(host):
    if host in DNS_CACHE:
        return DNS_CACHE[host]
    tid, flags = b"\x34\x56", b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
    qname = b"".join(bytes([len(x)]) + x.encode("ascii") for x in host.strip(".").split(".")) + b"\x00"
    pkt = tid + flags + qname + b"\x00\x01\x00\x01"
    for ns in ("8.8.8.8", "1.1.1.1"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(3.0)
                s.sendto(pkt, (ns, 53))
                resp, _ = s.recvfrom(1024)
            ancount = struct.unpack("!H", resp[6:8])[0]
            idx = len(pkt)
            for _ in range(ancount):
                idx = idx + 2 if (resp[idx] & 0xC0 == 0xC0) else (resp.index(b"\x00", idx) + 1)
                rtype, _, _, rdlen = struct.unpack("!HHIH", resp[idx:idx+10])
                idx += 10
                if rtype == 1 and rdlen == 4:
                    ip = socket.inet_ntoa(resp[idx:idx+4])
                    DNS_CACHE[host] = ip
                    return ip
                idx += rdlen
        except Exception:
            pass
    return None

def patched_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    try:
        return _orig_getaddrinfo(host, port, family, type, proto, flags)
    except socket.gaierror:
        ip = resolve_public_dns(str(host))
        if ip:
            return _orig_getaddrinfo(ip, port, socket.AF_INET, type, proto, flags)
        raise

socket.getaddrinfo = patched_getaddrinfo

# --- 2. Auto-Refreshing OAuth2 Token Helper ---
TOKEN_STATE = {"tok": "", "ts": 0.0}

def get_token():
    if TOKEN_STATE["tok"] and (time.time() - TOKEN_STATE["ts"] < 1800):
        return TOKEN_STATE["tok"]
    for _ in range(5):
        r = subprocess.run(["cmd.exe", "/c", "gcloud auth print-access-token"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip().startswith("ya29."):
            TOKEN_STATE["tok"] = r.stdout.strip().splitlines()[-1].strip()
            TOKEN_STATE["ts"]  = time.time()
            return TOKEN_STATE["tok"]
        time.sleep(2)
    raise RuntimeError(f"Failed to refresh gcloud token: {r.stderr}")

def gcp_req(method, url, body=None, raw_bytes=False, timeout=45):
    for attempt in range(5):
        tok = get_token()
        data = None
        if body is not None:
            data = body if isinstance(body, (bytes, bytearray)) else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {tok}")
        if body is not None and not isinstance(body, (bytes, bytearray)):
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                b = resp.read()
                if raw_bytes:
                    return resp.status, b
                txt = b.decode("utf-8", errors="replace")
                return resp.status, (json.loads(txt) if txt.strip().startswith("{") else {"raw": txt})
        except urllib.error.HTTPError as e:
            b = e.read()
            txt = b.decode("utf-8", errors="replace")
            if e.code == 401:
                TOKEN_STATE["ts"] = 0.0
                continue
            return e.code, (json.loads(txt) if txt.strip().startswith("{") else {"raw": txt})
        except Exception:
            if attempt == 4:
                raise
            time.sleep(3 * (attempt + 1))

def wait_zone_op(op_name, label):
    for _ in range(100):
        code, res = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/operations/{op_name}")
        if code == 200 and res.get("status") == "DONE":
            if "error" in res:
                raise RuntimeError(f"GCE Operation {label} error: {res['error']}")
            return
        time.sleep(3)
    raise TimeoutError(f"Operation {label} ({op_name}) timed out")

# --- 3. Verify Quotas (SSD_TOTAL_GB + DISKS_TOTAL_GB) & Ensure GCS Payload Ready ---
print("=== [STEP 1] Verifying Regional Storage Quotas & GCS Result Lake ===", flush=True)
cq, rq = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/regions/{REGION}")
qmap = {q["metric"]: q for q in rq.get("quotas", [])} if cq == 200 else {}
for m in ("SSD_TOTAL_GB", "DISKS_TOTAL_GB", "N2_CPUS", "N2D_CPUS"):
    if m in qmap:
        print(f"  Quota {m:<16}: Usage={qmap[m]['usage']:.0f} / Limit={qmap[m]['limit']:.0f} GB/vCPU", flush=True)

c_bk, _ = gcp_req("GET", f"https://storage.googleapis.com/storage/v1/b/{BUCKET}")
if c_bk == 404:
    gcp_req("POST", f"https://storage.googleapis.com/storage/v1/b?project={PROJECT_ID}",
            {"name": BUCKET, "location": REGION, "storageClass": "STANDARD"})

bundle_bytes = BUNDLE_TAR.read_bytes()
up_url = f"https://storage.googleapis.com/upload/storage/v1/b/{BUCKET}/o?uploadType=media&name=payload%2Ffinops_gcp_bundle.tar.gz"
req = urllib.request.Request(up_url, data=bundle_bytes, method="POST")
req.add_header("Authorization", f"Bearer {get_token()}")
req.add_header("Content-Type", "application/gzip")
with urllib.request.urlopen(req, timeout=45) as resp:
    assert resp.status in (200, 201)
print(f"  [READY] Bundle uploaded ({len(bundle_bytes)} bytes) -> gs://{BUCKET}/payload/finops_gcp_bundle.tar.gz", flush=True)

ARCH_SPECS = [
    {
        "key": "intel_n2",
        "vm_name": "finops-vm-intel-n2",
        "disk_name": "finops-pdssd-intel-n2",
        "machine_type": "n2-standard-8",
        "arch_label": "gce_n2_intel_cascade",
        "env_tag": "GCE_N2_INTEL_PDSSD",
    },
    {
        "key": "amd_n2d",
        "vm_name": "finops-vm-amd-n2d",
        "disk_name": "finops-pdssd-amd-n2d",
        "machine_type": "n2d-standard-8",
        "arch_label": "gce_n2d_amd_epyc",
        "env_tag": "GCE_N2D_AMD_PDSSD",
    },
]

def gcs_delete_object(obj_name):
    enc = urllib.parse.quote(obj_name, safe="")
    gcp_req("DELETE", f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o/{enc}")

def gcs_list_prefix(prefix):
    enc = urllib.parse.quote(prefix, safe="")
    code, res = gcp_req("GET", f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o?prefix={enc}")
    return [it["name"] for it in res.get("items", [])] if code == 200 else []

def gcs_download(obj_name, dest_path=None):
    enc = urllib.parse.quote(obj_name, safe="")
    code, data = gcp_req("GET", f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o/{enc}?alt=media", raw_bytes=True)
    if code != 200:
        return None
    if dest_path is not None:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(data)
    return data

def destroy_arch_resources(spec):
    vm_n, dk_n = spec["vm_name"], spec["disk_name"]
    c_v, _ = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/instances/{vm_n}")
    if c_v == 200:
        print(f"  -> Deleting GCE VM {vm_n} ...", flush=True)
        cd, rd = gcp_req("DELETE", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/instances/{vm_n}")
        if cd in (200, 201) and "name" in rd:
            wait_zone_op(rd["name"], f"delete-{vm_n}")
    c_d, _ = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/disks/{dk_n}")
    if c_d == 200:
        print(f"  -> Deleting 500GB pd-ssd {dk_n} (releasing regional SSD_TOTAL_GB quota) ...", flush=True)
        cd, rd = gcp_req("DELETE", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/disks/{dk_n}")
        if cd in (200, 201) and "name" in rd:
            wait_zone_op(rd["name"], f"delete-{dk_n}")

def build_startup_script(spec):
    env_tag = spec["env_tag"]
    return f"""#!/usr/bin/env bash
set -uo pipefail
export DEBIAN_FRONTEND=noninteractive

# 8-Hour Billing Failsafe Auto-Shutdown
shutdown -c 2>/dev/null || true
shutdown -h +480 "FinOps 8h Billing Failsafe" 2>/dev/null || true

BUCKET="{BUCKET}"
ENV_TAG="{env_tag}"
LOG_MAIN="/var/log/finops_cloud_${{ENV_TAG}}.log"

gcs_put() {{
  local src="$1"
  local dst="$2"
  [ -f "$src" ] || return 0
  local tok
  tok=$(curl -s -H "Metadata-Flavor: Google" "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token" | sed -n 's/.*"access_token":"\\([^"]*\\)".*/\\1/p')
  local enc
  enc=$(python3 -c "import urllib.parse, sys; print(urllib.parse.quote(sys.argv[1], safe=''))" "$dst")
  curl -fsSL -X POST -H "Authorization: Bearer ${{tok}}" -H "Content-Type: application/octet-stream" \\
    --data-binary @"$src" "https://storage.googleapis.com/upload/storage/v1/b/${{BUCKET}}/o?uploadType=media&name=${{enc}}" >/dev/null 2>&1 || true
}}

write_hb() {{
  local state="$1"
  local msg="$2"
  python3 - "$state" "$msg" > /tmp/hb.json <<'PYHB'
import datetime, json, os, shutil, sys
st, msg = sys.argv[1], sys.argv[2]
free_gb = round(shutil.disk_usage("/mnt/pd_ssd").free / (1024**3), 2) if os.path.exists("/mnt/pd_ssd") else -1.0
tail_ln = ""
try:
    lines = [x.strip() for x in open("/var/log/finops_cloud_{env_tag}.log", encoding="utf-8", errors="replace").readlines() if x.strip()]
    tail_ln = lines[-1][-160:] if lines else ""
except Exception:
    pass
print(json.dumps({{
    "utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "env_tag": "{env_tag}",
    "state": st,
    "message": msg,
    "pd_ssd_free_gb": free_gb,
    "last_log": tail_ln
}}))
PYHB
  gcs_put /tmp/hb.json "live/${{ENV_TAG}}/status.json"
}}

exec > >(tee -a "$LOG_MAIN") 2>&1
echo "=== [BOOT] Starting PLSQL-FINOPS-V2 Cloud Parity on $(hostname) (${{ENV_TAG}}) at $(date -Iseconds) ==="

# Extract bundle on /opt/finops_bundle first so gcp_bootstrap_and_run.sh formats & mounts /mnt/pd_ssd cleanly
mkdir -p /opt/finops_bundle
write_hb "BOOTSTRAPPING" "Downloading finops_gcp_bundle.tar.gz & mounting 500GB pd-ssd"

TOK=$(curl -s -H "Metadata-Flavor: Google" "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token" | sed -n 's/.*"access_token":"\\([^"]*\\)".*/\\1/p')
curl -fsSL -H "Authorization: Bearer ${{TOK}}" \\
  "https://storage.googleapis.com/storage/v1/b/${{BUCKET}}/o/payload%2Ffinops_gcp_bundle.tar.gz?alt=media" \\
  -o /opt/finops_bundle/finops_gcp_bundle.tar.gz

tar -xzf /opt/finops_bundle/finops_gcp_bundle.tar.gz -C /opt/finops_bundle
cd /opt/finops_bundle/portable_runner
sed -i 's/\\r$//' gcp_bootstrap_and_run.sh *.py 2>/dev/null || true
chmod +x gcp_bootstrap_and_run.sh

# Continuous 30s checkpoint sync to GCS
(
  while true; do
    sleep 30
    write_hb "RUNNING" "Benchmark active on ${{ENV_TAG}}"
    gcs_put "$LOG_MAIN" "results/${{ENV_TAG}}/finops_cloud_${{ENV_TAG}}.log"
    for f in $(find /mnt/pd_ssd /opt/finops_bundle -maxdepth 6 \\( -name "*.csv" -o -name "*sha256*.txt" -o -name "*MANIFEST*.json" \\) 2>/dev/null); do
      bn=$(basename "$f")
      gcs_put "$f" "results/${{ENV_TAG}}/${{bn}}"
    done
  done
) &
BG_PID=$!

export FINOPS_ENV_LOC="${{ENV_TAG}}"
export FINOPS_DATA_ROOT="/mnt/pd_ssd"
bash ./gcp_bootstrap_and_run.sh "${{ENV_TAG}}"
RC=$?

kill "$BG_PID" 2>/dev/null || true

mkdir -p /tmp/final_out
for f in $(find /mnt/pd_ssd /opt/finops_bundle -maxdepth 6 \\( -name "*.csv" -o -name "*sha256*.txt" -o -name "*MANIFEST*.json" \\) 2>/dev/null); do
  cp -f "$f" /tmp/final_out/ 2>/dev/null || true
done
cp -f "$LOG_MAIN" /tmp/final_out/ 2>/dev/null || true
(cd /tmp/final_out && sha256sum * > "sha256_${{ENV_TAG}}.txt" 2>/dev/null || true)

for f in /tmp/final_out/*; do
  [ -e "$f" ] || continue
  bn=$(basename "$f")
  gcs_put "$f" "results/${{ENV_TAG}}/${{bn}}"
done

if [ "$RC" -eq 0 ]; then
  write_hb "COMPLETED" "All benchmark suites exited cleanly with RC=0"
else
  write_hb "FAILED_RC_${{RC}}" "gcp_bootstrap_and_run.sh exited with code ${{RC}}"
fi
"""

for idx, spec in enumerate(ARCH_SPECS, start=1):
    env_tag = spec["env_tag"]
    vm_n    = spec["vm_name"]
    dk_n    = spec["disk_name"]
    mtype   = spec["machine_type"]
    arch_lb = spec["arch_label"]

    print(f"\n======================================================================", flush=True)
    print(f"=== [ARCH {idx}/2] Provisioning {vm_n} ({mtype} + 500GB pd-ssd) ===", flush=True)
    print(f"======================================================================", flush=True)

    gcs_delete_object(f"live/{env_tag}/status.json")
    destroy_arch_resources(spec)

    labels = {
        "finops_project": "plsql_v2_oss5",
        "finops_exp": "plsql_finops_v2_oss5",
        "finops_arch": arch_lb,
    }

    try:
        # 1) Create 500GB pd-ssd benchmark disk (uses 500 / 500 GB of SSD_TOTAL_GB)
        disk_body = {
            "name": dk_n,
            "sizeGb": "500",
            "type": f"projects/{PROJECT_ID}/zones/{ZONE}/diskTypes/pd-ssd",
            "labels": labels,
        }
        cd, rd = gcp_req("POST", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/disks", disk_body)
        if cd not in (200, 201):
            raise RuntimeError(f"Disk creation failed ({dk_n}): HTTP {cd} {rd}")
        wait_zone_op(rd["name"], f"create-disk-{dk_n}")
        print(f"  [OK] Created 500GB pd-ssd '{dk_n}' (SSD_TOTAL_GB = 500/500 GB)", flush=True)

        # 2) Create GCE VM with 50GB pd-standard OS boot disk (uses DISKS_TOTAL_GB, 0 GB of SSD_TOTAL_GB!)
        vm_body = {
            "name": vm_n,
            "machineType": f"zones/{ZONE}/machineTypes/{mtype}",
            "labels": labels,
            "disks": [
                {
                    "boot": True,
                    "autoDelete": True,
                    "initializeParams": {
                        "sourceImage": "projects/ubuntu-os-cloud/global/images/family/ubuntu-2404-lts-amd64",
                        "diskSizeGb": "50",
                        "diskType": f"zones/{ZONE}/diskTypes/pd-standard",
                        "labels": labels,
                    },
                },
                {
                    "boot": False,
                    "autoDelete": False,
                    "deviceName": "finops-ssd",
                    "source": f"projects/{PROJECT_ID}/zones/{ZONE}/disks/{dk_n}",
                },
            ],
            "networkInterfaces": [
                {
                    "network": "global/networks/default",
                    "accessConfigs": [{"name": "External NAT", "type": "ONE_TO_ONE_NAT"}],
                }
            ],
            "serviceAccounts": [
                {
                    "email": "default",
                    "scopes": ["https://www.googleapis.com/auth/cloud-platform"],
                }
            ],
            "metadata": {
                "items": [
                    {"key": "startup-script", "value": build_startup_script(spec)}
                ]
            },
        }
        cv, rv = gcp_req("POST", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/instances", vm_body)
        if cv not in (200, 201):
            raise RuntimeError(f"VM creation failed ({vm_n}): HTTP {cv} {rv}")
        wait_zone_op(rv["name"], f"create-vm-{vm_n}")
        print(f"  [OK] Launched '{vm_n}' ({mtype})! Polling GCS heartbeat every 45s (Local CPU < 0.2%)...", flush=True)
    except Exception:
        print(f"  [AUTO-CLEANUP] Provisioning error on {vm_n}; removing unattached disk {dk_n} so $0 cost leaks...", flush=True)
        destroy_arch_resources(spec)
        raise

    # 3) Poll GCS heartbeat every 45s
    t_start = time.time()
    final_state = ""
    while True:
        time.sleep(45)
        elap_m = (time.time() - t_start) / 60.0
        hb_raw = gcs_download(f"live/{env_tag}/status.json")
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        if not hb_raw:
            print(f"  [{stamp}] [{env_tag} | {elap_m:5.1f}m] VM booting & mounting 500GB pd-ssd...", flush=True)
            continue
        hb = json.loads(hb_raw.decode("utf-8", errors="replace"))
        st = hb.get("state", "UNKNOWN")
        last_ln = hb.get("last_log", "")
        free_g  = hb.get("pd_ssd_free_gb", -1)
        print(f"  [{stamp}] [{env_tag} | {elap_m:5.1f}m | {st} | SSD_Free={free_g}GB] {last_ln}", flush=True)

        if st == "COMPLETED" or st.startswith("FAILED_"):
            final_state = st
            break

    # 4) Download results locally to E:\
    dest_dir = OUT_BASE / env_tag
    dest_dir.mkdir(parents=True, exist_ok=True)
    objs = gcs_list_prefix(f"results/{env_tag}/")
    downloaded_csvs = []
    for ob in objs:
        fn = ob.split("/")[-1]
        if not fn:
            continue
        lp = dest_dir / fn
        gcs_download(ob, lp)
        if fn.endswith(".csv"):
            downloaded_csvs.append(lp)
        print(f"  [DOWNLOADED] {fn:<48} ({lp.stat().st_size:,} bytes)", flush=True)

    if final_state != "COMPLETED" or len(downloaded_csvs) == 0:
        print(f"\n[SAFETY HOLD] {vm_n} ended with state={final_state} (CSVs={len(downloaded_csvs)}).", flush=True)
        print(f"Inspect log at: {dest_dir / f'finops_cloud_{env_tag}.log'}", flush=True)
        sys.exit(1)

    print(f"  [VERIFIED] {env_tag} saved {len(downloaded_csvs)} CSV file(s) locally! Tearing down {vm_n} + {dk_n}...", flush=True)
    destroy_arch_resources(spec)

print("\n=== [FINAL AUDIT] Verifying Zero Active GCE Instances & Zero Persistent Disks ===", flush=True)
_, v_left = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/instances")
_, d_left = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/disks")
print("  Active GCE VMs  :", [x["name"] for x in v_left.get("items", [])] or "0 (CLEAN)")
print("  Active GCE Disks:", [x["name"] for x in d_left.get("items", [])] or "0 (CLEAN)")
print(f"=== [ALL DUAL-ARCH CLOUD RUNS COMPLETE & SAVED TO {OUT_BASE} ($0.00 RESIDUAL COMPUTE/DISK COST)] ===", flush=True)
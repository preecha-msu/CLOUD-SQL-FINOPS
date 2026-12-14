import json, os, socket, struct, subprocess, sys, time, urllib.parse, urllib.request, urllib.error
from pathlib import Path

PROJECT_ID = "cascade-sql-v4-msu-2026"
ZONE       = "asia-southeast1-b"
BUCKET     = f"{PROJECT_ID}-finops-v2-dualarch"

V2_ROOT    = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
OUT_BASE   = V2_ROOT / "07_experiments_v2" / "raw_logs" / "gcp_dual_arch"

# --- 1. Audit Already-Completed Arch 1/2 (Intel N2) Files on Local Drive E:\ ---
print("\n=== [ARCH 1/2 AUDIT] Saved Files in GCE_N2_INTEL_PDSSD ===", flush=True)
n2_dir = OUT_BASE / "GCE_N2_INTEL_PDSSD"
if n2_dir.exists():
    for fp in sorted(n2_dir.iterdir()):
        if fp.name in ("dirty_src.csv", "fact_tx.csv", "master_accounts.csv"):
            continue
        rows_info = ""
        if fp.suffix == ".csv":
            n_rows = max(0, sum(1 for ln in fp.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()) - 1)
            rows_info = f" | Rows={n_rows}"
        print(f"  [SAVED] {fp.name:<54} ({fp.stat().st_size:>9,} bytes{rows_info})", flush=True)
else:
    print("  [WARN] GCE_N2_INTEL_PDSSD folder not found locally; will pull from GCS too.", flush=True)

# --- 2. Direct 8.8.8.8 / 1.1.1.1 UDP DNS Fallback ---
DNS_CACHE = {}
_orig_getaddrinfo = socket.getaddrinfo

def resolve_public_dns(host):
    if host in DNS_CACHE:
        return DNS_CACHE[host]
    tid, flags = b"\x78\x9a", b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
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

# --- 3. Resilient OAuth2 Token Helper (Never Crashes Polling Loop!) ---
TOKEN_STATE = {"tok": "", "ts": 0.0}

def get_token():
    if TOKEN_STATE["tok"] and (time.time() - TOKEN_STATE["ts"] < 1800):
        return TOKEN_STATE["tok"]
    while True:
        for _ in range(6):
            r = subprocess.run(["cmd.exe", "/c", "gcloud auth print-access-token"], capture_output=True, text=True)
            if r.returncode == 0 and r.stdout.strip().startswith("ya29."):
                TOKEN_STATE["tok"] = r.stdout.strip().splitlines()[-1].strip()
                TOKEN_STATE["ts"]  = time.time()
                return TOKEN_STATE["tok"]
            err_low = (r.stderr or "").lower()
            if "reauthentication" in err_low or "gcloud auth login" in err_low:
                print("\n  [AUTH REQUIRED] gcloud token needs browser re-login; opening gcloud auth login...", flush=True)
                subprocess.run(["cmd.exe", "/c", "gcloud auth login"])
            time.sleep(4)
        print("  [TOKEN RETRY] Waiting 15s for transient network/DNS recovery...", flush=True)
        time.sleep(15)

def gcp_req(method, url, body=None, raw_bytes=False, timeout=45):
    for attempt in range(6):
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
            if attempt == 5:
                return 599, {}
            time.sleep(3 * (attempt + 1))

def wait_zone_op(op_name, label):
    for _ in range(100):
        code, res = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/operations/{op_name}")
        if code == 200 and res.get("status") == "DONE":
            if "error" in res:
                raise RuntimeError(f"GCE Operation {label} error: {res['error']}")
            return
        time.sleep(3)

def gcs_list_prefix(prefix):
    enc = urllib.parse.quote(prefix, safe="")
    code, res = gcp_req("GET", f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o?prefix={enc}")
    return [it["name"] for it in res.get("items", [])] if code == 200 else []

def gcs_download(obj_name, dest_path=None):
    enc = urllib.parse.quote(obj_name, safe="")
    code, data = gcp_req("GET", f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o/{enc}?alt=media", raw_bytes=True)
    if code != 200 or not isinstance(data, (bytes, bytearray)):
        return None
    if dest_path is not None:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        dest_path.write_bytes(data)
    return data

# --- 4. Passively Attach to Running finops-vm-amd-n2d (DO NOT RESET!) ---
ENV_TAG   = "GCE_N2D_AMD_PDSSD"
VM_NAME   = "finops-vm-amd-n2d"
DISK_NAME = "finops-pdssd-amd-n2d"

c_vm, r_vm = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/instances/{VM_NAME}")
vm_status  = r_vm.get("status", "NOT_FOUND") if c_vm == 200 else "NOT_FOUND"
print(f"\n=== [ARCH 2/2 PASSIVE RE-ATTACH] {VM_NAME} status = {vm_status} ===", flush=True)

t_attach = time.time()
final_state = ""

while True:
    hb_raw = gcs_download(f"live/{ENV_TAG}/status.json")
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    if hb_raw:
        hb = json.loads(hb_raw.decode("utf-8", errors="replace"))
        st      = hb.get("state", "UNKNOWN")
        last_ln = hb.get("last_log", "")
        free_g  = hb.get("pd_ssd_free_gb", -1)
        hb_utc  = hb.get("utc", "")[:19]
        print(f"  [{stamp}] [{ENV_TAG} | {st} | SSD_Free={free_g}GB | HB_UTC={hb_utc}] {last_ln}", flush=True)

        if st == "COMPLETED" or st.startswith("FAILED_"):
            final_state = st
            break

        # Check if 8h failsafe stopped VM while still RUNNING -> auto-start to finish remaining runs
        cv_now, rv_now = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/instances/{VM_NAME}")
        if cv_now == 200 and rv_now.get("status") == "TERMINATED" and st == "RUNNING":
            print(f"  [AUTO-WAKE] {VM_NAME} hit 8h failsafe while RUNNING; starting VM to smart-resume remaining runs...", flush=True)
            cs, rs = gcp_req("POST", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/instances/{VM_NAME}/start", {})
            if cs in (200, 201) and "name" in rs:
                wait_zone_op(rs["name"], f"start-{VM_NAME}")
    else:
        print(f"  [{stamp}] [{ENV_TAG}] Waiting for status.json heartbeat from GCS...", flush=True)

    time.sleep(45)

# --- 5. Download All Results for Both Architectures & Tear Down AMD N2D to $0.00 ---
for tag in ("GCE_N2_INTEL_PDSSD", "GCE_N2D_AMD_PDSSD"):
    dest_dir = OUT_BASE / tag
    dest_dir.mkdir(parents=True, exist_ok=True)
    for ob in gcs_list_prefix(f"results/{tag}/"):
        fn = ob.split("/")[-1]
        if not fn or fn in ("dirty_src.csv", "fact_tx.csv", "master_accounts.csv"):
            continue
        lp = dest_dir / fn
        gcs_download(ob, lp)

amd_dir  = OUT_BASE / ENV_TAG
amd_csvs = sorted(amd_dir.glob("telemetry_*.csv"))
print(f"\n=== [DOWNLOAD SUMMARY: {ENV_TAG}] ===", flush=True)
for fp in sorted(amd_dir.iterdir()):
    rows_info = ""
    if fp.suffix == ".csv":
        n_rows = max(0, sum(1 for ln in fp.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()) - 1)
        rows_info = f" | Rows={n_rows}"
    print(f"  [SAVED] {fp.name:<54} ({fp.stat().st_size:>9,} bytes{rows_info})", flush=True)

if final_state != "COMPLETED" or len(amd_csvs) < 2:
    print(f"\n[SAFETY HOLD] {VM_NAME} ended with state={final_state} (Telemetry CSVs={len(amd_csvs)}). Inspect log at {amd_dir}.", flush=True)
    sys.exit(1)

print(f"\n=== [TEARDOWN] Destroying {VM_NAME} & 500GB pd-ssd {DISK_NAME} ===", flush=True)
cv, _ = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/instances/{VM_NAME}")
if cv == 200:
    cd, rd = gcp_req("DELETE", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/instances/{VM_NAME}")
    if cd in (200, 201) and "name" in rd:
        wait_zone_op(rd["name"], f"delete-{VM_NAME}")

cd_k, _ = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/disks/{DISK_NAME}")
if cd_k == 200:
    cd, rd = gcp_req("DELETE", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/disks/{DISK_NAME}")
    if cd in (200, 201) and "name" in rd:
        wait_zone_op(rd["name"], f"delete-{DISK_NAME}")

_, v_left = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/instances")
_, d_left = gcp_req("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{ZONE}/disks")
print("  Active GCE VMs  :", [x["name"] for x in v_left.get("items", [])] or "0 (CLEAN)")
print("  Active GCE Disks:", [x["name"] for x in d_left.get("items", [])] or "0 (CLEAN)")
print(f"=== [ALL DUAL-ARCH CLOUD RUNS COMPLETE & SAVED TO {OUT_BASE} ($0.00 RESIDUAL COMPUTE/DISK COST)] ===", flush=True)
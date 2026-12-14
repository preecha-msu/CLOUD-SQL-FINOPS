import json, os, re, socket, struct, subprocess, time, urllib.request, urllib.error
from pathlib import Path

PROJECT_ID  = "cascade-sql-v4-msu-2026"
BILLING_ACC = "014BE8-E138F6-C89A60"
REGION      = "asia-southeast1"
V2_ROOT     = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
GCP_DIR     = V2_ROOT / "10_gcp_cloud_parity"
TF_DIR      = GCP_DIR / "terraform_gce_dual_arch"
BUNDLE_TAR  = GCP_DIR / "finops_gcp_bundle.tar.gz"

# 1. Pure-Python UDP DNS Resolver directly to 8.8.8.8 / 1.1.1.1 (Bypasses flaky Windows ISP DNS!)
DNS_CACHE = {}
_orig_getaddrinfo = socket.getaddrinfo

def resolve_via_public_dns(host, dns_ip="8.8.8.8"):
    if host in DNS_CACHE:
        return DNS_CACHE[host]
    # Build minimal DNS A-record query
    tid = b"\x12\x34"
    flags = b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
    qname = b"".join(bytes([len(lbl)]) + lbl.encode("ascii") for lbl in host.strip(".").split(".")) + b"\x00"
    pkt = tid + flags + qname + b"\x00\x01\x00\x01"
    for ns in (dns_ip, "1.1.1.1"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.settimeout(3.0)
                s.sendto(pkt, (ns, 53))
                resp, _ = s.recvfrom(1024)
            ancount = struct.unpack("!H", resp[6:8])[0]
            idx = len(pkt)
            for _ in range(ancount):
                if resp[idx] & 0xC0 == 0xC0:
                    idx += 2
                else:
                    while resp[idx] != 0:
                        idx += resp[idx] + 1
                    idx += 1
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
        ip = resolve_via_public_dns(str(host))
        if ip:
            return _orig_getaddrinfo(ip, port, socket.AF_INET, type, proto, flags)
        raise

socket.getaddrinfo = patched_getaddrinfo

print("=== [1/5] Acquiring Active gcloud OAuth2 Access Token ===")
# Read token locally from gcloud SQLite/credentials or via gcloud print-access-token
tok = ""
for _ in range(4):
    r = subprocess.run(["cmd.exe", "/c", "gcloud auth print-access-token"], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip().startswith("ya29."):
        tok = r.stdout.strip().splitlines()[-1].strip()
        break
    time.sleep(2)
if not tok:
    raise RuntimeError(f"Could not obtain gcloud access token: {r.stderr}")
print(f"  [OK] Token ready (ya29...{tok[-8:]}) | Direct 8.8.8.8 DNS fallback active!")

def gcp_api(method, url, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {tok}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="ignore")
        return e.code, (json.loads(raw) if raw.strip().startswith("{") else {"raw": raw})

print(f"\n=== [2/5] Enabling BigQuery & Compute APIs on {PROJECT_ID} ===")
for svc in ["bigquery.googleapis.com", "compute.googleapis.com", "cloudresourcemanager.googleapis.com"]:
    code, res = gcp_api("POST", f"https://serviceusage.googleapis.com/v1/projects/{PROJECT_ID}/services/{svc}:enable", {})
    print(f"  -> Enable {svc:<34} : HTTP {code}")
time.sleep(5)

print(f"\n=== [3/5] Creating BigQuery Dataset {PROJECT_ID}:finops_billing_export ({REGION}) ===")
ds_body = {
    "datasetReference": {"projectId": PROJECT_ID, "datasetId": "finops_billing_export"},
    "location": REGION,
    "description": "PLSQL-FINOPS-V2 Ground-Truth GCP Cloud Billing Export"
}
code, res = gcp_api("POST", f"https://bigquery.googleapis.com/bigquery/v2/projects/{PROJECT_ID}/datasets", ds_body)
if code in (200, 201):
    print(f"  [CREATED] BigQuery dataset '{PROJECT_ID}:finops_billing_export' in {REGION}!")
elif code == 409:
    print(f"  [EXISTS]  BigQuery dataset '{PROJECT_ID}:finops_billing_export' already ready!")
else:
    print(f"  [WARN]    Dataset response HTTP {code}: {res}")

# Check if any gcp_billing_export table already exists
code_t, res_t = gcp_api("GET", f"https://bigquery.googleapis.com/bigquery/v2/projects/{PROJECT_ID}/datasets/finops_billing_export/tables")
tables = [t["tableReference"]["tableId"] for t in res_t.get("tables", [])] if code_t == 200 else []
print(f"  Current tables in finops_billing_export: {tables if tables else '(Waiting for GCP Billing Export link)'}")

print(f"\n=== [4/5] Auditing Regional Quotas ({REGION}) & Active VMs via Compute REST API ===")
code_q, reg_data = gcp_api("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/regions/{REGION}")
if code_q != 200:
    raise RuntimeError(f"Quota check failed HTTP {code_q}: {reg_data}")

needed = {"CPUS": 16, "N2_CPUS": 8, "N2D_CPUS": 8, "SSD_TOTAL_GB": 1000, "IN_USE_ADDRESSES": 2}
quotas = {q["metric"]: q for q in reg_data.get("quotas", []) if q["metric"] in needed}
dual_ok = True
seq_ok  = True
for m, req in needed.items():
    q = quotas.get(m, {"usage": 0.0, "limit": 9999.0})
    avail = q["limit"] - q["usage"]
    if avail < req:
        dual_ok = False
    if avail < (req / 2.0):
        seq_ok = False
    tag = "OK (Parallel 2-VM)" if avail >= req else ("SEQUENTIAL 1-VM" if avail >= req/2 else "INSUFFICIENT")
    print(f"  {m:<18} | Usage={q['usage']:>6.0f} / Limit={q['limit']:<6.0f} | Free={avail:>6.0f} (Parallel needs {req:>4}) -> [{tag}]")

verdict = "PARALLEL" if dual_ok else ("SEQUENTIAL" if seq_ok else "QUOTA_BLOCKED")
print(f"\n  ==> QUOTA VERDICT: {verdict}")

code_v, vm_data = gcp_api("GET", f"https://compute.googleapis.com/compute/v1/projects/{PROJECT_ID}/zones/{REGION}-b/instances")
active_vms = [it["name"] + ":" + it["status"] for it in vm_data.get("items", [])] if code_v == 200 else []
print(f"  ==> Active VMs in {REGION}-b: {active_vms if active_vms else 'NONE (0 instances - clean!)'}")

print(f"\n=== [5/5] Repairing HCL2 Single-Line Block Syntax in main.tf & Inspecting Bundle ===")
main_tf = TF_DIR / "main.tf"
raw_tf  = main_tf.read_text(encoding="utf-8")

# Fix single-line variable blocks with multiple arguments: variable "x" { type = string default = "..." }
def expand_var_block(m):
    vname, inner = m.group(1), m.group(2).strip()
    # Split 'type = ...' and 'default = ...' onto clean separate lines
    inner_nl = re.sub(r"\s+(default\s*=)", r"\n  \1", inner)
    inner_nl = re.sub(r"\s+(description\s*=)", r"\n  \1", inner_nl)
    return f'variable "{vname}" {{\n  {inner_nl}\n}}'

fixed_tf = re.sub(r'variable\s+"([^"]+)"\s*\{\s*([^\n\}]+)\s*\}', expand_var_block, raw_tf)
if fixed_tf != raw_tf:
    main_tf.write_text(fixed_tf, encoding="utf-8", newline="\n")
    print("  [FIXED] Expanded single-line variable blocks in main.tf to valid HCL2 multi-line syntax!")
else:
    print("  [OK] main.tf variable blocks already multi-line.")

print("\n--- Current main.tf Content ---")
print(main_tf.read_text(encoding="utf-8"))

import tarfile
if BUNDLE_TAR.exists():
    with tarfile.open(BUNDLE_TAR, "r:gz") as tf_arc:
        print("--- Files inside finops_gcp_bundle.tar.gz ---")
        for member in tf_arc.getmembers():
            print(f"  {member.name:<48} ({member.size} bytes)")
import csv, datetime, json, shutil, statistics, subprocess, sys
from pathlib import Path

V2         = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
RAW_DIR    = V2 / "07_experiments_v2/raw_logs"
OUT_C      = RAW_DIR / "gcp_phaseC_multivm_calibration"
SUB_DIR    = V2 / "08_analysis_and_manuscript_v2/ieee_tcc_submission"
SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]
PRJ        = "cascade-sql-v4-msu-2026"

# 1. Pull all GCE instance insert/delete audit events from 2026-12-17 UTC across all Phase C VMs
q = 'resource.type="gce_instance" AND timestamp>="2026-12-17T00:00:00Z" AND (protoPayload.methodName:"compute.instances.insert" OR protoPayload.methodName:"compute.instances.delete")'
r = subprocess.run(GCLOUD_INV + ["logging", "read", q, "--limit=120", "--format=json", f"--project={PRJ}"],
                   capture_output=True, text=True, encoding="utf-8", errors="replace")

events_by_vm = {}
if r.returncode == 0 and r.stdout.strip():
    for item in json.loads(r.stdout):
        pp = item.get("protoPayload", {})
        res = pp.get("resourceName", "")
        vm_name = res.split("/")[-1] if "/" in res else res
        op = item.get("operation", {})
        events_by_vm.setdefault(vm_name, []).append({
            "ts": item.get("timestamp"),
            "method": "insert" if "insert" in pp.get("methodName", "") else "delete",
            "first": bool(op.get("first")),
            "last": bool(op.get("last")),
            "zone": res.split("/zones/")[1].split("/")[0] if "/zones/" in res else ""
        })

def parse_utc(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))

# Hourly tariffs in asia-southeast1 (VM + storage attached)
VM_SPECS = {
    "finops-c-e2-zb":     {"mtype": "e2-standard-8",  "vm_hr": 0.30242, "ssd_gb": 100, "nvme_gb": 0},
    "finops-c-n2-zb":     {"mtype": "n2-standard-8",  "vm_hr": 0.44264, "ssd_gb": 100, "nvme_gb": 375},
    "finops-c-n2d-zb":    {"mtype": "n2d-standard-8", "vm_hr": 0.38536, "ssd_gb": 150, "nvme_gb": 375},
    "finops-c-n2d-zc":    {"mtype": "n2d-standard-8", "vm_hr": 0.38536, "ssd_gb": 150, "nvme_gb": 375},
    "finops-100m-n10-zb": {"mtype": "n2d-standard-8", "vm_hr": 0.38536, "ssd_gb": 220, "nvme_gb": 375},
    "finops-100m-n10-zc": {"mtype": "n2d-standard-8", "vm_hr": 0.38536, "ssd_gb": 220, "nvme_gb": 375},
}

episodes = []
for vm, evs in sorted(events_by_vm.items()):
    evs.sort(key=lambda x: x["ts"])
    # Collapse events within 120s of same method into clusters
    clusters = []
    for e in evs:
        t = parse_utc(e["ts"])
        if clusters and clusters[-1]["method"] == e["method"] and (t - clusters[-1]["t_max"]).total_seconds() < 120:
            clusters[-1]["t_max"] = t
        else:
            clusters.append({"method": e["method"], "t_min": t, "t_max": t, "zone": e["zone"]})
    cur_ins = None
    for c in clusters:
        if c["method"] == "insert":
            cur_ins = c
        elif c["method"] == "delete" and cur_ins is not None:
            env_s = (c["t_max"] - cur_ins["t_min"]).total_seconds()
            act_s = max(0.0, (c["t_min"] - cur_ins["t_max"]).total_seconds())
            bil_s = max(60.0, env_s)
            sp = VM_SPECS.get(vm, {"mtype": "n2d-standard-8", "vm_hr": 0.38536, "ssd_gb": 150, "nvme_gb": 375})
            tot_hr = sp["vm_hr"] + (sp["ssd_gb"] * 0.187 + 50.0 * 0.044 + sp["nvme_gb"] * 0.088) / 730.0
            usd = (bil_s / 3600.0) * tot_hr
            episodes.append({
                "vm": vm, "zone": c["zone"], "machine_type": sp["mtype"],
                "insert_utc": cur_ins["t_min"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                "delete_utc": c["t_max"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                "active_s": round(act_s, 1), "envelope_s": round(env_s, 1),
                "billed_s_min60": round(bil_s, 1), "hourly_rate_usd": round(tot_hr, 5),
                "reconciled_usd": round(usd, 4)
            })
            cur_ins = None

(OUT_C / "gcp_phaseC_complete_audit_reconciliation.json").write_text(json.dumps(episodes, indent=2), encoding="utf-8")
print("=== [1. FULL PHASE C GCE AUDIT BILLING RECONCILIATION] ===")
tot_usd = 0.0
for ep in episodes:
    tot_usd += ep["reconciled_usd"]
    print(f"  {ep['vm']:<20} | {ep['zone']:<18} | {ep['insert_utc']} -> {ep['delete_utc']} | billed={ep['billed_s_min60']/60:6.1f}m | ${ep['reconciled_usd']:.4f}")
print(f"  TOTAL RECONCILED PHASE C CLOUD SPEND = ${tot_usd:.4f}")

# 2. Summarize 100M N=10 cross-zone statistics
rows_100m = []
for fp in sorted(OUT_C.glob("telemetry_phaseC_e2e_100m_n10_*.csv")):
    with fp.open("r", encoding="utf-8") as f:
        rows_100m.extend(list(csv.DictReader(f)))

print("\n=== [2. 100M E2E PIPELINE SUMMARY ACROSS ZONES B & C] ===")
by_eng = {}
for r0 in rows_100m:
    by_eng.setdefault(r0["engine"], []).append(float(r0["e2e_total_s"]))
for eng, vals in by_eng.items():
    med = statistics.median(vals)
    mn  = statistics.mean(vals)
    sd  = statistics.stdev(vals) if len(vals) > 1 else 0.0
    print(f"  {eng:<10} | N={len(vals):>2} | median={med:9.2f}s | mean={mn:9.2f}s | sd={sd:7.2f}s | min={min(vals):9.2f}s | max={max(vals):9.2f}s")

# 3. Inspect all CSV schemas in raw_logs
print("\n=== [3. ALL RAW_LOGS CSV SCHEMAS] ===")
for fp in sorted(RAW_DIR.rglob("*.csv")):
    rel = fp.relative_to(RAW_DIR)
    lines = fp.read_text("utf-8", errors="replace").splitlines()
    hdr = lines[0] if lines else ""
    print(f"  {str(rel):<72} | rows={max(0, len(lines)-1):>4} | cols={hdr[:95]}")

# 4. Inspect LaTeX toolchain & submission directory structure
print("\n=== [4. LATEX TOOLCHAIN & SUBMISSION STRUCTURE] ===")
for tool in ("pdflatex", "bibtex"):
    print(f"  {tool:<10} -> {shutil.which(tool)}")
for pkg in ("matplotlib", "numpy", "scipy"):
    try:
        m = __import__(pkg)
        print(f"  py:{pkg:<10} -> {getattr(m, '__version__', 'OK')}")
    except Exception as e:
        print(f"  py:{pkg:<10} -> MISSING ({e})")

for fp in sorted(SUB_DIR.rglob("*")):
    if fp.is_file() and fp.suffix.lower() in (".tex", ".bib", ".pdf", ".cls", ".bst"):
        print(f"  SUB: {str(fp.relative_to(SUB_DIR)):<52} ({fp.stat().st_size:,} bytes)")

main_tex = SUB_DIR / "main.tex"
if main_tex.exists():
    print("\n=== [5. MAIN.TEX STRUCTURE & MACROS/INPUTS] ===")
    for i, ln in enumerate(main_tex.read_text("utf-8", errors="replace").splitlines(), 1):
        s = ln.strip()
        if any(k in s for k in ("\\documentclass", "\\usepackage", "\\newcolumntype", "\\title", "\\section", "\\subsection", "\\input", "\\includegraphics", "\\bibliography")):
            print(f"  L{i:03d}: {s[:110]}")
#!/usr/bin/env python3
"""Read-only 20s live diagnostic for GCE Phase 4 VMs and Local Phase 3 CSVs (strict subprocess timeouts)."""
import datetime, json, subprocess
from pathlib import Path

V2         = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]
PRJ        = "cascade-sql-v4-msu-2026"

def gc_safe(args, timeout_s=25):
    try:
        return subprocess.run(
            GCLOUD_INV + args + [f"--project={PRJ}", "--quiet"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout_s
        )
    except subprocess.TimeoutExpired:
        return None

print(f"=== [1] LOCAL PHASE 3 CSV PROGRESS ({datetime.datetime.now().strftime('%H:%M:%S')}) ===")
loc_dir = V2 / "07_experiments_v2/raw_logs_5engines_oss"
for fp in sorted(loc_dir.glob("telemetry_rev_local_*.csv")):
    lines = fp.read_text("utf-8", errors="replace").splitlines()
    mtime = datetime.datetime.fromtimestamp(fp.stat().st_mtime).strftime("%H:%M:%S")
    last_ln = lines[-1][:105] if len(lines) > 1 else "HEADER_ONLY"
    print(f"  {fp.name:<54} | rows={max(0,len(lines)-1):>4} | updated={mtime}\n    last: {last_ln}")

r_dk = subprocess.run(["docker", "ps", "--format", "{{.Names}} | {{.Image}} | {{.Status}}"], capture_output=True, text=True)
print("  Local active container:", r_dk.stdout.strip() or "NONE")

print("\n=== [2] ACTIVE GCE VMS & LIVE REMOTE BENCHMARK STATUS ===")
r_ls = gc_safe(["compute", "instances", "list", "--format=json"])
if r_ls is None or r_ls.returncode != 0:
    print("  gcloud instances list failed/timed out.")
else:
    vms = json.loads(r_ls.stdout or "[]")
    print(f"  Running/Active GCE VMs count = {len(vms)}")
    for v in vms:
        name = v["name"]
        zone = v["zone"].rsplit("/", 1)[-1]
        st   = v["status"]
        probe_cmd = (
            "echo RC=$(cat /tmp/job_bench.rc 2>/dev/null || echo RUNNING); "
            "sudo docker ps --format 'CN={{.Names}} ({{.Image}}) {{.Status}}' 2>/dev/null; "
            "ps -eo pcpu,pmem,etime,comm --sort=-pcpu | head -n 5; "
            "ls -lh /tmp/finops_gce_results/*.csv 2>/dev/null || true; "
            "tail -n 6 /tmp/job_bench.log 2>/dev/null || tail -n 6 /tmp/job_boot.log 2>/dev/null"
        )
        rs = gc_safe(["compute", "ssh", name, f"--zone={zone}", "--ssh-flag=-oConnectTimeout=10", f"--command={probe_cmd}"], timeout_s=25)
        print(f"\n  --- {name} ({zone} | {st}) ---")
        if rs is None:
            print("    [SSH PROBE TIMED OUT > 25s]")
        elif rs.returncode != 0:
            print("    [SSH ERROR]", (rs.stderr or rs.stdout).strip()[:240])
        else:
            for ln in rs.stdout.strip().splitlines():
                print("   ", ln)
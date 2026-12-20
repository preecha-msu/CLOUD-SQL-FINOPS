import csv, datetime, hashlib, json, subprocess
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
LOC_LOG = V2 / "07_experiments_v2/raw_logs_5engines_oss/rev2_step03_local_exec.log"
GCE_LOG = V2 / "07_experiments_v2/raw_logs/gcp_rev2_controlled_campaigns/rev2_step04_gce_exec.log"
GCE_DIR = V2 / "07_experiments_v2/raw_logs/gcp_rev2_controlled_campaigns"
LOC_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"

def now_iso():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def file_meta(p: Path):
    if not p.exists():
        return None
    st = p.stat()
    age_s = (datetime.datetime.now().timestamp() - st.st_mtime)
    return st.st_size, age_s, datetime.datetime.fromtimestamp(st.st_mtime).strftime("%H:%M:%S")

def tail_lines(p: Path, n=12):
    if not p.exists():
        return ["(log not found)"]
    lines = p.read_text("utf-8", errors="replace").splitlines()
    return lines[-n:] if lines else ["(empty log)"]

print(f"=== POWERSHELL STATUS SNAPSHOT @ {now_iso()} ===\n")

# 1. Local Python processes & Docker containers
print("[1] LOCAL PROCESSES & DOCKER CONTAINERS")
ps_cmd = "Get-CimInstance Win32_Process | Where-Object {$_.Name -match 'python|docker'} | Select-Object ProcessId,Name,CreationDate,CommandLine | Format-Table -Wrap -AutoSize"
r_ps = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
print(r_ps.stdout.strip() or "(no matching python/docker processes)")

r_dk = subprocess.run(["docker", "ps", "--format", "table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.RunningFor}}"], capture_output=True, text=True)
print(r_dk.stdout.strip() or "(no running containers)")

# 2. PowerShell 1 (Local B1 + B5.a)
print("\n[2] POWERSHELL 1 — LOCAL (rev2_step03_local_exec.log)")
m1 = file_meta(LOC_LOG)
if m1:
    print(f"  size={m1[0]:,} B | last_write={m1[2]} ({m1[1]:.0f}s ago)")
    for ln in tail_lines(LOC_LOG, 10):
        print("   ", ln[:150])
else:
    print("  Log missing")

for fn in [
    "telemetry_rev2_hw_microprobe_local.csv",
    "telemetry_rev2_local_duckdb_3mode_harness_ablation.csv",
    "telemetry_rev2_local_warm_resource_vectors.csv",
]:
    fp = LOC_DIR / fn
    if fp.exists():
        rows = max(0, sum(1 for _ in fp.open("r", encoding="utf-8", errors="replace")) - 1)
        sha = hashlib.sha256(fp.read_bytes()).hexdigest()[:12]
        age = datetime.datetime.now().timestamp() - fp.stat().st_mtime
        print(f"  CSV {fn:<54} rows={rows:4d} sha={sha} age={age:.0f}s")

# 3. PowerShell 2 (Cloud GCE rev2_step04_gce_exec.log)
print("\n[3] POWERSHELL 2 — CLOUD GCE (rev2_step04_gce_exec.log)")
m2 = file_meta(GCE_LOG)
if m2:
    print(f"  size={m2[0]:,} B | last_write={m2[2]} ({m2[1]:.0f}s ago)")
    lines2 = GCE_LOG.read_text("utf-8", errors="replace").splitlines()
    # Summarize completed markers per tag
    for tag in ("E2_CPU_P1", "E2_CPU_P2", "E2_CPU_P3", "E2_CPU_P4", "E2_CPU_P5", "N2D_ZB_M4CTL", "N2D_ZC_TPCH10"):
        hits = [l for l in lines2 if f"[{tag}]" in l and any(k in l for k in ("COMPLETED", "DELETED", "ERROR", "PROBE r=5", "RESUME SKIP"))]
        last_h = hits[-1][:140] if hits else "(no milestone yet)"
        print(f"  {tag:<14} -> {last_h}")
    print("  --- tail(10) ---")
    for ln in lines2[-10:]:
        print("   ", ln[:150])
else:
    print("  Log missing")

if GCE_DIR.exists():
    for fp in sorted(GCE_DIR.glob("*.csv")):
        rows = max(0, sum(1 for _ in fp.open("r", encoding="utf-8", errors="replace")) - 1)
        sha = hashlib.sha256(fp.read_bytes()).hexdigest()[:12]
        age = datetime.datetime.now().timestamp() - fp.stat().st_mtime
        print(f"  CSV {fp.name:<58} rows={rows:4d} sha={sha} age={age:.0f}s")

# 4. Live GCP VMs & Disks (read-only)
print("\n[4] LIVE GCP RESOURCES (cascade-sql-v4-msu-2026)")
sdk = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
bpy = sdk / "platform/bundledpython/python.exe"
gpy = sdk / "lib/gcloud.py"
inv = [str(bpy), str(gpy)] if (bpy.exists() and gpy.exists()) else ["gcloud"]
for sub in (
    ["compute", "instances", "list", "--format=table(name,zone,machineType.basename(),status)"],
    ["compute", "disks", "list", "--format=table(name,zone,type.basename(),sizeGb,status)"],
):
    r = subprocess.run(inv + sub + ["--project=cascade-sql-v4-msu-2026", "--quiet"], capture_output=True, text=True, timeout=25)
    print(r.stdout.strip() or r.stderr.strip()[:200])
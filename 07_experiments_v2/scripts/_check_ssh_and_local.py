import subprocess
from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
sdk = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
bpy = sdk / "platform/bundledpython/python.exe"
gpy = sdk / "lib/gcloud.py"
inv = [str(bpy), str(gpy)]

print("=== [1] TRUE GCE INSTANCES & DISKS STATUS (VIA BUNDLED PYTHON) ===")
for res in ("instances", "disks"):
    r = subprocess.run(inv + ["compute", res, "list", "--project=cascade-sql-v4-msu-2026"],
                       capture_output=True, text=True, errors="replace", timeout=30)
    print(f"  [{res}] rc={r.returncode}")
    if r.stdout.strip():
        print(r.stdout.strip())
    if r.stderr.strip():
        print("  STDERR:", r.stderr.strip()[:300])

print("\n=== [2] HUNG SSH / PLINK PROCESSES ON WINDOWS ===")
r_pl = subprocess.run(["powershell", "-NoProfile", "-Command",
    "Get-CimInstance Win32_Process -Filter \"Name='plink.exe' OR Name='ssh.exe'\" | Select-Object ProcessId,CreationDate,CommandLine | Format-List"],
    capture_output=True, text=True)
print(r_pl.stdout.strip() or "  (0 plink/ssh processes)")

print("\n=== [3] LIVE LOCAL DOCKER CONTAINER CPU / MEM / I/O ===")
r_st = subprocess.run(["docker", "stats", "--no-stream", "--format",
    "{{.Name}} | CPU={{.CPUPerc}} | Mem={{.MemUsage}} | BlockIO={{.BlockIO}}"],
    capture_output=True, text=True)
print(" ", r_st.stdout.strip() or "(no active container)")

p3_csv = v2 / "07_experiments_v2/raw_logs_5engines_oss/telemetry_rev_local_warm_daemon_multiscale.csv"
if p3_csv.exists():
    lines = p3_csv.read_text("utf-8", errors="replace").splitlines()
    print(f"  Local warm_daemon rows = {len(lines)-1} | Last 3 rows:")
    for ln in lines[-3:]:
        print("   ", ln[:130])
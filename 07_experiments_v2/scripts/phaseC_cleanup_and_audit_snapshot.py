import json, subprocess, tarfile
from pathlib import Path

SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]
PRJ        = "cascade-sql-v4-msu-2026"
OUT_C      = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\raw_logs\gcp_phaseC_multivm_calibration")
OUT_C.mkdir(parents=True, exist_ok=True)

def gc(args):
    return subprocess.run(GCLOUD_INV + args + [f"--project={PRJ}", "--quiet"], capture_output=True, text=True, encoding="utf-8", errors="replace")

vms = [ln.strip().split("\t") for ln in gc(["compute", "instances", "list", "--format=value(name,zone)"]).stdout.splitlines() if ln.strip()]
for name, zone in vms:
    print(f"[SYNC+DEL VM] {name} ({zone})...")
    gc(["compute", "ssh", name, f"--zone={zone}", "--command=tar -czf /tmp/snap.tgz -C /tmp/finops_gce_results . 2>/dev/null || true"])
    tgz = OUT_C / f"_snap_{name}.tar.gz"
    if gc(["compute", "scp", f"{name}:/tmp/snap.tgz", str(tgz), f"--zone={zone}"]).returncode == 0 and tgz.exists() and tgz.stat().st_size > 20:
        with tarfile.open(tgz, "r:gz") as tf:
            tf.extractall(OUT_C)
        tgz.unlink(missing_ok=True)
    gc(["compute", "instances", "delete", name, f"--zone={zone}"])

disks = [ln.strip().split("\t") for ln in gc(["compute", "disks", "list", "--format=value(name,zone)"]).stdout.splitlines() if ln.strip()]
for dname, zone in disks:
    print(f"[DEL DISK] {dname} ({zone})...")
    gc(["compute", "disks", "delete", dname, f"--zone={zone}"])

print("REM_VMS  :", gc(["compute", "instances", "list", "--format=value(name)"]).stdout.strip() or "NONE")
print("REM_DISKS:", gc(["compute", "disks", "list", "--format=value(name)"]).stdout.strip() or "NONE")
print("\n=== [SYNCED PHASE C CSV INVENTORY] ===")
for fp in sorted(OUT_C.glob("*.csv")):
    print(f"  {fp.name:<58} | rows={max(0, len(fp.read_text('utf-8').splitlines())-1):>4}")
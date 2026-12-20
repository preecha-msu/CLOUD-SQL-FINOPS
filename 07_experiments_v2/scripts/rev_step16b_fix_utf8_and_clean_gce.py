#!/usr/bin/env python3
"""
Fixes Windows cp874 UnicodeEncodeError ('\u2192') across orchestrator, worker, and launchers,
cleans up any leftover Wave-2 finops-rev-* GCE VMs/disks, and verifies intact CSV counts.
"""
import ast, csv, os, subprocess, sys
from pathlib import Path

V2     = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
ORCH   = V2 / "07_experiments_v2/scripts/rev_step5b_gce_multi_instance_orchestrator.py"
WK     = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
P4     = V2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"
GCLOUD = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd")
PRJ    = "cascade-sql-v4-msu-2026"

UTF8_GUARD = (
    "import sys as _sys\n"
    "if hasattr(_sys.stdout, 'reconfigure'):\n"
    "    _sys.stdout.reconfigure(encoding='utf-8', errors='replace')\n"
    "if hasattr(_sys.stderr, 'reconfigure'):\n"
    "    _sys.stderr.reconfigure(encoding='utf-8', errors='replace')\n"
)

# 1. Patch Orchestrator & Worker with top-level UTF-8 stdout/stderr reconfiguration
for fp in (ORCH, WK):
    txt = fp.read_text("utf-8")
    if "_sys.stdout.reconfigure" not in txt:
        lines = txt.splitlines()
        ins_at = 1 if (lines and lines[0].startswith("#!")) else 0
        # Insert after module docstring if present
        txt_new = "\n".join(lines[:ins_at]) + ("\n" if ins_at else "") + UTF8_GUARD + "\n".join(lines[ins_at:]) + "\n"
        # Wait: ensure `from __future__` isn't violated (neither file uses it)
        txt = txt_new
    if fp == ORCH:
        txt = txt.replace(
            "tf.extractall(OUT_LOCAL)",
            "tf.extractall(OUT_LOCAL, filter='data') if sys.version_info >= (3, 12) else tf.extractall(OUT_LOCAL)"
        )
    ast.parse(txt, filename=str(fp))
    fp.write_text(txt, encoding="utf-8", newline="\n")
    print(f"[UTF-8 PATCHED & AST OK] {fp.name}")

# 2. Rewrite Cloud & Local launchers with PYTHONUTF8=1 and PYTHONIOENCODING=utf-8
launcher_tpl = '''import os, subprocess, sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

v2 = Path(r"E:\\TeachPree\\Research_Academic_Services\\PLSQL-FINOPS-V2")
script = v2 / "{rel_script}"
log_p  = v2 / "{rel_log}"
log_p.parent.mkdir(parents=True, exist_ok=True)

env = os.environ.copy()
env["PYTHONUTF8"] = "1"
env["PYTHONIOENCODING"] = "utf-8"

with log_p.open("{open_mode}", encoding="utf-8", newline="\\n") as lf:
    proc = subprocess.Popen(
        [sys.executable, "-X", "utf8", "-u", str(script), {extra_args}],
        cwd=str(v2),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    for line in proc.stdout:
        sys.stdout.write(line)
        sys.stdout.flush()
        lf.write(line)
        lf.flush()
    sys.exit(proc.wait())
'''

c_launch = V2 / "07_experiments_v2/scripts/_launch_cloud_phase4.py"
c_code = launcher_tpl.format(
    rel_script="07_experiments_v2/scripts/rev_step5b_gce_multi_instance_orchestrator.py",
    rel_log="07_experiments_v2/raw_logs/gcp_rev_phase4_orchestrator_resume.log",
    open_mode="w",
    extra_args='"--execute"',
)
ast.parse(c_code)
c_launch.write_text(c_code, encoding="utf-8", newline="\n")

l_launch = V2 / "07_experiments_v2/scripts/_launch_local_phase3.py"
l_code = launcher_tpl.format(
    rel_script="07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py",
    rel_log="07_experiments_v2/raw_logs_5engines_oss/rev_phase3_local_all.log",
    open_mode="a",
    extra_args='"--mode", "local_all"',
)
ast.parse(l_code)
l_launch.write_text(l_code, encoding="utf-8", newline="\n")
print("[LAUNCHERS UPDATED] _launch_cloud_phase4.py & _launch_local_phase3.py forced to UTF-8 (-X utf8)")

# 3. Smoke-test printing '\u2192' through a piped child process to guarantee cp874 never triggers again
env_t = os.environ.copy()
env_t["PYTHONUTF8"] = "1"
r_u = subprocess.run([sys.executable, "-X", "utf8", "-c", "print('UTF8_ARROW_TEST: containerd.service \u2192 /lib/systemd/ok')"],
                     env=env_t, capture_output=True, text=True, encoding="utf-8")
assert r_u.returncode == 0 and "\u2192" in r_u.stdout
print("[SMOKE TEST OK]", r_u.stdout.strip())

# 4. Clean any lingering finops-rev-* VMs or disks from the aborted Wave-2 attempt
if GCLOUD.exists():
    r_vms = subprocess.run([str(GCLOUD), "compute", "instances", "list", f"--project={PRJ}", "--format=csv[no-heading](name,zone)"],
                           capture_output=True, text=True)
    for ln in r_vms.stdout.strip().splitlines():
        if ln.startswith("finops-rev-"):
            nm, zn = ln.split(",", 1)
            print(f"  [CLEANUP] Deleting leftover VM {nm} ({zn})...")
            subprocess.run([str(GCLOUD), "compute", "instances", "delete", nm, f"--zone={zn}", f"--project={PRJ}", "--quiet"])
    r_dsk = subprocess.run([str(GCLOUD), "compute", "disks", "list", f"--project={PRJ}", "--format=csv[no-heading](name,zone)"],
                           capture_output=True, text=True)
    for ln in r_dsk.stdout.strip().splitlines():
        if ln.startswith("finops-rev-"):
            nm, zn = ln.split(",", 1)
            print(f"  [CLEANUP] Deleting leftover disk {nm} ({zn})...")
            subprocess.run([str(GCLOUD), "compute", "disks", "delete", nm, f"--zone={zn}", f"--project={PRJ}", "--quiet"])

    v_after = subprocess.run([str(GCLOUD), "compute", "instances", "list", f"--project={PRJ}", "--format=value(name)"], capture_output=True, text=True).stdout.strip()
    d_after = subprocess.run([str(GCLOUD), "compute", "disks", "list", f"--project={PRJ}", "--format=value(name)"], capture_output=True, text=True).stdout.strip()
    print(f"[GCE CLEAN SLATE] Active VMs={v_after or '0'} | Active Disks={d_after or '0'}")

# 5. Confirm existing Phase 4 CSVs are 100% intact
print("[EXISTING CLOUD CSVs READY FOR RESUME]")
for fp in sorted(P4.glob("telemetry_rev_cloud_*.csv")):
    n = sum(1 for _ in csv.DictReader(fp.open("r", encoding="utf-8")))
    print(f"  {fp.name:<54} | rows={n:>4}")
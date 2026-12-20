import os, subprocess, sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
script = v2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
log_p  = v2 / "07_experiments_v2/raw_logs_5engines_oss/rev_phase3_local_all.log"
log_p.parent.mkdir(parents=True, exist_ok=True)

env = os.environ.copy()
env["PYTHONUTF8"] = "1"
env["PYTHONIOENCODING"] = "utf-8"

with log_p.open("a", encoding="utf-8", newline="\n") as lf:
    proc = subprocess.Popen(
        [sys.executable, "-X", "utf8", "-u", str(script), "--mode", "local_all"],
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

import re, subprocess, time
from pathlib import Path

V2         = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
WORKER_P   = V2 / "07_experiments_v2/gcp_cloud_payload/phaseC_remote_vm_worker.py"
SDK_ROOT   = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
BUNDLED_PY = SDK_ROOT / "platform/bundledpython/python.exe"
GCLOUD_PY  = SDK_ROOT / "lib/gcloud.py"
GCLOUD_CMD = SDK_ROOT / "bin/gcloud.CMD"
GCLOUD_INV = [str(BUNDLED_PY), str(GCLOUD_PY)] if (BUNDLED_PY.exists() and GCLOUD_PY.exists()) else [str(GCLOUD_CMD)]
PRJ        = "cascade-sql-v4-msu-2026"

s = WORKER_P.read_text(encoding="utf-8")

# 1. Indentation-safe chmod injection using line-level regex matching exact leading whitespace
if "os.chmod(DATA, 0o777)" not in s:
    s = s.replace(
        "STAGE.mkdir(parents=True, exist_ok=True)",
        "STAGE.mkdir(parents=True, exist_ok=True)\nos.chmod(DATA, 0o777)\nos.chmod(STAGE, 0o777)"
    )

s = re.sub(
    r"^([ \t]*)db_sub\.mkdir\(parents=True, exist_ok=True\)$",
    r"\1db_sub.mkdir(parents=True, exist_ok=True)\n\1os.chmod(db_sub, 0o777)",
    s,
    flags=re.MULTILINE
)

# 2. DuckDB 95M-row OOM guard: use spill-safe ORDER BY acct_id (zone-map ordering) instead of in-RAM ART CREATE INDEX
s = s.replace(
    """CREATE TABLE clean_tx AS
SELECT rec_id, acct_id, CAST(amount AS DECIMAL(18,2)) AS amount, sha256(national_id) AS pii_hash
FROM raw_tx WHERE dirty_bucket >= 5;
DROP TABLE raw_tx;
CREATE INDEX idx_clean_acct ON clean_tx(acct_id);""",
    """CREATE TABLE clean_tx AS
SELECT rec_id, acct_id, CAST(amount AS DECIMAL(18,2)) AS amount, sha256(national_id) AS pii_hash
FROM raw_tx WHERE dirty_bucket >= 5
ORDER BY acct_id;
DROP TABLE raw_tx;"""
)

# 3. ClickHouse memory guard inside 16 GiB container cgroup (prevents exit 137 on 32 GiB host)
if "--max_memory_usage=11000000000" not in s:
    s = s.replace(
        '"clickhouse-client", "--multiquery", "--query"',
        '"clickhouse-client", "--max_memory_usage=11000000000", "--max_bytes_before_external_group_by=6000000000", "--max_bytes_before_external_sort=6000000000", "--multiquery", "--query"'
    )
    s = s.replace(
        '"clickhouse-client", "--query", "SELECT count()',
        '"clickhouse-client", "--max_memory_usage=11000000000", "--query", "SELECT count()'
    )

# 4. Continuous-session parity on PG17 & post-CTAS bulk index build on MySQL/MariaDB
s = s.replace(
    "                    CHECKPOINT;\n                \"\"\")\n                drop_caches()\n                t1 = time.perf_counter()",
    "                    CHECKPOINT;\n                \"\"\")\n                t1 = time.perf_counter()"
)
s = s.replace(
    "                    CREATE TABLE clean_tx (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), pii_hash CHAR(64), INDEX idx_acct (acct_id))\n                    AS SELECT rec_id, acct_id, amount, CAST(SHA2(national_id, 256) AS CHAR(64)) AS pii_hash FROM raw_tx WHERE dirty_bucket >= 5;",
    "                    CREATE TABLE clean_tx (rec_id BIGINT PRIMARY KEY, acct_id BIGINT, amount DECIMAL(18,2), pii_hash CHAR(64))\n                    AS SELECT rec_id, acct_id, amount, CAST(SHA2(national_id, 256) AS CHAR(64)) AS pii_hash FROM raw_tx WHERE dirty_bucket >= 5;\n                    CREATE INDEX idx_acct ON clean_tx (acct_id);"
)

# AST verification BEFORE writing!
compile(s, str(WORKER_P), "exec")
WORKER_P.write_text(s, encoding="utf-8", newline="\n")
print("[AST VERIFIED] Local phaseC_remote_vm_worker.py updated cleanly with zero indentation errors!")

# 5. Hot-push patched worker to all 4 running VMs while they are in boot/docker-pull phase
TARGETS = [
    ("N2D_ZB", "finops-c-n2d-zb", "asia-southeast1-b"),
    ("N2D_ZC", "finops-c-n2d-zc", "asia-southeast1-c"),
    ("N2_ZB",  "finops-c-n2-zb",  "asia-southeast1-b"),
    ("E2_ZB",  "finops-c-e2-zb",  "asia-southeast1-b"),
]

pending = list(TARGETS)
for wave in range(1, 25):
    if not pending:
        break
    still_waiting = []
    for tag, vm, zone in pending:
        # Check if bench job already started; if not yet started, overwrite /tmp/phaseC_worker.py safely
        chk = subprocess.run(
            GCLOUD_INV + ["compute", "ssh", vm, f"--zone={zone}", f"--project={PRJ}", "--quiet",
                          "--command=pgrep -f phaseC_worker.py >/dev/null && echo ALREADY_RUNNING || echo SAFE_TO_PATCH"],
            capture_output=True, text=True
        )
        if chk.returncode != 0:
            print(f"  [Wave {wave}] {tag} ({vm}) SSH warming up... retrying in 8s")
            still_waiting.append((tag, vm, zone))
            continue
        status = chk.stdout.strip().splitlines()[-1] if chk.stdout.strip() else ""
        if "ALREADY_RUNNING" in status:
            print(f"  [WARN] {tag} ({vm}) already launched phaseC_worker.py before hotfix (Suite C1/C2 unaffected; only 100M E2E needs OOM guard).")
        else:
            scp = subprocess.run(
                GCLOUD_INV + ["compute", "scp", str(WORKER_P), f"{vm}:/tmp/phaseC_worker.py", f"--zone={zone}", f"--project={PRJ}", "--quiet"],
                capture_output=True, text=True
            )
            if scp.returncode == 0:
                # Re-push once more after 4s in case orchestrator's initial scp landed right after ours
                time.sleep(4)
                subprocess.run(
                    GCLOUD_INV + ["compute", "scp", str(WORKER_P), f"{vm}:/tmp/phaseC_worker.py", f"--zone={zone}", f"--project={PRJ}", "--quiet"],
                    capture_output=True, text=True
                )
                print(f"  [HOT-PATCHED OK] {tag} ({vm}) received OOM-guarded /tmp/phaseC_worker.py prior to bench start!")
            else:
                still_waiting.append((tag, vm, zone))
    pending = still_waiting
    if pending:
        time.sleep(8)

print("\n[HOTFIX COMPLETE] Keep PowerShell Window #1 running until [ZERO-LEAK VERIFIED] appears!")
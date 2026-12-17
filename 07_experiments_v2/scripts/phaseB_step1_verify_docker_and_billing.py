import json, subprocess
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
GCLOUD = r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.CMD"

man_p = V2 / "07_experiments_v2/raw_logs/gcp_dual_arch/GCE_N2D_AMD_PDSSD/VERSION_PARITY_MANIFEST.json"
if man_p.exists():
    print("=== [1] Existing GCE VERSION_PARITY_MANIFEST.json ===")
    print(man_p.read_text("utf-8")[:1500])

print("\n=== [2] Live Docker @sha256 Patch Versions & Stock WAL/Redo Defaults ===")
cmds = [
    ("PG17",       ["docker", "run", "--rm", "postgres@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7", "postgres", "--version"]),
    ("MYSQL84",    ["docker", "run", "--rm", "mysql@sha256:c36050afdca850f23cef85703f84c7531a5ae155a11b5ee1c60acb09937c4084", "mysqld", "--version"]),
    ("MARIADB123", ["docker", "run", "--rm", "mariadb@sha256:627879448e584e4483ca080e2278c504e222324a745185b4e313a4e9a5ae3bba", "mariadbd", "--version"]),
    ("CLICKHOUSE", ["docker", "run", "--rm", "clickhouse/clickhouse-server@sha256:676c877c6fac3ad6aa3fd6c27fa0bf7aae3fd5acfd58fa4fc4fb76af6736da28", "clickhouse-server", "--version"]),
    ("DUCKDB",     ["docker", "run", "--rm", "finops/duckdb-locked:v2", "python3", "-c", "import duckdb; con=duckdb.connect(); print(duckdb.__version__, con.execute('PRAGMA version').fetchall())"]),
]
for k, c in cmds:
    r = subprocess.run(c, capture_output=True, text=True)
    line = (r.stdout.strip() or r.stderr.strip()).splitlines()
    print(f"  {k:<11}: {line[0] if line else 'ERR'}")

print("\n=== [3] GCP Project Billing Account & BigQuery Billing Export Check ===")
r_bill = subprocess.run([GCLOUD, "billing", "projects", "describe", "cascade-sql-v4-msu-2026", "--format=json"], capture_output=True, text=True)
print("  Billing Info:", r_bill.stdout.strip() or r_bill.stderr.strip()[:400])
r_bq = subprocess.run([GCLOUD, "alpha", "bq", "datasets", "list", "--project=cascade-sql-v4-msu-2026", "--format=json"], capture_output=True, text=True)
print("  BQ Datasets :", (r_bq.stdout.strip() or "none")[:300])
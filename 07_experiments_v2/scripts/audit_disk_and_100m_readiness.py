import json, shutil
from pathlib import Path
import oracledb, psycopg, pymysql

V2  = Path(__file__).resolve().parents[2]
cfg = json.loads((V2 / "07_experiments_v2/scripts/v2_engines_config.json").read_text(encoding="utf-8"))

print("=== [1/3] Physical Drive Free Space Audit (C:, D:, E:) ===")
drive_free = {}
for drv in ["C:\\", "D:\\", "E:\\"]:
    if Path(drv).exists():
        u = shutil.disk_usage(drv)
        free_gb  = u.free / (1024**3)
        total_gb = u.total / (1024**3)
        used_pct = (u.used / u.total) * 100.0
        drive_free[drv[0]] = free_gb
        print(f"  Drive {drv} -> Free: {free_gb:7.2f} GB / Total: {total_gb:7.2f} GB ({used_pct:5.1f}% used)")

print("\n=== [2/3] Active Storage Paths Across All 4 Database Engines ===")
with oracledb.connect(user="finops_bench_v2", password="FinOps2026_V2", dsn=cfg["oracle_dsn"]) as ocon:
    with ocon.cursor() as cur:
        cur.execute("SELECT default_tablespace FROM user_users")
        tbs = cur.fetchone()[0]
        cur.execute("SELECT NVL(SUM(bytes),0)/1048576 FROM user_segments")
        ora_mb = float(cur.fetchone()[0])
print(f"  [ORACLE 18c]  Default Tablespace = {tbs:<10} | Current V2 Segment Usage = {ora_mb:6.2f} MB (Home on D:\\)")

pg_dsn = "host=127.0.0.1 port=5432 user=postgres password=FinOps2026_Bench dbname=finops_bench_v2"
with psycopg.connect(pg_dsn) as pgc:
    pg_dir = pgc.execute("SHOW data_directory").fetchone()[0]
    pg_mb  = float(pgc.execute("SELECT pg_database_size('finops_bench_v2')/1048576.0").fetchone()[0])
print(f"  [POSTGRES 17] data_directory     = {pg_dir} | Current V2 DB Size = {pg_mb:6.2f} MB")

with pymysql.connect(host="127.0.0.1", port=cfg["mysql_port"], user="root", password="", database="finops_bench_v2") as myc:
    with myc.cursor() as cur:
        cur.execute("SELECT @@datadir")
        my_dir = cur.fetchone()[0]
        cur.execute("SELECT ROUND(SUM(data_length+index_length)/1048576,2) FROM information_schema.tables WHERE table_schema='finops_bench_v2'")
        my_mb = float(cur.fetchone()[0] or 0.0)
print(f"  [MYSQL 8.4.9] datadir            = {my_dir} | Current V2 DB Size = {my_mb:6.2f} MB")

dk_path = Path(cfg["duckdb_path"])
dk_mb   = dk_path.stat().st_size / 1048576.0 if dk_path.exists() else 0.0
print(f"  [DUCKDB 2.0]  db_file            = {dk_path} | Current V2 File Size = {dk_mb:6.2f} MB")

print("\n=== [3/3] 10M / 50M / 100M Feasibility & Tablespace Routing Verdict ===")
e_free = drive_free.get("E", 0.0)
d_free = drive_free.get("D", 0.0)
c_free = drive_free.get("C", 0.0)
print(f"  Estimated Peak Disk Needed (Sequential Tier-Reuse): 10M=~9 GB | 50M=~42 GB | 100M=~82 GB")
if e_free >= 90.0:
    print("  [READY FOR LOCAL 100M] Drive E: has >= 90 GB free! (Can route Oracle BIGFILE & PG tablespace to E: if C:/D: are tight)")
elif (e_free + d_free) >= 90.0:
    print("  [READY WITH SPLIT ROUTING] Combined D: + E: >= 90 GB free (Keep Oracle on D:, PG/MySQL/DuckDB/CSV on E:)")
elif e_free >= 45.0:
    print("  [RECOMMENDED SPLIT] Run 10M & 50M locally on E:, and execute full 10M/50M/100M 4-engine tier on GCP 500GB pd-ssd!")
else:
    print("  [TIGHT LOCAL DISK] Run 10M locally, and execute 50M/100M on GCP n2-standard-8 (500GB pd-ssd)!")
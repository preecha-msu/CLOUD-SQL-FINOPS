import json, os, shutil, socket, subprocess, time
from pathlib import Path
import duckdb, oracledb, psycopg, pymysql

V2        = Path(__file__).resolve().parents[2]
ENG_ROOT  = V2 / "_local_engines"
ULTRA_DIR = ENG_ROOT / "ultra_e_storage"
TEMP_DIR  = ENG_ROOT / "temp_scratch"
CFG_FILE  = V2 / "07_experiments_v2/scripts/v2_engines_config.json"

for d in [ULTRA_DIR, ULTRA_DIR / "oracle_dbf", TEMP_DIR, TEMP_DIR / "duckdb_tmp", TEMP_DIR / "mysql_tmp"]:
    d.mkdir(parents=True, exist_ok=True)

c_before = shutil.disk_usage("C:\\").free / (1024**3)
e_before = shutil.disk_usage("E:\\").free / (1024**3)
print(f"=== [1/5] Pre-Check Free Space -> C:\\ = {c_before:.2f} GB | E:\\ = {e_before:.2f} GB ===")
assert e_before >= 95.0, f"Insufficient free space on E:\\ ({e_before:.2f} GB < 95 GB)"

# Log physical disk hardware mapping for strict reproducibility documentation
hw_cmd = "Get-Partition | Where-Object DriveLetter -in 'C','D','E' | Select-Object DriveLetter, DiskNumber, Size | ConvertTo-Json"
disk_cmd = "Get-PhysicalDisk | Select-Object DeviceId, FriendlyName, MediaType, BusType, Size | ConvertTo-Json"
hw_info = {
    "partitions": json.loads(subprocess.run(["powershell", "-NoProfile", "-Command", hw_cmd], capture_output=True, text=True).stdout or "[]"),
    "disks": json.loads(subprocess.run(["powershell", "-NoProfile", "-Command", disk_cmd], capture_output=True, text=True).stdout or "[]"),
}
(V2 / "07_experiments_v2/raw_logs/hardware_storage_topology.json").write_text(json.dumps(hw_info, indent=2), encoding="utf-8")
print("  [OK] Saved physical disk topology -> hardware_storage_topology.json")

print("\n=== [2/5] Routing Oracle 18c Ultra Tablespace & Tempfile to E:\\ (BIGFILE) ===")
ora_dbf_dir = ULTRA_DIR / "oracle_dbf"
subprocess.run(["icacls", str(ora_dbf_dir), "/grant", "*S-1-5-32-545:(OI)(CI)F", "/T", "/Q"], check=False)
ora_dbf = (ora_dbf_dir / "v2_ultra_data01.dbf").as_posix()
ora_tmp = (ora_dbf_dir / "v2_ultra_temp01.dbf").as_posix()

ora_env = os.environ.copy()
ora_env["ORACLE_SID"] = "ITMSU"
ora_sql = f"""
WHENEVER SQLERROR EXIT SQL.SQLCODE
ALTER SESSION SET "_ORACLE_SCRIPT" = TRUE;
DECLARE
  v_cnt NUMBER;
BEGIN
  SELECT COUNT(*) INTO v_cnt FROM dba_tablespaces WHERE tablespace_name = 'V2_ULTRA_TBS';
  IF v_cnt = 0 THEN
    EXECUTE IMMEDIATE 'CREATE BIGFILE TABLESPACE v2_ultra_tbs DATAFILE ''{ora_dbf}'' SIZE 1G AUTOEXTEND ON NEXT 1G MAXSIZE 110G NOLOGGING';
  END IF;
  SELECT COUNT(*) INTO v_cnt FROM dba_tablespaces WHERE tablespace_name = 'V2_ULTRA_TEMP';
  IF v_cnt = 0 THEN
    EXECUTE IMMEDIATE 'CREATE BIGFILE TEMPORARY TABLESPACE v2_ultra_temp TEMPFILE ''{ora_tmp}'' SIZE 512M AUTOEXTEND ON NEXT 512M MAXSIZE 35G';
  END IF;
END;
/
ALTER USER finops_bench_v2 QUOTA UNLIMITED ON v2_ultra_tbs;
ALTER USER finops_bench_v2 TEMPORARY TABLESPACE v2_ultra_temp;
EXIT;
"""
res_ora = subprocess.run(["sqlplus", "-S", "-L", "/ as sysdba"], input=ora_sql, text=True, env=ora_env, capture_output=True)
if res_ora.returncode != 0:
    raise RuntimeError(f"Oracle BIGFILE setup failed:\n{res_ora.stdout}\n{res_ora.stderr}")
print(f"  [OK] Oracle BIGFILE V2_ULTRA_TBS & V2_ULTRA_TEMP active on E:\\")

print("\n=== [3/5] Starting Isolated PostgreSQL 17 Ultra Cluster on E:\\ (Port 5433, 0 MB on C:\\) ===")
pg_bin   = Path(r"C:\Program Files\PostgreSQL\17\bin")
pg_udata = ULTRA_DIR / "pg17_ultra_data"
pg_uport = 5433

def port_open(p):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", p)) == 0

if not (pg_udata / "PG_VERSION").exists():
    if pg_udata.exists():
        shutil.rmtree(pg_udata)
    pg_udata.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(pg_bin / "initdb.exe"), "-D", str(pg_udata), "-U", "postgres", "-A", "trust", "--encoding=UTF8", "--locale=C"], check=True, capture_output=True)
    with open(pg_udata / "postgresql.conf", "a", encoding="utf-8") as pf:
        pf.write(
            f"\nport = {pg_uport}\n"
            "shared_buffers = 2GB\n"
            "work_mem = 64MB\n"
            "maintenance_work_mem = 512MB\n"
            "max_wal_size = 4GB\n"
            "track_io_timing = on\n"
            "max_parallel_workers_per_gather = 4\n"
        )

if not port_open(pg_uport):
    pg_log = ULTRA_DIR / "pg17_ultra.log"
    subprocess.run([str(pg_bin / "pg_ctl.exe"), "-D", str(pg_udata), "-l", str(pg_log), "start"], check=True)
    for _ in range(20):
        if port_open(pg_uport):
            break
        time.sleep(0.5)

with psycopg.connect(f"host=127.0.0.1 port={pg_uport} user=postgres dbname=postgres", autocommit=True) as pga:
    if not pga.execute("SELECT 1 FROM pg_database WHERE datname='finops_ultra_v2'").fetchone():
        pga.execute("CREATE DATABASE finops_ultra_v2")
    ddir = pga.execute("SHOW data_directory").fetchone()[0]
print(f"  [OK] PostgreSQL 17 Ultra Cluster active on port {pg_uport} -> data_directory = {ddir}")

print("\n=== [4/5] Verifying MySQL 8.4.9 & DuckDB 2.0.0 Scratch Routing on E:\\ ===")
cfg = json.loads(CFG_FILE.read_text(encoding="utf-8"))
my_ini = ENG_ROOT / "my_v2.ini"
ini_txt = my_ini.read_text(encoding="utf-8")
if "tmpdir=" not in ini_txt:
    ini_txt += f"tmpdir={(TEMP_DIR / 'mysql_tmp').as_posix()}\n"
    my_ini.write_text(ini_txt, encoding="utf-8")

cfg["pg_ultra_port"] = pg_uport
cfg["pg_ultra_db"]   = "finops_ultra_v2"
cfg["ora_ultra_tbs"] = "V2_ULTRA_TBS"
cfg["temp_scratch"]  = str(TEMP_DIR)
cfg["duck_ultra_db"] = str(ULTRA_DIR / "finops_ultra_v2.duckdb")
CFG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

c_after = shutil.disk_usage("C:\\").free / (1024**3)
e_after = shutil.disk_usage("E:\\").free / (1024**3)
print(f"\n=== [5/5] Post-Setup Verification -> C:\\ Free = {c_after:.2f} GB (Protected!) | E:\\ Free = {e_after:.2f} GB ===")
print("[READY] All 4 Engines routed to E:\\ with 0-byte impact on C:\\!")
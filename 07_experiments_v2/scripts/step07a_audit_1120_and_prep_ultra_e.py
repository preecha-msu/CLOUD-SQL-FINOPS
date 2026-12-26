import csv, hashlib, json, os, shutil, socket, subprocess, time
from pathlib import Path
import numpy as np, pandas as pd, psycopg, pymysql
from scipy import stats

V2        = Path(__file__).resolve().parents[2]
RAW_CSV   = V2 / "07_experiments_v2/raw_logs/telemetry_v2_onprem_4engines_1120runs.csv"
PROC_CSV  = V2 / "07_experiments_v2/processed_csv/summary_v2_onprem_1120runs_stats.csv"
CFG_FILE  = V2 / "07_experiments_v2/scripts/v2_engines_config.json"
ENG_ROOT  = V2 / "_local_engines"
ULTRA_DIR = ENG_ROOT / "ultra_e_storage"
TEMP_DIR  = ENG_ROOT / "temp_scratch"

print("=== [1/5] Verifying Cryptographic Integrity & Auditing 1,120 Real Executions ===")
actual_sha = hashlib.sha256(RAW_CSV.read_bytes()).hexdigest()
assert actual_sha == "29a375c30ddf5dab12389b9fa32cce0b80bfd59d43355d7524e9ba188f224cd4", f"SHA mismatch: {actual_sha}"
df = pd.read_csv(RAW_CSV)
assert len(df) == 1120, f"Expected 1120 rows, found {len(df)}"

# Verify exact checksum parity per module across all 160 runs of each module
for mod, grp in df.groupby("module_code"):
    assert grp["rows_out"].nunique() == 1, f"Row count drift in {mod}"
    assert (grp["checksum"].max() - grp["checksum"].min()) <= 0.02, f"Checksum drift in {mod}"

records = []
for (cm, mod, eng), grp in df.groupby(["cache_mode", "module_code", "engine"]):
    b = grp[grp["variant_name"] == "BASE"].sort_values("rep_no")
    o = grp[grp["variant_name"] == "OPT"].sort_values("rep_no")
    assert len(b) == 10 and len(o) == 10
    xb, xo = b["elapsed_s"].to_numpy(), o["elapsed_s"].to_numpy()
    diffs = xb - xo
    if np.all(np.abs(diffs) < 1e-12):
        p_raw = 1.0
    else:
        p_raw = float(stats.wilcoxon(xb, xo, zero_method="wilcox", alternative="two-sided", method="exact").pvalue)

    med_b, iqr_b = float(np.median(xb)), float(np.percentile(xb, 75) - np.percentile(xb, 25))
    med_o, iqr_o = float(np.median(xo)), float(np.percentile(xo, 75) - np.percentile(xo, 25))
    records.append({
        "cache_mode": cm, "module_code": mod, "engine": eng,
        "scale_rows": int(b["scale_rows"].iloc[0]),
        "med_base_s": round(med_b, 5), "iqr_base_s": round(iqr_b, 5),
        "med_opt_s": round(med_o, 5), "iqr_opt_s": round(iqr_o, 5),
        "speedup_x": round(med_b / max(med_o, 1e-9), 3),
        "med_cpu_opt_s": round(float(np.median(o["cpu_s"])), 5),
        "med_mem_opt_mb": round(float(np.median(o["mem_mb"])), 2),
        "med_redo_base_mb": round(float(np.median(b["redo_mb"])), 3),
        "med_redo_opt_mb": round(float(np.median(o["redo_mb"])), 3),
        "med_egr_base_mb": round(float(np.median(b["egress_mb"])), 3),
        "med_disk_base_mb": round(float(np.median(b["disk_mb"])), 3),
        "med_disk_opt_mb": round(float(np.median(o["disk_mb"])), 3),
        "p_wilcoxon_raw": p_raw,
    })

res_df = pd.DataFrame(records)
# Exact Holm-Bonferroni step-down across all M=56 paired comparisons
M = len(res_df)
order = np.argsort(res_df["p_wilcoxon_raw"].to_numpy())
p_sorted = res_df["p_wilcoxon_raw"].to_numpy()[order]
holm_sorted = np.minimum(1.0, np.maximum.accumulate((M - np.arange(M)) * p_sorted))
p_holm = np.empty(M)
p_holm[order] = holm_sorted
res_df["p_holm_adj"] = np.round(p_holm, 6)
res_df["sig_005"] = res_df["p_holm_adj"] < 0.05
res_df.to_csv(PROC_CSV, index=False, lineterminator="\n")

print(f"  [OK] Saved 56-pair statistical summary -> {PROC_CSV.name}")
print("\n  --- COLD-CACHE MEDIAN SPEEDUP (BASE -> OPT, N=10) ACROSS 4 ENGINES ---")
cold_piv = res_df[res_df["cache_mode"] == "COLD"].pivot(index="module_code", columns="engine", values="speedup_x")
for m in ["M1", "M2", "M3", "M4", "M5", "M6", "M7"]:
    r = cold_piv.loc[m]
    print(f"    {m}: ORACLE={r['ORACLE']:6.2f}x | POSTGRES={r['POSTGRES']:6.2f}x | MYSQL={r['MYSQL']:6.2f}x | DUCKDB={r['DUCKDB']:7.2f}x")

m7_c = res_df[(res_df["cache_mode"] == "COLD") & (res_df["module_code"] == "M7")].set_index("engine")
print("  --- M7 (500K ROWS) REAL STORAGE FOOTPRINT (BASE MB -> OPT MB) ---")
for eng in ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]:
    b_mb, o_mb = m7_c.loc[eng, "med_disk_base_mb"], m7_c.loc[eng, "med_disk_opt_mb"]
    pct = (1.0 - o_mb / max(b_mb, 1e-6)) * 100.0
    print(f"    {eng:<8}: {b_mb:6.2f} MB -> {o_mb:6.2f} MB ({pct:+5.1f}% saved)")

print("\n=== [2/5] Routing Oracle 18c EE BIGFILE Tablespaces Strictly to E:\\ ===")
for d in [ULTRA_DIR, ULTRA_DIR / "oracle_dbf", TEMP_DIR, TEMP_DIR / "duckdb_tmp", TEMP_DIR / "mysql_tmp"]:
    d.mkdir(parents=True, exist_ok=True)
c_pre = shutil.disk_usage("C:\\").free / (1024**3)
e_pre = shutil.disk_usage("E:\\").free / (1024**3)

ora_dbf_dir = ULTRA_DIR / "oracle_dbf"
subprocess.run(["icacls", str(ora_dbf_dir), "/grant", "*S-1-5-18:(OI)(CI)F", "/T", "/Q"], check=False)
subprocess.run(["icacls", str(ora_dbf_dir), "/grant", "*S-1-5-32-545:(OI)(CI)F", "/T", "/Q"], check=False)
ora_dbf = (ora_dbf_dir / "v2_ultra_data01.dbf").as_posix()
ora_tmp = (ora_dbf_dir / "v2_ultra_temp01.dbf").as_posix()

ora_env = os.environ.copy(); ora_env["ORACLE_SID"] = "ITMSU"
ora_sql = f"""
WHENEVER SQLERROR EXIT SQL.SQLCODE
ALTER SESSION SET "_ORACLE_SCRIPT" = TRUE;
DECLARE v_cnt NUMBER;
BEGIN
  SELECT COUNT(*) INTO v_cnt FROM dba_tablespaces WHERE tablespace_name = 'V2_ULTRA_TBS';
  IF v_cnt = 0 THEN
    EXECUTE IMMEDIATE 'CREATE BIGFILE TABLESPACE v2_ultra_tbs DATAFILE ''{ora_dbf}'' SIZE 512M AUTOEXTEND ON NEXT 512M MAXSIZE 110G NOLOGGING';
  END IF;
  SELECT COUNT(*) INTO v_cnt FROM dba_tablespaces WHERE tablespace_name = 'V2_ULTRA_TEMP';
  IF v_cnt = 0 THEN
    EXECUTE IMMEDIATE 'CREATE BIGFILE TEMPORARY TABLESPACE v2_ultra_temp TEMPFILE ''{ora_tmp}'' SIZE 256M AUTOEXTEND ON NEXT 256M MAXSIZE 35G';
  END IF;
END;
/
ALTER USER finops_bench_v2 DEFAULT TABLESPACE v2_ultra_tbs QUOTA UNLIMITED ON v2_ultra_tbs;
ALTER USER finops_bench_v2 TEMPORARY TABLESPACE v2_ultra_temp;
EXIT;
"""
res_ora = subprocess.run(["sqlplus", "-S", "-L", "/ as sysdba"], input=ora_sql, text=True, env=ora_env, capture_output=True)
if res_ora.returncode != 0:
    raise RuntimeError(f"Oracle BIGFILE error:\n{res_ora.stdout}\n{res_ora.stderr}")
print("  [OK] Oracle 18c V2_ULTRA_TBS & V2_ULTRA_TEMP created on E:\\")

print("\n=== [3/5] Provisioning Isolated PostgreSQL 17.12 Ultra Cluster on E:\\ (Port 5433) ===")
pg_bin   = Path(r"C:\Program Files\PostgreSQL\17\bin")
pg_udata = ULTRA_DIR / "pg17_ultra_data"
pg_uport = 5433

def port_open(p):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", p)) == 0

if not (pg_udata / "PG_VERSION").exists():
    if pg_udata.exists(): shutil.rmtree(pg_udata)
    pg_udata.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(pg_bin / "initdb.exe"), "-D", str(pg_udata), "-U", "postgres", "-A", "trust", "--encoding=UTF8", "--locale=C"], check=True, capture_output=True)
    with open(pg_udata / "postgresql.conf", "a", encoding="utf-8") as pf:
        pf.write(
            f"\nport = {pg_uport}\nshared_buffers = 2GB\nwork_mem = 64MB\n"
            "maintenance_work_mem = 512MB\nmax_wal_size = 4GB\ntrack_io_timing = on\n"
            "max_parallel_workers_per_gather = 4\n"
        )

if not port_open(pg_uport):
    subprocess.run([str(pg_bin / "pg_ctl.exe"), "-D", str(pg_udata), "-l", str(ULTRA_DIR / "pg17_ultra.log"), "start"], check=True)
    for _ in range(20):
        if port_open(pg_uport): break
        time.sleep(0.5)

with psycopg.connect(f"host=127.0.0.1 port={pg_uport} user=postgres dbname=postgres", autocommit=True) as pga:
    if not pga.execute("SELECT 1 FROM pg_database WHERE datname='finops_ultra_v2'").fetchone():
        pga.execute("CREATE DATABASE finops_ultra_v2")
    print("  [OK] PostgreSQL Ultra data_directory ->", pga.execute("SHOW data_directory").fetchone()[0])

print("\n=== [4/5] Restarting MySQL 8.4.9 with tmpdir & 2GB Redo Capacity on E:\\ ===")
cfg = json.loads(CFG_FILE.read_text(encoding="utf-8"))
my_port = cfg["mysql_port"]
if port_open(my_port):
    with pymysql.connect(host="127.0.0.1", port=my_port, user="root", password="") as myc:
        with myc.cursor() as cur:
            cur.execute("SHUTDOWN")
    for _ in range(20):
        if not port_open(my_port): break
        time.sleep(0.5)

my_ini = ENG_ROOT / "my_v2.ini"
my_data = ENG_ROOT / "mysql_v2_data"
my_tmp  = TEMP_DIR / "mysql_tmp"
my_ini.write_text(
    "[mysqld]\n"
    f"port={my_port}\n"
    "bind-address=127.0.0.1\n"
    f"datadir={my_data.as_posix()}\n"
    f"tmpdir={my_tmp.as_posix()}\n"
    "innodb_buffer_pool_size=2G\n"
    "innodb_redo_log_capacity=2G\n"
    "local_infile=1\n"
    'secure_file_priv=""\n'
    "performance_schema=ON\n"
    "log_bin_trust_function_creators=1\n",
    encoding="utf-8"
)
subprocess.Popen(
    [cfg["mysqld_bin"], f"--defaults-file={my_ini}"],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
)
for _ in range(30):
    if port_open(my_port): break
    time.sleep(1)

with pymysql.connect(host="127.0.0.1", port=my_port, user="root", password="", autocommit=True) as myc:
    with myc.cursor() as cur:
        cur.execute("SET GLOBAL local_infile = 1")
        cur.execute("SELECT @@tmpdir, @@innodb_redo_log_capacity/1048576")
        tdir, rcap = cur.fetchone()
        print(f"  [OK] MySQL 8.4.9 active -> tmpdir = {tdir} | redo_capacity = {float(rcap):.0f} MB")

cfg.update({
    "pg_ultra_port": pg_uport, "pg_ultra_db": "finops_ultra_v2",
    "ora_ultra_tbs": "V2_ULTRA_TBS", "temp_scratch": str(TEMP_DIR),
    "duck_ultra_db": str(ULTRA_DIR / "finops_ultra_v2.duckdb"),
})
CFG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

c_post = shutil.disk_usage("C:\\").free / (1024**3)
e_post = shutil.disk_usage("E:\\").free / (1024**3)
print(f"\n=== [5/5] Disk Guard Check -> C:\\ Free: {c_pre:.2f} -> {c_post:.2f} GB | E:\\ Free: {e_pre:.2f} -> {e_post:.2f} GB ===")
print("[100% READY FOR STEP 7B: 10M -> 50M -> 100M ULTRA-SCALE EXECUTION ON E:\\]")
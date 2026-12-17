import csv
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
OUT_DIR = V2 / "07_experiments_v2/raw_logs_5engines_oss"
p = V2 / "07_experiments_v2/scripts/phaseB_step2_run_local_fair_baselines_and_forensics.py"
s = p.read_text(encoding="utf-8")

# 1. Seed verified PG17 checkpoint CSV from the 8 completed runs so we resume directly at MYSQL84 & MARIADB123
f_m4 = OUT_DIR / "telemetry_phaseB_stock_wal_and_fair_m4_full_ddl.csv"
pg_done = [
    {"engine": "PG17", "wal_mode": "TRUE_STOCK_DEFAULT", "kernel_wal_param": "1GB", "dirty_pct": 5,  "pattern": "INPLACE_CHUNKED_50K_WITH_IDX",  "elapsed_s": 13.77, "wal_redo_mib": 1005.9, "verify": "1900267|4767104899.11"},
    {"engine": "PG17", "wal_mode": "TRUE_STOCK_DEFAULT", "kernel_wal_param": "1GB", "dirty_pct": 5,  "pattern": "CTAS_PLUS_PK_IDX_ANALYZE_SWAP", "elapsed_s": 2.96,  "wal_redo_mib": 377.5,  "verify": "1900267|4767104899.11"},
    {"engine": "PG17", "wal_mode": "TUNED_4GIB",         "kernel_wal_param": "4GB", "dirty_pct": 1,  "pattern": "INPLACE_CHUNKED_50K_WITH_IDX",  "elapsed_s": 14.06, "wal_redo_mib": 1005.8, "verify": "1980059|4967752044.83"},
    {"engine": "PG17", "wal_mode": "TUNED_4GIB",         "kernel_wal_param": "4GB", "dirty_pct": 1,  "pattern": "CTAS_PLUS_PK_IDX_ANALYZE_SWAP", "elapsed_s": 3.32,  "wal_redo_mib": 393.2,  "verify": "1980059|4967752044.83"},
    {"engine": "PG17", "wal_mode": "TUNED_4GIB",         "kernel_wal_param": "4GB", "dirty_pct": 5,  "pattern": "INPLACE_CHUNKED_50K_WITH_IDX",  "elapsed_s": 13.56, "wal_redo_mib": 978.8,  "verify": "1900267|4767104899.11"},
    {"engine": "PG17", "wal_mode": "TUNED_4GIB",         "kernel_wal_param": "4GB", "dirty_pct": 5,  "pattern": "CTAS_PLUS_PK_IDX_ANALYZE_SWAP", "elapsed_s": 3.21,  "wal_redo_mib": 377.5,  "verify": "1900267|4767104899.11"},
    {"engine": "PG17", "wal_mode": "TUNED_4GIB",         "kernel_wal_param": "4GB", "dirty_pct": 20, "pattern": "INPLACE_CHUNKED_50K_WITH_IDX",  "elapsed_s": 12.28, "wal_redo_mib": 884.3,  "verify": "1599999|4013781005.43"},
    {"engine": "PG17", "wal_mode": "TUNED_4GIB",         "kernel_wal_param": "4GB", "dirty_pct": 20, "pattern": "CTAS_PLUS_PK_IDX_ANALYZE_SWAP", "elapsed_s": 2.78,  "wal_redo_mib": 318.2,  "verify": "1599999|4013781005.43"},
]
if not f_m4.exists():
    with f_m4.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(pg_done[0].keys()))
        w.writeheader(); w.writerows(pg_done)

# 2. Add --secure-file-priv= to both MySQL/MariaDB docker run invocations & widen wait_my timeout to 240s
s = s.replace("for _ in range(120):", "for _ in range(240):")
s = s.replace(
    '"--local-infile=1", "--innodb-buffer-pool-size=10649M"',
    '"--local-infile=1", "--secure-file-priv=", "--innodb-buffer-pool-size=10649M"'
)
s = s.replace(
    '"--local-infile=1", "--innodb-buffer-pool-size=4G"',
    '"--local-infile=1", "--secure-file-priv=", "--innodb-buffer-pool-size=4G"'
)

# 3. Load checkpointed PG17 rows and skip already-completed engines in EXP B1/B2b
old_loop_hdr = 'm4_rows_out = []\n\nfor eng in ["PG17", "MYSQL84", "MARIADB123"]:'
new_loop_hdr = '''f_m4_chk = OUT_DIR / "telemetry_phaseB_stock_wal_and_fair_m4_full_ddl.csv"
m4_rows_out = list(csv.DictReader(f_m4_chk.read_text("utf-8").splitlines())) if f_m4_chk.exists() else []
done_m4_engs = {r["engine"] for r in m4_rows_out}

for eng in [e for e in ["PG17", "MYSQL84", "MARIADB123"] if e not in done_m4_engs]:'''
if old_loop_hdr in s:
    s = s.replace(old_loop_hdr, new_loop_hdr)

compile(s, str(p), "exec")
p.write_text(s, encoding="utf-8")
print("[PATCHED OK] Added --secure-file-priv='', 240s init timeout, and PG17 checkpoint resume.")
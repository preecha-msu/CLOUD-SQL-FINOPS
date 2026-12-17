#!/usr/bin/env python3
"""
Crash-Safe Ultra-Scale Big Data Campaign:
- S = 10,000  (10,000,000 rows  /  2,500,000 JSON docs)
- S = 50,000  (50,000,000 rows  / 12,500,000 JSON docs)
- S = 100,000 (100,000,000 rows / 25,000,000 JSON docs)
Checkpoints every single execution immediately to DB and CSV on Drive E:.
Resumes automatically from the exact last completed run if interrupted.
"""
import csv, os, time
import oracledb

BAR = chr(124)
ROOT = "E:/TeachPree/Research_Academic_Services/PLSQL-FINOPS-V2"
LOG_FILE = os.path.join(ROOT, "06_experiments_results/raw_logs/campaign_ultrascale_100m.log")
CSV_FILE = os.path.join(ROOT, "06_experiments_results/raw_logs/telemetry_ultrascale_100m.csv")
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

def log_print(msg: str):
    print(msg, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")

FINOPS_PWD = None
for cand in ["FinOps2026#Bench", "FinOps2026_Bench"]:
    try:
        c = oracledb.connect(user="finops_bench", password=cand, dsn="localhost:1521/itmsu")
        c.close()
        FINOPS_PWD = cand
        break
    except Exception:
        pass
if not FINOPS_PWD:
    raise RuntimeError("Could not authenticate finops_bench on localhost:1521/itmsu")

def export_checkpoint_csv(conn):
    cur = conn.cursor()
    cur.execute("""
        SELECT run_id, campaign_tag, scale_factor, skew_mode, dirty_rate,
               module_code, variant_name, cache_mode, rep_no,
               rows_processed, elapsed_sec, cpu_coord_sec, cpu_workers_sec, cpu_total_sec,
               pga_start_mb, pga_peak_mb, pga_delta_mb,
               logical_gets, physical_reads, redo_mb, egress_mb,
               TO_CHAR(captured_utc, 'YYYY-MM-DD"T"HH24:MI:SS.FF6"Z"') AS captured_utc
          FROM plsql_finops_multiscale_v3
         WHERE campaign_tag LIKE 'ULTRASCALE_%' OR campaign_tag = 'BIGDATA_10M_SMOKE'
         ORDER BY scale_factor, module_code, variant_name, rep_no, run_id
    """)
    cols = [d[0].lower() for d in cur.description]
    rows = cur.fetchall()
    with open(CSV_FILE, "w", encoding="utf-8", newline="\n") as cf:
        w = csv.writer(cf, lineterminator="\n")
        w.writerow(cols)
        w.writerows(rows)
    return rows

conn = oracledb.connect(user="finops_bench", password=FINOPS_PWD, dsn="localhost:1521/itmsu")
cur = conn.cursor()

# Promote the 8 completed BIGDATA_10M_SMOKE runs (rep_no=1) into ULTRASCALE_100M so we don't repeat rep 1!
cur.execute("""
    UPDATE plsql_finops_multiscale_v3
       SET campaign_tag = 'ULTRASCALE_100M'
     WHERE campaign_tag = 'BIGDATA_10M_SMOKE' AND scale_factor = 10000
""")
conn.commit()

TIERS = [
    (10000,  "10M Rows (10^7)"),
    (50000,  "50M Rows (5x10^7)"),
    (100000, "100M Rows (10^8)"),
]

CORE_WORKLOADS = [
    ("M1", "PLSQL_BULK_5000",       "BEGIN pkg_m1_elt.run_m1_plsql_bulk_forall(5000, 'COLD', :rep); END;", 3),
    ("M1", "PLSQL_PIPELINED",       "BEGIN pkg_m1_elt.run_m1_plsql_pipelined('COLD', :rep); END;",         3),
    ("M2", "BASELINE_RAW_EGRESS",   "BEGIN pkg_m2_gravity.run_m2_baseline_sim_egress('COLD', :rep); END;", 3),
    ("M2", "PLSQL_INDB_GRAVITY",    "BEGIN pkg_m2_gravity.run_m2_plsql_indb_gravity('COLD', :rep); END;",  3),
    ("M3", "PLSQL_EXT_JSON_TABLE",  "BEGIN pkg_m3_json.run_m3_plsql_ext_jsontable('COLD', :rep); END;",    3),
    ("M5", "BASELINE_SERIAL_BATCH", "BEGIN pkg_m5_parallel.run_m5_baseline_serial('COLD', :rep); END;",    3),
    ("M5", "PLSQL_PARALLEL_DOP_4",  "BEGIN pkg_m5_parallel.run_m5_plsql_parallel_chunks(4, 'COLD', :rep); END;", 3),
    ("M5", "PLSQL_PARALLEL_DOP_8",  "BEGIN pkg_m5_parallel.run_m5_plsql_parallel_chunks(8, 'COLD', :rep); END;", 3),
    ("M4", "PLSQL_ERRLOG_REDACT",   "BEGIN pkg_m4_gov.run_m4_plsql_errlog_redact('COLD', :rep); END;",     1),
]

for sf, label in TIERS:
    target_rows = sf * 1000
    # Check if all planned runs for this tier are already complete
    all_done = True
    for mod, vname, _, max_rep in CORE_WORKLOADS:
        cur.execute("""
            SELECT COUNT(*) FROM plsql_finops_multiscale_v3
             WHERE campaign_tag = 'ULTRASCALE_100M' AND scale_factor = :s
               AND module_code = :m AND variant_name = :v
        """, s=sf, m=mod, v=vname)
        if cur.fetchone()[0] < max_rep:
            all_done = False
            break
    if all_done:
        log_print(f"==> [TIER COMPLETE] S={sf} ({label}) already has all runs saved. Skipping.")
        continue

    cur.execute("SELECT COUNT(*) FROM finops_fact_src")
    curr_rows = cur.fetchone()[0]
    if curr_rows != target_rows:
        log_print(f"==> SEEDING TIER S={sf} ({label}: {target_rows:,d} rows)...")
        t_seed = time.perf_counter()
        cur.callproc("sp_seed_scale_data", [sf, 1000, "ZIPFIAN", 0.05, "ULTRASCALE_100M", "N", "Y"])
        cur.execute("SELECT ROUND(NVL(SUM(bytes),0)/1024/1024/1024, 2) FROM user_segments WHERE tablespace_name = 'FINOPS_BIG_TBS'")
        gb_used = cur.fetchone()[0]
        log_print(f"==> Seeded {target_rows:,d} rows in {time.perf_counter() - t_seed:.1f} s (FINOPS_BIG_TBS = {gb_used:.2f} GB)")
    else:
        cur.execute("""
            UPDATE finops_active_context
               SET campaign_tag = 'ULTRASCALE_100M',
                   scale_factor = :s,
                   skew_mode    = 'ZIPFIAN',
                   dirty_rate   = 0.05
        """, s=sf)
        conn.commit()
        log_print(f"==> Verified existing {target_rows:,d} rows on disk for S={sf}. Proceeding to runs.")

    for rep in [1, 2, 3]:
        for mod, vname, sql_blk, max_rep in CORE_WORKLOADS:
            if rep > max_rep:
                continue
            cur.execute("""
                SELECT COUNT(*) FROM plsql_finops_multiscale_v3
                 WHERE campaign_tag = 'ULTRASCALE_100M' AND scale_factor = :s
                   AND module_code = :m AND variant_name = :v AND rep_no = :r
            """, s=sf, m=mod, v=vname, r=rep)
            if cur.fetchone()[0] > 0:
                log_print(f"    [SKIP] S={sf} Rep={rep} {mod} {vname}")
                continue

            w_conn = oracledb.connect(user="finops_bench", password=FINOPS_PWD, dsn="localhost:1521/itmsu")
            w_cur = w_conn.cursor()
            t0 = time.perf_counter()
            w_cur.execute(sql_blk, rep=rep)
            w_conn.commit()
            w_conn.close()
            elap = time.perf_counter() - t0
            export_checkpoint_csv(conn)
            log_print(f"    [OK] S={sf:<6d} Rep={rep}/{max_rep} {mod} {vname:<24s} ({elap:7.2f} s) -> CSV checkpointed")

rows = export_checkpoint_csv(conn)
cur.execute("SELECT ROUND(NVL(SUM(bytes),0)/1024/1024/1024, 2) FROM user_segments WHERE tablespace_name = 'FINOPS_BIG_TBS'")
peak_gb = cur.fetchone()[0]
log_print(f"\n=== ULTRASCALE 10M-50M-100M CAMPAIGN COMPLETE! Total Runs = {len(rows)} :: Peak Disk = {peak_gb:.2f} GB ===")
conn.close()

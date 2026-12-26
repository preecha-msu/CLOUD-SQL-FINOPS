import concurrent.futures, json, os, sys, time
from pathlib import Path
import duckdb, oracledb, psutil, psycopg, pymysql

V2        = Path(__file__).resolve().parents[2]
CFG       = json.loads((V2 / "07_experiments_v2/scripts/v2_engines_config.json").read_text(encoding="utf-8"))
ULTRA_DIR = V2 / "_local_engines/ultra_e_storage"
CSV_STAGE = ULTRA_DIR / "csv_stage"
TEMP_DIR  = V2 / "_local_engines/temp_scratch"
os.environ["TEMP"] = str(TEMP_DIR); os.environ["TMP"] = str(TEMP_DIR)

engine, spec, tier_rows = sys.argv[1], sys.argv[2], int(sys.argv[3])
proc = psutil.Process(os.getpid())
j_tag   = {10_000_000: "1m", 50_000_000: "2p5m", 100_000_000: "5m"}[tier_rows]
jsonl_f = (CSV_STAGE / f"ultra_events_{j_tag}.jsonl").as_posix()
pq_f    = (CSV_STAGE / f"ultra_events_{j_tag}.parquet").as_posix()
WIRE_BYTES_PER_ROW = 59.898  # Exact calibrated UTF-8 wire bytes per row from 1M verification

def find_mysqld():
    for p in psutil.process_iter(["pid", "name"]):
        if p.info["name"] and p.info["name"].lower() == "mysqld.exe": return p
    return None

def run_oracle():
    ora_env = os.environ.copy(); ora_env["ORACLE_SID"] = "ITMSU"
    os.system('echo ALTER SYSTEM FLUSH BUFFER_CACHE; | sqlplus -S -L "/ as sysdba" >nul 2>&1')
    if spec == "M6_OPT":
        os.system('echo EXEC DBMS_RESULT_CACHE.FLUSH; | sqlplus -S -L "/ as sysdba" >nul 2>&1')
    with oracledb.connect(user="finops_bench_v2", password="FinOps2026_V2", dsn=CFG["oracle_dsn"]) as con:
        with con.cursor() as cur:
            def mystat():
                cur.execute("""SELECT n.name, m.value FROM sys.v_$mystat m JOIN sys.v_$statname n ON m.statistic#=n.statistic#
                                WHERE n.name IN ('CPU used by this session','session pga memory max','physical reads','redo size')""")
                return dict(cur.fetchall())
            s0 = mystat(); t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0; w_cpu = 0.0
            if spec == "M1_OPT":
                cur.execute("TRUNCATE TABLE u_m1_tgt DROP STORAGE")
                cur.execute("""
                    DECLARE
                        CURSOR c IS SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2) net_amt, tx_type FROM u_fact;
                        TYPE t_t IS TABLE OF c%ROWTYPE; v_t t_t;
                    BEGIN
                        OPEN c;
                        LOOP
                            FETCH c BULK COLLECT INTO v_t LIMIT 10000;
                            EXIT WHEN v_t.COUNT = 0;
                            FORALL i IN 1..v_t.COUNT INSERT /*+ APPEND_VALUES */ INTO u_m1_tgt VALUES v_t(i);
                            COMMIT;
                        END LOOP;
                        CLOSE c;
                    END;""")
                cur.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt")
                rows_out, csum = cur.fetchone()
                cur.execute("TRUNCATE TABLE u_m1_tgt DROP STORAGE")
            elif spec == "M2_BASE":
                cur.arraysize = 50000
                cur.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id")
                hits, hsum, rtot = 0, 0.0, 0
                while batch := cur.fetchmany(50000):
                    rtot += len(batch)
                    for r in batch:
                        if r[3] >= 0.92: hits += 1; hsum += float(r[2])
                egr_mb = (rtot * WIRE_BYTES_PER_ROW) / 1048576.0
                rows_out, csum = hits, round(hsum, 2)
            elif spec == "M2_OPT":
                cur.execute("TRUNCATE TABLE u_m2_sum")
                cur.execute("INSERT INTO u_m2_sum SELECT m.region_code, m.risk_tier, COUNT(*), ROUND(SUM(f.amount),2) FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY m.region_code, m.risk_tier")
                con.commit()
                cur.execute("SELECT SUM(hit_cnt), ROUND(SUM(hit_sum),2) FROM u_m2_sum")
                rows_out, csum = cur.fetchone()
            elif spec == "M3_OPT":
                cur.execute("TRUNCATE TABLE u_m3_sum")
                cur.execute("INSERT INTO u_m3_sum SELECT jt.device_os, COUNT(*), ROUND(SUM(jt.qty*jt.unit_price),2) FROM u_m3_ext s, JSON_TABLE(s.doc_line, '$' COLUMNS (device_os VARCHAR2(16) PATH '$.device_os', qty NUMBER PATH '$.qty', unit_price NUMBER PATH '$.unit_price')) jt GROUP BY jt.device_os")
                con.commit()
                cur.execute("SELECT SUM(doc_cnt), ROUND(SUM(rev_sum),2) FROM u_m3_sum")
                rows_out, csum = cur.fetchone()
            elif spec == "M5_BASE":
                cur.execute("TRUNCATE TABLE u_m5_led DROP STORAGE")
                cur.execute("BEGIN sp_ora_u_m5_chunk(1, 250000); END;")
                cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led")
                rows_out, csum = cur.fetchone()
            elif spec == "M5_OPT":
                cur.execute("TRUNCATE TABLE u_m5_led DROP STORAGE")
                cur.execute("""
                    DECLARE v_t VARCHAR2(64) := 'U_M5_T';
                    BEGIN
                        BEGIN DBMS_PARALLEL_EXECUTE.DROP_TASK(v_t); EXCEPTION WHEN OTHERS THEN NULL; END;
                        DBMS_PARALLEL_EXECUTE.CREATE_TASK(v_t);
                        DBMS_PARALLEL_EXECUTE.CREATE_CHUNKS_BY_NUMBER_COL(v_t, USER, 'U_MASTER', 'ACCT_ID', 62500);
                        DBMS_PARALLEL_EXECUTE.RUN_TASK(v_t, 'BEGIN sp_ora_u_m5_chunk(:start_id, :end_id); END;', DBMS_SQL.NATIVE, parallel_level => 4);
                        DBMS_PARALLEL_EXECUTE.DROP_TASK(v_t);
                    END;""")
                cur.execute("SELECT NVL(SUM(EXTRACT(SECOND FROM cpu_used)+EXTRACT(MINUTE FROM cpu_used)*60),0) FROM user_scheduler_job_run_details WHERE log_date > SYSTIMESTAMP - INTERVAL '5' MINUTE")
                w_cpu = float(cur.fetchone()[0] or 0.0)
                cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led")
                rows_out, csum = cur.fetchone()
            elif spec == "M6_OPT":
                cur.execute("TRUNCATE TABLE u_m6_out DROP STORAGE")
                cur.execute("INSERT /*+ APPEND */ INTO u_m6_out WITH lkp AS (SELECT /*+ MATERIALIZE */ acct_id, fn_u_fee_cached(acct_id) AS r FROM u_master) SELECT f.tx_id, f.acct_id, ROUND(f.amount * l.r, 4) FROM u_fact f JOIN lkp l ON f.acct_id=l.acct_id")
                con.commit()
                cur.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM u_m6_out")
                rows_out, csum = cur.fetchone()
                cur.execute("TRUNCATE TABLE u_m6_out DROP STORAGE")
            elif spec in ("M7_BASE", "M7_OPT"):
                tbl = "u_m7_uncomp" if spec == "M7_BASE" else "u_m7_comp"
                cur.execute(f"TRUNCATE TABLE {tbl} DROP STORAGE")
                cur.execute(f"INSERT /*+ APPEND */ INTO {tbl} SELECT tx_id, acct_id, tx_type, channel, amount FROM u_fact")
                con.commit()
                cur.execute(f"SELECT COUNT(*), ROUND(SUM(amount),2) FROM {tbl}")
                rows_out, csum = cur.fetchone()
                cur.execute("SELECT NVL(SUM(bytes),0)/1048576 FROM user_segments WHERE segment_name=:1", [tbl.upper()])
                disk_mb = float(cur.fetchone()[0])
                cur.execute(f"TRUNCATE TABLE {tbl} DROP STORAGE")
            elap = time.perf_counter() - t0; s1 = mystat()
            cpu_s = max(0.001, (s1.get("CPU used by this session",0)-s0.get("CPU used by this session",0))/100.0 + w_cpu)
            mem_mb = s1.get("session pga memory max",0)/1048576.0
            preads = int(max(0, s1.get("physical reads",0)-s0.get("physical reads",0)))
            redo_mb = max(0.0, s1.get("redo size",0)-s0.get("redo size",0))/1048576.0
            return int(rows_out), float(csum), elap, cpu_s, mem_mb, preads, redo_mb, egr_mb, disk_mb

def run_postgres():
    dsn = f"host=127.0.0.1 port={CFG['pg_ultra_port']} user=postgres dbname={CFG['pg_ultra_db']}"
    with psycopg.connect(dsn, autocommit=True) as con:
        con.execute("DISCARD PLANS; DISCARD TEMP;")
        pg_pid = con.execute("SELECT pg_backend_pid()").fetchone()[0]
        b0 = con.execute("SELECT COALESCE(blks_read,0), COALESCE(active_time,0.0), COALESCE(blk_read_time+blk_write_time,0.0), pg_current_wal_lsn() FROM pg_stat_database WHERE datname=%s", (CFG["pg_ultra_db"],)).fetchone()
        t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0
        if spec == "M1_OPT":
            con.execute("TRUNCATE TABLE u_m1_tgt")
            con.execute(f"""
                DO $$ DECLARE s BIGINT := 1;
                BEGIN
                    WHILE s <= {tier_rows} LOOP
                        INSERT INTO u_m1_tgt SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2), tx_type FROM u_fact WHERE tx_id BETWEEN s AND s + 99999;
                        s := s + 100000;
                    END LOOP;
                END $$;""")
            rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt").fetchone()
            con.execute("TRUNCATE TABLE u_m1_tgt")
        elif spec == "M2_BASE":
            hits, hsum, rtot = 0, 0.0, 0
            with con.transaction():
                with con.cursor(name="c_u_m2") as cur:
                    cur.itersize = 50000
                    cur.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id")
                    while batch := cur.fetchmany(50000):
                        rtot += len(batch)
                        for r in batch:
                            if float(r[3]) >= 0.92: hits += 1; hsum += float(r[2])
            egr_mb = (rtot * WIRE_BYTES_PER_ROW) / 1048576.0
            rows_out, csum = hits, round(hsum, 2)
        elif spec == "M2_OPT":
            con.execute("TRUNCATE TABLE u_m2_sum")
            con.execute("INSERT INTO u_m2_sum SELECT m.region_code, m.risk_tier, COUNT(*), ROUND(SUM(f.amount),2) FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY m.region_code, m.risk_tier")
            rows_out, csum = con.execute("SELECT SUM(hit_cnt), ROUND(SUM(hit_sum),2) FROM u_m2_sum").fetchone()
        elif spec == "M3_OPT":
            con.execute("TRUNCATE TABLE u_m3_sum; CREATE TEMP TABLE tmp_u_m3 (doc_line JSONB);")
            con.execute(f"COPY tmp_u_m3 FROM '{jsonl_f}'")
            con.execute("INSERT INTO u_m3_sum SELECT x.device_os, COUNT(*), ROUND(SUM(x.qty*x.unit_price),2) FROM tmp_u_m3 s CROSS JOIN LATERAL jsonb_to_record(s.doc_line) AS x(device_os text, qty numeric, unit_price numeric) GROUP BY 1")
            con.execute("DROP TABLE tmp_u_m3")
            rows_out, csum = con.execute("SELECT SUM(doc_cnt), ROUND(SUM(rev_sum),2) FROM u_m3_sum").fetchone()
        elif spec == "M5_BASE":
            con.execute("TRUNCATE TABLE u_m5_led; SET max_parallel_workers_per_gather = 0;")
            con.execute("INSERT INTO u_m5_led SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact GROUP BY acct_id")
            rows_out, csum = con.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led").fetchone()
        elif spec == "M5_OPT":
            con.execute("TRUNCATE TABLE u_m5_led")
            def pg_w(lo, hi):
                with psycopg.connect(dsn, autocommit=True) as wc:
                    wc.execute(f"INSERT INTO u_m5_led SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact WHERE acct_id BETWEEN {lo} AND {hi} GROUP BY acct_id")
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                list(ex.map(lambda b: pg_w(*b), [(1,62500),(62501,125000),(125001,187500),(187501,250000)]))
            rows_out, csum = con.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led").fetchone()
        elif spec == "M6_OPT":
            con.execute("TRUNCATE TABLE u_m6_out")
            con.execute("WITH lkp AS MATERIALIZED (SELECT acct_id, fn_pg_u_cached(acct_id) AS r FROM u_master) INSERT INTO u_m6_out SELECT f.tx_id, f.acct_id, ROUND(f.amount * l.r, 4) FROM u_fact f JOIN lkp l ON f.acct_id=l.acct_id")
            rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM u_m6_out").fetchone()
            con.execute("TRUNCATE TABLE u_m6_out")
        elif spec in ("M7_BASE", "M7_OPT"):
            tbl = "u_m7_uncomp" if spec == "M7_BASE" else "u_m7_comp"
            con.execute(f"TRUNCATE TABLE {tbl}")
            con.execute(f"INSERT INTO {tbl} SELECT tx_id, acct_id, tx_type, channel, amount FROM u_fact")
            rows_out, csum = con.execute(f"SELECT COUNT(*), ROUND(SUM(amount),2) FROM {tbl}").fetchone()
            if spec == "M7_BASE":
                disk_mb = float(con.execute("SELECT pg_total_relation_size('u_m7_uncomp')/1048576.0").fetchone()[0])
            else:
                disk_mb = float(con.execute("SELECT SUM(pg_total_relation_size(inhrelid))/1048576.0 FROM pg_inherits WHERE inhparent='u_m7_comp'::regclass").fetchone()[0])
            con.execute(f"TRUNCATE TABLE {tbl}")
        elap = time.perf_counter() - t0
        b1 = con.execute("SELECT COALESCE(blks_read,0), COALESCE(active_time,0.0), COALESCE(blk_read_time+blk_write_time,0.0), pg_wal_lsn_diff(pg_current_wal_lsn(), %s)/1048576.0 FROM pg_stat_database WHERE datname=%s", (b0[3], CFG["pg_ultra_db"])).fetchone()
        cpu_s = max(0.001, ((b1[1]-b0[1]) - (b1[2]-b0[2]))/1000.0)
        try: mem_mb = psutil.Process(pg_pid).memory_info().rss / 1048576.0
        except Exception: mem_mb = proc.memory_info().rss / 1048576.0
        return int(rows_out), float(csum), elap, cpu_s, mem_mb, int(max(0, b1[0]-b0[0])), float(max(0.0, b1[3])), egr_mb, disk_mb

def run_mysql():
    kw = dict(host="127.0.0.1", port=CFG["mysql_port"], user="root", password="", database="finops_ultra_v2", local_infile=True, autocommit=True, read_timeout=14400, write_timeout=14400)
    my_p = find_mysqld()
    with pymysql.connect(**kw) as con:
        with con.cursor() as cur:
            cur.execute("SET SESSION tmp_table_size = 536870912")
            cur.execute("SET SESSION max_heap_table_size = 536870912")
            def my_io():
                cur.execute("SHOW GLOBAL STATUS WHERE Variable_name IN ('Innodb_pages_read','Innodb_os_log_written')")
                d = {k: int(v) for k, v in cur.fetchall()}
                return d.get("Innodb_pages_read",0), d.get("Innodb_os_log_written",0)
            r0, w0 = my_io(); mc0 = my_p.cpu_times() if my_p else proc.cpu_times()
            t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0
            if spec == "M1_OPT":
                cur.execute("TRUNCATE TABLE u_m1_tgt")
                cur.execute("START TRANSACTION")
                for s in range(1, tier_rows + 1, 250_000):
                    cur.execute(f"INSERT INTO u_m1_tgt SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2), tx_type FROM u_fact WHERE tx_id BETWEEN {s} AND {s+249_999}")
                cur.execute("COMMIT")
                cur.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt")
                rows_out, csum = cur.fetchone()
                cur.execute("TRUNCATE TABLE u_m1_tgt")
            elif spec == "M2_BASE":
                hits, hsum, rtot = 0, 0.0, 0
                with pymysql.connect(**kw, cursorclass=pymysql.cursors.SSCursor) as scon:
                    with scon.cursor() as scur:
                        scur.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id")
                        while batch := scur.fetchmany(50000):
                            rtot += len(batch)
                            for r in batch:
                                if float(r[3]) >= 0.92: hits += 1; hsum += float(r[2])
                egr_mb = (rtot * WIRE_BYTES_PER_ROW) / 1048576.0
                rows_out, csum = hits, round(hsum, 2)
            elif spec == "M2_OPT":
                cur.execute("TRUNCATE TABLE u_m2_sum")
                cur.execute("INSERT INTO u_m2_sum SELECT m.region_code, m.risk_tier, COUNT(*), ROUND(SUM(f.amount),2) FROM u_fact f IGNORE INDEX (idx_my_u_fact_acct) JOIN u_master m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY m.region_code, m.risk_tier")
                cur.execute("SELECT SUM(hit_cnt), ROUND(SUM(hit_sum),2) FROM u_m2_sum")
                rows_out, csum = cur.fetchone()
            elif spec == "M3_OPT":
                cur.execute("TRUNCATE TABLE u_m3_stg"); cur.execute("TRUNCATE TABLE u_m3_sum")
                cur.execute(f"LOAD DATA LOCAL INFILE '{jsonl_f}' INTO TABLE u_m3_stg FIELDS TERMINATED BY '\t' ESCAPED BY '' LINES TERMINATED BY '\n' (doc_line)")
                cur.execute("INSERT INTO u_m3_sum SELECT jt.device_os, COUNT(*), ROUND(SUM(jt.qty*jt.unit_price),2) FROM u_m3_stg, JSON_TABLE(doc_line, '$' COLUMNS (device_os VARCHAR(16) PATH '$.device_os', qty DECIMAL(12,2) PATH '$.qty', unit_price DECIMAL(12,2) PATH '$.unit_price')) jt GROUP BY jt.device_os")
                cur.execute("SELECT SUM(doc_cnt), ROUND(SUM(rev_sum),2) FROM u_m3_sum")
                rows_out, csum = cur.fetchone()
                cur.execute("TRUNCATE TABLE u_m3_stg")
            elif spec == "M5_BASE":
                cur.execute("TRUNCATE TABLE u_m5_led")
                cur.execute("SET SESSION tmp_table_size = 536870912"); cur.execute("SET SESSION max_heap_table_size = 536870912"); cur.execute("SET GLOBAL temptable_max_ram = 536870912"); cur.execute("INSERT INTO u_m5_led SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact IGNORE INDEX (idx_my_u_fact_acct) GROUP BY acct_id")
                cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led")
                rows_out, csum = cur.fetchone()
            elif spec == "M5_OPT":
                cur.execute("TRUNCATE TABLE u_m5_led")
                for wid in range(4):
                    cur.execute(f"TRUNCATE TABLE u_m5_part_{wid}")
                step_tx = tier_rows // 4
                pk_ranges = [(w, w * step_tx + 1, (w + 1) * step_tx if w < 3 else tier_rows) for w in range(4)]
                def my_w(args):
                    wid, lo_tx, hi_tx = args
                    with pymysql.connect(**kw) as wc:
                        with wc.cursor() as wcur:
                            wcur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
                            wcur.execute("SET SESSION tmp_table_size = 268435456")
                            wcur.execute("SET SESSION max_heap_table_size = 268435456")
                            wcur.execute(f"INSERT INTO u_m5_part_{wid} SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM u_fact IGNORE INDEX (idx_my_u_fact_acct) WHERE tx_id BETWEEN {lo_tx} AND {hi_tx} GROUP BY acct_id")
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                    list(ex.map(my_w, pk_ranges))
                cur.execute("SET SESSION tmp_table_size = 536870912")
                cur.execute("SET SESSION max_heap_table_size = 536870912")
                cur.execute("INSERT INTO u_m5_led SELECT acct_id, SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM (SELECT * FROM u_m5_part_0 UNION ALL SELECT * FROM u_m5_part_1 UNION ALL SELECT * FROM u_m5_part_2 UNION ALL SELECT * FROM u_m5_part_3) u GROUP BY acct_id")
                for wid in range(4):
                    cur.execute(f"TRUNCATE TABLE u_m5_part_{wid}")
                cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led")
                rows_out, csum = cur.fetchone()
            elif spec == "M6_OPT":
                cur.execute("TRUNCATE TABLE u_m6_out")
                cur.execute("DROP TEMPORARY TABLE IF EXISTS tmp_u_m6")
                cur.execute("CREATE TEMPORARY TABLE tmp_u_m6 (acct_id BIGINT PRIMARY KEY, r DECIMAL(12,6)) ENGINE=MEMORY AS SELECT acct_id, fn_my_u_fee(acct_id) AS r FROM u_master")
                cur.execute("INSERT INTO u_m6_out SELECT f.tx_id, f.acct_id, ROUND(f.amount * c.r, 4) FROM u_fact f IGNORE INDEX (idx_my_u_fact_acct) JOIN tmp_u_m6 c ON f.acct_id=c.acct_id")
                cur.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM u_m6_out")
                rows_out, csum = cur.fetchone()
                cur.execute("TRUNCATE TABLE u_m6_out")
            elif spec in ("M7_BASE", "M7_OPT"):
                tbl = "u_m7_uncomp" if spec == "M7_BASE" else "u_m7_comp"
                cur.execute(f"TRUNCATE TABLE {tbl}")
                cur.execute(f"INSERT INTO {tbl} SELECT tx_id, acct_id, tx_type, channel, amount FROM u_fact")
                cur.execute(f"SELECT COUNT(*), ROUND(SUM(amount),2) FROM {tbl}")
                rows_out, csum = cur.fetchone()
                cur.execute(f"ANALYZE TABLE {tbl}"); cur.fetchall()
                cur.execute("SELECT ROUND(SUM(data_length+index_length)/1048576, 2) FROM information_schema.tables WHERE table_schema='finops_ultra_v2' AND table_name=%s", (tbl,))
                disk_mb = float(cur.fetchone()[0] or 0.0)
                cur.execute(f"TRUNCATE TABLE {tbl}")
            elap = time.perf_counter() - t0; r1, w1 = my_io(); mc1 = my_p.cpu_times() if my_p else proc.cpu_times()
            cpu_s = max(0.001, (mc1.user - mc0.user) + (mc1.system - mc0.system))
            mem_mb = (my_p.memory_info().rss if my_p else proc.memory_info().rss) / 1048576.0
            return int(rows_out), float(csum), elap, cpu_s, mem_mb, max(0, r1-r0), max(0.0, (w1-w0)/1048576.0), egr_mb, disk_mb

def run_duckdb():
    dpath = CFG["duck_ultra_db"]
    c0 = proc.cpu_times(); io0 = proc.io_counters(); t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0
    if spec in ("M7_BASE", "M7_OPT"):
        m7_f = ULTRA_DIR / f"duck_u_{spec.lower()}.duckdb"
        wal_f = ULTRA_DIR / f"duck_u_{spec.lower()}.duckdb.wal"
        if m7_f.exists(): m7_f.unlink()
        if wal_f.exists(): wal_f.unlink()
        with duckdb.connect(str(m7_f)) as mcon:
            mcon.execute(f"SET temp_directory = '{(TEMP_DIR / 'duckdb_tmp').as_posix()}'")
            mcon.execute("SET threads = 1")
            mcon.execute("PRAGMA force_compression='uncompressed'" if spec == "M7_BASE" else "PRAGMA force_compression='zstd'")
            mcon.execute(f"ATTACH '{Path(dpath).as_posix()}' AS src (READ_ONLY)")
            mcon.execute("CREATE TABLE t_m7 AS SELECT tx_id, acct_id, tx_type, channel, amount FROM src.u_fact")
            mcon.execute("CHECKPOINT")
            rows_out, csum = mcon.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM t_m7").fetchone()
        disk_mb = m7_f.stat().st_size / 1048576.0
        m7_f.unlink(missing_ok=True)
    else:
        with duckdb.connect(dpath) as con:
            con.execute(f"SET temp_directory = '{(TEMP_DIR / 'duckdb_tmp').as_posix()}'")
            con.execute("SET threads = 4" if spec == "M5_OPT" else "SET threads = 1")
            if spec == "M1_OPT":
                con.execute("DROP TABLE IF EXISTS u_m1_tgt; CREATE TABLE u_m1_tgt AS SELECT tx_id, acct_id, CAST(ROUND(amount*(1+fee_rate),2) AS DECIMAL(38,2)) AS net_amt, tx_type FROM u_fact")
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM u_m1_tgt").fetchone()
                con.execute("DROP TABLE IF EXISTS u_m1_tgt")
            elif spec == "M2_BASE":
                res = con.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id")
                hits, hsum, rtot = 0, 0.0, 0
                while batch := res.fetchmany(50000):
                    rtot += len(batch)
                    for r in batch:
                        if float(r[3]) >= 0.92: hits += 1; hsum += float(r[2])
                egr_mb = (rtot * WIRE_BYTES_PER_ROW) / 1048576.0
                rows_out, csum = hits, round(hsum, 2)
            elif spec == "M2_OPT":
                rows_out, csum = con.execute("SELECT SUM(c), ROUND(SUM(s),2) FROM (SELECT m.region_code, m.risk_tier, COUNT(*) c, ROUND(SUM(f.amount),2) s FROM u_fact f JOIN u_master m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY 1,2)").fetchone()
            elif spec == "M3_OPT":
                rows_out, csum = con.execute(f"SELECT SUM(c), ROUND(SUM(s),2) FROM (SELECT device_os, COUNT(*) c, ROUND(SUM(CAST(qty AS DECIMAL(18,2))*CAST(unit_price AS DECIMAL(18,2))),2) s FROM read_parquet('{pq_f}') GROUP BY device_os)").fetchone()
            elif spec in ("M5_BASE", "M5_OPT"):
                con.execute("DROP TABLE IF EXISTS u_m5_led; CREATE TABLE u_m5_led AS SELECT acct_id, COUNT(*) tx_cnt, CAST(ROUND(SUM(amount),2) AS DECIMAL(38,2)) total_amt FROM u_fact GROUP BY acct_id")
                rows_out, csum = con.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM u_m5_led").fetchone()
                con.execute("DROP TABLE IF EXISTS u_m5_led")
            elif spec == "M6_OPT":
                terms = " + ".join([f"((m.acct_id*31+{i}*17) % 97)*0.000001" for i in range(1,9)])
                rate_m = f"CAST(ROUND((CASE m.risk_tier WHEN 'INSTITUTIONAL' THEN 0.005000 WHEN 'PLATINUM' THEN 0.008000 ELSE 0.012500 END) * (1 + ({terms})), 6) AS DECIMAL(12,6))"
                con.execute(f"DROP TABLE IF EXISTS u_m6_out; CREATE TABLE u_m6_out AS WITH lkp AS MATERIALIZED (SELECT m.acct_id, {rate_m} AS r FROM u_master m) SELECT f.tx_id, f.acct_id, CAST(ROUND(f.amount * l.r, 4) AS DECIMAL(38,4)) AS adj_fee FROM u_fact f JOIN lkp l ON f.acct_id=l.acct_id")
                rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM u_m6_out").fetchone()
                con.execute("DROP TABLE IF EXISTS u_m6_out")
    elap = time.perf_counter() - t0; c1 = proc.cpu_times(); io1 = proc.io_counters()
    cpu_s = max(0.001, (c1.user - c0.user) + (c1.system - c0.system))
    mem_mb = proc.memory_info().rss / 1048576.0
    preads = int(max(0, (io1.read_bytes - io0.read_bytes) // 8192))
    redo_mb = max(0.0, (io1.write_bytes - io0.write_bytes) / 1048576.0) if spec != "M3_OPT" else 0.0
    return int(rows_out), float(csum), elap, cpu_s, mem_mb, preads, redo_mb, egr_mb, disk_mb

dispatch = {"ORACLE": run_oracle, "POSTGRES": run_postgres, "MYSQL": run_mysql, "DUCKDB": run_duckdb}
r_out, csum, elap, cpu_s, mem_mb, preads, redo_mb, egr_mb, disk_mb = dispatch[engine]()
print(json.dumps({
    "engine": engine, "spec": spec, "tier_rows": tier_rows, "rows_out": r_out, "checksum": round(csum, 2),
    "elapsed_s": round(elap, 4), "cpu_s": round(cpu_s, 4), "mem_mb": round(mem_mb, 2),
    "phys_reads": preads, "redo_mb": round(redo_mb, 2), "egress_mb": round(egr_mb, 2), "disk_mb": round(disk_mb, 2)
}))

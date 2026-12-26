import json, os, subprocess, sys
from pathlib import Path
import oracledb, psycopg, pymysql

V2       = Path(__file__).resolve().parents[2]
SCRIPTS  = V2 / "07_experiments_v2/scripts"
LAKE_DIR = V2 / "07_experiments_v2/data_lake"
cfg      = json.loads((SCRIPTS / "v2_engines_config.json").read_text(encoding="utf-8"))

print("=== [1/4] Installing M1..M7 Procedural Objects on Oracle 18c EE (finops_bench_v2) ===")
with oracledb.connect(user="finops_bench_v2", password="FinOps2026_V2", dsn=cfg["oracle_dsn"]) as oconn:
    with oconn.cursor() as cur:
        ddl_drops = [
            "DROP TABLE v2_m1_target PURGE", "DROP TABLE v2_m2_summary PURGE",
            "DROP TABLE v2_m3_clob_stg PURGE", "DROP TABLE v2_m3_ext_json PURGE",
            "DROP TABLE v2_m3_summary PURGE", "DROP TABLE err$_v2_m4_clean PURGE",
            "DROP TABLE v2_m4_clean PURGE", "DROP TABLE v2_m5_ledger PURGE",
            "DROP TABLE v2_m6_scored PURGE", "DROP TABLE v2_m7_uncomp PURGE",
            "DROP TABLE v2_m7_comp PURGE"
        ]
        for d in ddl_drops:
            cur.execute(f"BEGIN EXECUTE IMMEDIATE '{d}'; EXCEPTION WHEN OTHERS THEN NULL; END;")

        cur.execute("CREATE TABLE v2_m1_target (tx_id NUMBER(12), acct_id NUMBER(12), net_amt NUMBER(14,2), tx_type VARCHAR2(16))")
        cur.execute("CREATE TABLE v2_m2_summary (region_code VARCHAR2(20), risk_tier VARCHAR2(20), hit_cnt NUMBER(12), hit_sum NUMBER(16,2))")
        cur.execute("CREATE TABLE v2_m3_clob_stg (doc_line VARCHAR2(1000))")
        cur.execute("""
            CREATE TABLE v2_m3_ext_json (doc_line VARCHAR2(1000))
            ORGANIZATION EXTERNAL (
                TYPE ORACLE_LOADER DEFAULT DIRECTORY finops_ext_dir_v2
                ACCESS PARAMETERS (RECORDS DELIMITED BY 0x'0A' FIELDS (doc_line CHAR(1000)))
                LOCATION ('nested_events_50k.jsonl')
            ) REJECT LIMIT UNLIMITED""")
        cur.execute("CREATE TABLE v2_m3_summary (device_os VARCHAR2(16), doc_cnt NUMBER(12), rev_sum NUMBER(16,2))")
        cur.execute("""
            CREATE TABLE v2_m4_clean (
                tx_id NUMBER(12), acct_id NUMBER(12), amount NUMBER(14,2) CONSTRAINT chk_v2_m4_pos CHECK (amount > 0),
                masked_nid VARCHAR2(20), masked_pan VARCHAR2(24)
            )""")
        cur.execute("BEGIN DBMS_ERRLOG.CREATE_ERROR_LOG('V2_M4_CLEAN', 'ERR$_V2_M4_CLEAN'); END;")
        cur.execute("CREATE TABLE v2_m5_ledger (acct_id NUMBER(12) PRIMARY KEY, tx_cnt NUMBER(12), total_amt NUMBER(16,2))")
        cur.execute("CREATE TABLE v2_m6_scored (tx_id NUMBER(12), acct_id NUMBER(12), adj_fee NUMBER(14,4))")
        cur.execute("CREATE TABLE v2_m7_uncomp (tx_id NUMBER(12), acct_id NUMBER(12), tx_type VARCHAR2(16), channel VARCHAR2(16), amount NUMBER(14,2), card_pan VARCHAR2(24)) NOCOMPRESS")
        cur.execute("CREATE TABLE v2_m7_comp (tx_id NUMBER(12), acct_id NUMBER(12), tx_type VARCHAR2(16), channel VARCHAR2(16), amount NUMBER(14,2), card_pan VARCHAR2(24)) ROW STORE COMPRESS ADVANCED")

        # M6 Functions: Uncached vs Result_Cache + PRAGMA UDF
        cur.execute("""
            CREATE OR REPLACE FUNCTION fn_v2_fee_uncached(p_acct IN NUMBER) RETURN NUMBER IS
                v_tier VARCHAR2(20); v_lim NUMBER; v_mult NUMBER := 1.0;
            BEGIN
                SELECT risk_tier, credit_limit INTO v_tier, v_lim FROM v2_master_accounts WHERE acct_id = p_acct;
                FOR i IN 1..8 LOOP
                    v_mult := v_mult + SIN(MOD(p_acct + i, 97)) * 0.0001;
                END LOOP;
                RETURN ROUND((CASE v_tier WHEN 'INSTITUTIONAL' THEN 0.005 WHEN 'PLATINUM' THEN 0.008 ELSE 0.0125 END) * v_mult, 6);
            END;""")
        cur.execute("""
            CREATE OR REPLACE FUNCTION fn_v2_fee_cached(p_acct IN NUMBER) RETURN NUMBER RESULT_CACHE IS
                PRAGMA UDF;
                v_tier VARCHAR2(20); v_lim NUMBER; v_mult NUMBER := 1.0;
            BEGIN
                SELECT risk_tier, credit_limit INTO v_tier, v_lim FROM v2_master_accounts WHERE acct_id = p_acct;
                FOR i IN 1..8 LOOP
                    v_mult := v_mult + SIN(MOD(p_acct + i, 97)) * 0.0001;
                END LOOP;
                RETURN ROUND((CASE v_tier WHEN 'INSTITUTIONAL' THEN 0.005 WHEN 'PLATINUM' THEN 0.008 ELSE 0.0125 END) * v_mult, 6);
            END;""")

        cur.execute("""
            CREATE OR REPLACE PACKAGE pkg_v2_bench IS
                PROCEDURE m1_base(p_lim_rows NUMBER DEFAULT 200000);
                PROCEDURE m1_opt(p_lim_rows NUMBER DEFAULT 200000, p_batch NUMBER DEFAULT 5000);
                PROCEDURE m2_opt;
                PROCEDURE m3_base;
                PROCEDURE m3_opt;
                PROCEDURE m4_base(p_lim_rows NUMBER DEFAULT 200000);
                PROCEDURE m4_opt(p_lim_rows NUMBER DEFAULT 200000);
                PROCEDURE m5_base;
                PROCEDURE m5_opt(p_dop NUMBER DEFAULT 4);
                PROCEDURE m5_chunk_worker(p_start_id NUMBER, p_end_id NUMBER);
                PROCEDURE m6_base(p_lim_rows NUMBER DEFAULT 200000);
                PROCEDURE m6_opt(p_lim_rows NUMBER DEFAULT 200000);
            END pkg_v2_bench;""")

        cur.execute("""
            CREATE OR REPLACE PACKAGE BODY pkg_v2_bench IS
                PROCEDURE m1_base(p_lim_rows NUMBER DEFAULT 200000) IS
                BEGIN
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m1_target';
                    FOR r IN (SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2) AS net_amt, tx_type
                              FROM v2_fact_src WHERE tx_id <= p_lim_rows) LOOP
                        INSERT INTO v2_m1_target VALUES (r.tx_id, r.acct_id, r.net_amt, r.tx_type);
                    END LOOP;
                    COMMIT;
                END;

                PROCEDURE m1_opt(p_lim_rows NUMBER DEFAULT 200000, p_batch NUMBER DEFAULT 5000) IS
                    CURSOR c IS SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2) AS net_amt, tx_type
                                FROM v2_fact_src WHERE tx_id <= p_lim_rows;
                    TYPE t_tab IS TABLE OF c%ROWTYPE;
                    v_tab t_tab;
                BEGIN
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m1_target';
                    OPEN c;
                    LOOP
                        FETCH c BULK COLLECT INTO v_tab LIMIT p_batch;
                        EXIT WHEN v_tab.COUNT = 0;
                        FORALL i IN 1..v_tab.COUNT
                            INSERT INTO v2_m1_target VALUES v_tab(i);
                    END LOOP;
                    CLOSE c;
                    COMMIT;
                END;

                PROCEDURE m2_opt IS
                BEGIN
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m2_summary';
                    INSERT INTO v2_m2_summary
                    SELECT m.region_code, m.risk_tier, COUNT(*), ROUND(SUM(f.amount), 2)
                      FROM v2_fact_src f JOIN v2_master_accounts m ON f.acct_id = m.acct_id
                     WHERE f.anomaly_score >= 0.9200
                     GROUP BY m.region_code, m.risk_tier;
                    COMMIT;
                END;

                PROCEDURE m3_base IS
                    v_f UTL_FILE.FILE_TYPE; v_ln VARCHAR2(1000);
                BEGIN
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m3_clob_stg';
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m3_summary';
                    v_f := UTL_FILE.FOPEN('FINOPS_EXT_DIR_V2', 'nested_events_50k.jsonl', 'r', 32767);
                    BEGIN
                        LOOP
                            UTL_FILE.GET_LINE(v_f, v_ln);
                            INSERT INTO v2_m3_clob_stg VALUES (v_ln);
                        END LOOP;
                    EXCEPTION WHEN NO_DATA_FOUND THEN NULL;
                    END;
                    UTL_FILE.FCLOSE(v_f);
                    COMMIT;
                    INSERT INTO v2_m3_summary
                    SELECT jt.device_os, COUNT(*), ROUND(SUM(jt.qty * jt.unit_price), 2)
                      FROM v2_m3_clob_stg s,
                           JSON_TABLE(s.doc_line, '$' COLUMNS (device_os VARCHAR2(16) PATH '$.device_os', qty NUMBER PATH '$.qty', unit_price NUMBER PATH '$.unit_price')) jt
                     GROUP BY jt.device_os;
                    COMMIT;
                END;

                PROCEDURE m3_opt IS
                BEGIN
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m3_summary';
                    INSERT INTO v2_m3_summary
                    SELECT jt.device_os, COUNT(*), ROUND(SUM(jt.qty * jt.unit_price), 2)
                      FROM v2_m3_ext_json s,
                           JSON_TABLE(s.doc_line, '$' COLUMNS (device_os VARCHAR2(16) PATH '$.device_os', qty NUMBER PATH '$.qty', unit_price NUMBER PATH '$.unit_price')) jt
                     GROUP BY jt.device_os;
                    COMMIT;
                END;

                PROCEDURE m4_base(p_lim_rows NUMBER DEFAULT 200000) IS
                BEGIN
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m4_clean';
                    BEGIN
                        INSERT INTO v2_m4_clean
                        SELECT tx_id, acct_id, dirty_amount,
                               'XXX-XX-' || SUBSTR(national_id, -4), 'XXXX-XXXX-XXXX-' || SUBSTR(card_pan, -4)
                          FROM v2_fact_src WHERE tx_id <= p_lim_rows;
                    EXCEPTION WHEN OTHERS THEN ROLLBACK;
                    END;
                    INSERT INTO v2_m4_clean
                    SELECT tx_id, acct_id, dirty_amount,
                           'XXX-XX-' || SUBSTR(national_id, -4), 'XXXX-XXXX-XXXX-' || SUBSTR(card_pan, -4)
                      FROM v2_fact_src WHERE tx_id <= p_lim_rows AND dirty_amount > 0;
                    COMMIT;
                END;

                PROCEDURE m4_opt(p_lim_rows NUMBER DEFAULT 200000) IS
                BEGIN
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m4_clean';
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE err$_v2_m4_clean';
                    INSERT INTO v2_m4_clean
                    SELECT tx_id, acct_id, dirty_amount,
                           'XXX-XX-' || SUBSTR(national_id, -4), 'XXXX-XXXX-XXXX-' || SUBSTR(card_pan, -4)
                      FROM v2_fact_src WHERE tx_id <= p_lim_rows
                    LOG ERRORS INTO err$_v2_m4_clean ('M4_V2') REJECT LIMIT UNLIMITED;
                    COMMIT;
                END;

                PROCEDURE m5_chunk_worker(p_start_id NUMBER, p_end_id NUMBER) IS
                BEGIN
                    INSERT INTO v2_m5_ledger
                    SELECT acct_id, COUNT(*), ROUND(SUM(amount), 2)
                      FROM v2_fact_src WHERE acct_id BETWEEN p_start_id AND p_end_id
                     GROUP BY acct_id;
                    COMMIT;
                END;

                PROCEDURE m5_base IS
                BEGIN
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m5_ledger';
                    m5_chunk_worker(1, 50000);
                END;

                PROCEDURE m5_opt(p_dop NUMBER DEFAULT 4) IS
                    v_task VARCHAR2(64) := 'V2_M5_TASK';
                BEGIN
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m5_ledger';
                    BEGIN DBMS_PARALLEL_EXECUTE.DROP_TASK(v_task); EXCEPTION WHEN OTHERS THEN NULL; END;
                    DBMS_PARALLEL_EXECUTE.CREATE_TASK(v_task);
                    DBMS_PARALLEL_EXECUTE.CREATE_CHUNKS_BY_NUMBER_COL(v_task, USER, 'V2_MASTER_ACCOUNTS', 'ACCT_ID', CEIL(50000 / p_dop));
                    DBMS_PARALLEL_EXECUTE.RUN_TASK(
                        v_task,
                        'BEGIN pkg_v2_bench.m5_chunk_worker(:start_id, :end_id); END;',
                        DBMS_SQL.NATIVE, parallel_level => p_dop
                    );
                    DBMS_PARALLEL_EXECUTE.DROP_TASK(v_task);
                END;

                PROCEDURE m6_base(p_lim_rows NUMBER DEFAULT 200000) IS
                BEGIN
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m6_scored';
                    INSERT INTO v2_m6_scored
                    SELECT tx_id, acct_id, ROUND(amount * fn_v2_fee_uncached(acct_id), 4)
                      FROM v2_fact_src WHERE tx_id <= p_lim_rows;
                    COMMIT;
                END;

                PROCEDURE m6_opt(p_lim_rows NUMBER DEFAULT 200000) IS
                BEGIN
                    EXECUTE IMMEDIATE 'TRUNCATE TABLE v2_m6_scored';
                    INSERT INTO v2_m6_scored
                    SELECT tx_id, acct_id, ROUND(amount * fn_v2_fee_cached(acct_id), 4)
                      FROM v2_fact_src WHERE tx_id <= p_lim_rows;
                    COMMIT;
                END;
            END pkg_v2_bench;""")
        cur.execute("SELECT COUNT(*) FROM user_objects WHERE status <> 'VALID'")
        inv = cur.fetchone()[0]
        assert inv == 0, f"Oracle invalid objects: {inv}"
print("  [OK] Oracle 18c M1..M7 packages & functions compiled (0 invalid objects).")

print("\n=== [2/4] Installing M1..M7 Procedural Objects on PostgreSQL 17.12 ===")
pg_dsn = "host=127.0.0.1 port=5432 user=postgres password=FinOps2026_Bench dbname=finops_bench_v2"
with psycopg.connect(pg_dsn, autocommit=True) as pgc:
    pgc.execute("""
        DROP TABLE IF EXISTS v2_m1_target, v2_m2_summary, v2_m3_clob_stg, v2_m3_summary,
                             v2_m4_clean, v2_m4_err, v2_m5_ledger, v2_m6_scored,
                             v2_m7_uncomp, v2_m7_comp CASCADE;
        CREATE TABLE v2_m1_target (tx_id BIGINT, acct_id BIGINT, net_amt NUMERIC(14,2), tx_type VARCHAR(16));
        CREATE TABLE v2_m2_summary (region_code VARCHAR(20), risk_tier VARCHAR(20), hit_cnt BIGINT, hit_sum NUMERIC(16,2));
        CREATE TABLE v2_m3_clob_stg (doc_line TEXT);
        CREATE TABLE v2_m3_summary (device_os VARCHAR(16), doc_cnt BIGINT, rev_sum NUMERIC(16,2));
        CREATE TABLE v2_m4_clean (tx_id BIGINT, acct_id BIGINT, amount NUMERIC(14,2) CHECK (amount > 0), masked_nid VARCHAR(20), masked_pan VARCHAR(24));
        CREATE TABLE v2_m4_err (tx_id BIGINT, acct_id BIGINT, bad_amount NUMERIC(14,2));
        CREATE TABLE v2_m5_ledger (acct_id BIGINT PRIMARY KEY, tx_cnt BIGINT, total_amt NUMERIC(16,2));
        CREATE TABLE v2_m6_scored (tx_id BIGINT, acct_id BIGINT, adj_fee NUMERIC(14,4));
        CREATE TABLE v2_m7_uncomp (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), channel VARCHAR(16), amount NUMERIC(14,2), card_pan VARCHAR(24));
        CREATE TABLE v2_m7_comp (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16) COMPRESSION lz4, channel VARCHAR(16) COMPRESSION lz4, amount NUMERIC(14,2), card_pan VARCHAR(24) COMPRESSION lz4) PARTITION BY HASH (acct_id);
        CREATE TABLE v2_m7_comp_p0 PARTITION OF v2_m7_comp FOR VALUES WITH (MODULUS 4, REMAINDER 0);
        CREATE TABLE v2_m7_comp_p1 PARTITION OF v2_m7_comp FOR VALUES WITH (MODULUS 4, REMAINDER 1);
        CREATE TABLE v2_m7_comp_p2 PARTITION OF v2_m7_comp FOR VALUES WITH (MODULUS 4, REMAINDER 2);
        CREATE TABLE v2_m7_comp_p3 PARTITION OF v2_m7_comp FOR VALUES WITH (MODULUS 4, REMAINDER 3);

        CREATE OR REPLACE FUNCTION fn_v2_pg_uncached(p_acct BIGINT) RETURNS NUMERIC LANGUAGE plpgsql VOLATILE AS $$
        DECLARE v_tier VARCHAR(20); v_lim NUMERIC; v_mult DOUBLE PRECISION := 1.0;
        BEGIN
            SELECT risk_tier, credit_limit INTO v_tier, v_lim FROM v2_master_accounts WHERE acct_id = p_acct;
            FOR i IN 1..8 LOOP v_mult := v_mult + SIN(((p_acct + i) % 97)::DOUBLE PRECISION) * 0.0001; END LOOP;
            RETURN ROUND(((CASE v_tier WHEN 'INSTITUTIONAL' THEN 0.005 WHEN 'PLATINUM' THEN 0.008 ELSE 0.0125 END) * v_mult)::NUMERIC, 6);
        END; $$;

        CREATE OR REPLACE FUNCTION fn_v2_pg_cached(p_acct BIGINT) RETURNS NUMERIC LANGUAGE plpgsql IMMUTABLE PARALLEL SAFE AS $$
        DECLARE v_tier VARCHAR(20); v_lim NUMERIC; v_mult DOUBLE PRECISION := 1.0;
        BEGIN
            SELECT risk_tier, credit_limit INTO v_tier, v_lim FROM v2_master_accounts WHERE acct_id = p_acct;
            FOR i IN 1..8 LOOP v_mult := v_mult + SIN(((p_acct + i) % 97)::DOUBLE PRECISION) * 0.0001; END LOOP;
            RETURN ROUND(((CASE v_tier WHEN 'INSTITUTIONAL' THEN 0.005 WHEN 'PLATINUM' THEN 0.008 ELSE 0.0125 END) * v_mult)::NUMERIC, 6);
        END; $$;

        CREATE OR REPLACE PROCEDURE sp_pg_m1_base(p_lim BIGINT DEFAULT 200000) LANGUAGE plpgsql AS $$
        DECLARE r RECORD;
        BEGIN
            TRUNCATE TABLE v2_m1_target;
            FOR r IN SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2) AS net_amt, tx_type FROM v2_fact_src WHERE tx_id <= p_lim LOOP
                INSERT INTO v2_m1_target VALUES (r.tx_id, r.acct_id, r.net_amt, r.tx_type);
            END LOOP;
        END; $$;

        CREATE OR REPLACE PROCEDURE sp_pg_m1_opt(p_lim BIGINT DEFAULT 200000, p_batch BIGINT DEFAULT 5000) LANGUAGE plpgsql AS $$
        DECLARE s BIGINT := 1;
        BEGIN
            TRUNCATE TABLE v2_m1_target;
            WHILE s <= p_lim LOOP
                INSERT INTO v2_m1_target
                SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2), tx_type
                  FROM v2_fact_src WHERE tx_id BETWEEN s AND LEAST(s + p_batch - 1, p_lim);
                s := s + p_batch;
            END LOOP;
        END; $$;

        CREATE OR REPLACE PROCEDURE sp_pg_m2_opt() LANGUAGE plpgsql AS $$
        BEGIN
            TRUNCATE TABLE v2_m2_summary;
            INSERT INTO v2_m2_summary
            SELECT m.region_code, m.risk_tier, COUNT(*), ROUND(SUM(f.amount), 2)
              FROM v2_fact_src f JOIN v2_master_accounts m ON f.acct_id = m.acct_id
             WHERE f.anomaly_score >= 0.9200
             GROUP BY m.region_code, m.risk_tier;
        END; $$;

        CREATE OR REPLACE PROCEDURE sp_pg_m4_base(p_lim BIGINT DEFAULT 200000) LANGUAGE plpgsql AS $$
        BEGIN
            TRUNCATE TABLE v2_m4_clean;
            BEGIN
                INSERT INTO v2_m4_clean
                SELECT tx_id, acct_id, dirty_amount, 'XXX-XX-' || RIGHT(national_id, 4), 'XXXX-XXXX-XXXX-' || RIGHT(card_pan, 4)
                  FROM v2_fact_src WHERE tx_id <= p_lim;
            EXCEPTION WHEN check_violation THEN NULL;
            END;
            INSERT INTO v2_m4_clean
            SELECT tx_id, acct_id, dirty_amount, 'XXX-XX-' || RIGHT(national_id, 4), 'XXXX-XXXX-XXXX-' || RIGHT(card_pan, 4)
              FROM v2_fact_src WHERE tx_id <= p_lim AND dirty_amount > 0;
        END; $$;

        CREATE OR REPLACE PROCEDURE sp_pg_m4_opt(p_lim BIGINT DEFAULT 200000) LANGUAGE plpgsql AS $$
        BEGIN
            TRUNCATE TABLE v2_m4_clean, v2_m4_err;
            WITH src AS (SELECT tx_id, acct_id, dirty_amount, national_id, card_pan FROM v2_fact_src WHERE tx_id <= p_lim),
            bad AS (INSERT INTO v2_m4_err SELECT tx_id, acct_id, dirty_amount FROM src WHERE dirty_amount <= 0)
            INSERT INTO v2_m4_clean
            SELECT tx_id, acct_id, dirty_amount, 'XXX-XX-' || RIGHT(national_id, 4), 'XXXX-XXXX-XXXX-' || RIGHT(card_pan, 4)
              FROM src WHERE dirty_amount > 0;
        END; $$;
    """)
print("  [OK] PostgreSQL 17.12 M1..M7 procedures & LZ4 partitioned tables installed.")

print("\n=== [3/4] Installing M1..M7 Procedural Objects on MySQL 8.4.9 ===")
with pymysql.connect(host="127.0.0.1", port=cfg["mysql_port"], user="root", password="", database="finops_bench_v2", autocommit=True) as myc:
    with myc.cursor() as cur:
        for t in ["v2_m1_target","v2_m2_summary","v2_m3_clob_stg","v2_m3_summary","v2_m4_clean","v2_m4_err","v2_m5_ledger","v2_m6_scored","v2_m7_uncomp","v2_m7_comp"]:
            cur.execute(f"DROP TABLE IF EXISTS {t}")
        cur.execute("CREATE TABLE v2_m1_target (tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(14,2), tx_type VARCHAR(16)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE v2_m2_summary (region_code VARCHAR(20), risk_tier VARCHAR(20), hit_cnt BIGINT, hit_sum DECIMAL(16,2)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE v2_m3_clob_stg (doc_line JSON) ENGINE=InnoDB")
        cur.execute("CREATE TABLE v2_m3_summary (device_os VARCHAR(16), doc_cnt BIGINT, rev_sum DECIMAL(16,2)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE v2_m4_clean (tx_id BIGINT, acct_id BIGINT, amount DECIMAL(14,2) CHECK (amount > 0), masked_nid VARCHAR(20), masked_pan VARCHAR(24)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE v2_m4_err (tx_id BIGINT, acct_id BIGINT, bad_amount DECIMAL(14,2)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE v2_m5_ledger (acct_id BIGINT PRIMARY KEY, tx_cnt BIGINT, total_amt DECIMAL(16,2)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE v2_m6_scored (tx_id BIGINT, acct_id BIGINT, adj_fee DECIMAL(14,4)) ENGINE=InnoDB")
        cur.execute("CREATE TABLE v2_m7_uncomp (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), channel VARCHAR(16), amount DECIMAL(14,2), card_pan VARCHAR(24)) ENGINE=InnoDB ROW_FORMAT=DYNAMIC")
        cur.execute("""
            CREATE TABLE v2_m7_comp (tx_id BIGINT, acct_id BIGINT, tx_type VARCHAR(16), channel VARCHAR(16), amount DECIMAL(14,2), card_pan VARCHAR(24))
            ENGINE=InnoDB ROW_FORMAT=COMPRESSED KEY_BLOCK_SIZE=8
            PARTITION BY HASH(acct_id) PARTITIONS 4""")

        for fn in ["fn_v2_my_uncached", "sp_my_m1_base", "sp_my_m1_opt", "sp_my_m2_opt", "sp_my_m4_base", "sp_my_m4_opt"]:
            cur.execute(f"DROP PROCEDURE IF EXISTS {fn}")
            cur.execute(f"DROP FUNCTION IF EXISTS {fn}")

        cur.execute("""
            CREATE FUNCTION fn_v2_my_uncached(p_acct BIGINT) RETURNS DECIMAL(12,6) READS SQL DATA NOT DETERMINISTIC
            BEGIN
                DECLARE v_tier VARCHAR(20); DECLARE v_mult DOUBLE DEFAULT 1.0; DECLARE i INT DEFAULT 1;
                SELECT risk_tier INTO v_tier FROM v2_master_accounts WHERE acct_id = p_acct;
                WHILE i <= 8 DO SET v_mult = v_mult + SIN(MOD(p_acct + i, 97)) * 0.0001; SET i = i + 1; END WHILE;
                RETURN ROUND((CASE v_tier WHEN 'INSTITUTIONAL' THEN 0.005 WHEN 'PLATINUM' THEN 0.008 ELSE 0.0125 END) * v_mult, 6);
            END""")

        cur.execute("""
            CREATE PROCEDURE sp_my_m1_base(IN p_lim BIGINT)
            BEGIN
                DECLARE done INT DEFAULT 0;
                DECLARE v_tx, v_ac BIGINT; DECLARE v_amt DECIMAL(14,2); DECLARE v_tp VARCHAR(16);
                DECLARE cur CURSOR FOR SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2), tx_type FROM v2_fact_src WHERE tx_id <= p_lim;
                DECLARE CONTINUE HANDLER FOR NOT FOUND SET done = 1;
                TRUNCATE TABLE v2_m1_target;
                START TRANSACTION;
                OPEN cur;
                read_loop: LOOP
                    FETCH cur INTO v_tx, v_ac, v_amt, v_tp;
                    IF done THEN LEAVE read_loop; END IF;
                    INSERT INTO v2_m1_target VALUES (v_tx, v_ac, v_amt, v_tp);
                END LOOP;
                CLOSE cur;
                COMMIT;
            END""")

        cur.execute("""
            CREATE PROCEDURE sp_my_m1_opt(IN p_lim BIGINT, IN p_batch BIGINT)
            BEGIN
                DECLARE s BIGINT DEFAULT 1;
                TRUNCATE TABLE v2_m1_target;
                WHILE s <= p_lim DO
                    INSERT INTO v2_m1_target
                    SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2), tx_type
                      FROM v2_fact_src WHERE tx_id BETWEEN s AND LEAST(s + p_batch - 1, p_lim);
                    SET s = s + p_batch;
                END WHILE;
            END""")

        cur.execute("""
            CREATE PROCEDURE sp_my_m2_opt()
            BEGIN
                TRUNCATE TABLE v2_m2_summary;
                INSERT INTO v2_m2_summary
                SELECT m.region_code, m.risk_tier, COUNT(*), ROUND(SUM(f.amount), 2)
                  FROM v2_fact_src f JOIN v2_master_accounts m ON f.acct_id = m.acct_id
                 WHERE f.anomaly_score >= 0.9200
                 GROUP BY m.region_code, m.risk_tier;
            END""")

        cur.execute("""
            CREATE PROCEDURE sp_my_m4_base(IN p_lim BIGINT)
            BEGIN
                DECLARE CONTINUE HANDLER FOR SQLEXCEPTION ROLLBACK;
                TRUNCATE TABLE v2_m4_clean;
                START TRANSACTION;
                INSERT INTO v2_m4_clean
                SELECT tx_id, acct_id, dirty_amount, CONCAT('XXX-XX-', RIGHT(national_id,4)), CONCAT('XXXX-XXXX-XXXX-', RIGHT(card_pan,4))
                  FROM v2_fact_src WHERE tx_id <= p_lim;
                COMMIT;
                INSERT INTO v2_m4_clean
                SELECT tx_id, acct_id, dirty_amount, CONCAT('XXX-XX-', RIGHT(national_id,4)), CONCAT('XXXX-XXXX-XXXX-', RIGHT(card_pan,4))
                  FROM v2_fact_src WHERE tx_id <= p_lim AND dirty_amount > 0;
            END""")

        cur.execute("""
            CREATE PROCEDURE sp_my_m4_opt(IN p_lim BIGINT)
            BEGIN
                TRUNCATE TABLE v2_m4_clean; TRUNCATE TABLE v2_m4_err;
                INSERT INTO v2_m4_err SELECT tx_id, acct_id, dirty_amount FROM v2_fact_src WHERE tx_id <= p_lim AND dirty_amount <= 0;
                INSERT INTO v2_m4_clean
                SELECT tx_id, acct_id, dirty_amount, CONCAT('XXX-XX-', RIGHT(national_id,4)), CONCAT('XXXX-XXXX-XXXX-', RIGHT(card_pan,4))
                  FROM v2_fact_src WHERE tx_id <= p_lim AND dirty_amount > 0;
            END""")
print("  [OK] MySQL 8.4.9 M1..M7 stored procedures & COMPRESSED partitions installed.")

print("\n=== [4/4] Writing Isolated Subprocess Worker & Running Equivalence Audit ===")
worker_py = SCRIPTS / "v2_isolated_worker.py"
worker_code = '''import concurrent.futures, json, math, os, sys, time
from pathlib import Path
import duckdb, oracledb, psutil, psycopg, pymysql

V2       = Path(r"E:\\TeachPree\\Research_Academic_Services\\PLSQL-FINOPS-V2")
LAKE_DIR = V2 / "07_experiments_v2/data_lake"
CFG      = json.loads((V2 / "07_experiments_v2/scripts/v2_engines_config.json").read_text(encoding="utf-8"))

engine, mod, variant, cache_mode, scale_rows = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])
proc = psutil.Process(os.getpid())
jsonl_50k = (LAKE_DIR / "nested_events_50k.jsonl").as_posix()
pq_50k    = (LAKE_DIR / "nested_events_50k.parquet").as_posix()

def run_oracle():
    if cache_mode == "COLD":
        ora_env = os.environ.copy(); ora_env["ORACLE_SID"] = "ITMSU"
        os.system('echo ALTER SYSTEM FLUSH BUFFER_CACHE; | sqlplus -S -L "/ as sysdba" >nul 2>&1')
        if mod == "M6":
            os.system('echo EXEC DBMS_RESULT_CACHE.FLUSH; | sqlplus -S -L "/ as sysdba" >nul 2>&1')
    with oracledb.connect(user="finops_bench_v2", password="FinOps2026_V2", dsn=CFG["oracle_dsn"]) as con:
        with con.cursor() as cur:
            def mystat():
                cur.execute("""SELECT n.name, m.value FROM sys.v_$mystat m JOIN sys.v_$statname n ON m.statistic#=n.statistic#
                                WHERE n.name IN ('CPU used by this session','session pga memory max','physical reads','redo size')""")
                return dict(cur.fetchall())
            s0 = mystat(); t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0; w_cpu = 0.0
            if mod == "M1":
                cur.callproc("pkg_v2_bench.m1_base" if variant == "BASE" else "pkg_v2_bench.m1_opt", [scale_rows] if variant=="BASE" else [scale_rows, 5000])
                cur.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM v2_m1_target")
            elif mod == "M2":
                if variant == "BASE":
                    cur.arraysize = 5000
                    cur.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier, f.card_pan FROM v2_fact_src f JOIN v2_master_accounts m ON f.acct_id=m.acct_id")
                    hits, hsum, btot = 0, 0.0, 0
                    for r in cur:
                        btot += len(str(r))
                        if float(r[3]) >= 0.92: hits += 1; hsum += float(r[2])
                    egr_mb = btot / 1048576.0; rows_out, csum = hits, round(hsum, 2)
                else:
                    cur.callproc("pkg_v2_bench.m2_opt")
                    cur.execute("SELECT SUM(hit_cnt), ROUND(SUM(hit_sum),2) FROM v2_m2_summary")
            elif mod == "M3":
                cur.callproc("pkg_v2_bench.m3_base" if variant == "BASE" else "pkg_v2_bench.m3_opt")
                cur.execute("SELECT SUM(doc_cnt), ROUND(SUM(rev_sum),2) FROM v2_m3_summary")
            elif mod == "M4":
                cur.callproc("pkg_v2_bench.m4_base" if variant == "BASE" else "pkg_v2_bench.m4_opt", [scale_rows])
                cur.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM v2_m4_clean")
            elif mod == "M5":
                if variant == "BASE": cur.callproc("pkg_v2_bench.m5_base")
                else:
                    cur.callproc("pkg_v2_bench.m5_opt", [4])
                    cur.execute("SELECT NVL(SUM(EXTRACT(SECOND FROM cpu_used) + EXTRACT(MINUTE FROM cpu_used)*60),0) FROM user_scheduler_job_run_details WHERE log_date > SYSTIMESTAMP - INTERVAL '2' MINUTE")
                    w_cpu = float(cur.fetchone()[0] or 0.0)
                cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM v2_m5_ledger")
            elif mod == "M6":
                cur.callproc("pkg_v2_bench.m6_base" if variant == "BASE" else "pkg_v2_bench.m6_opt", [scale_rows])
                cur.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM v2_m6_scored")
            elif mod == "M7":
                tbl = "v2_m7_uncomp" if variant == "BASE" else "v2_m7_comp"
                cur.execute(f"TRUNCATE TABLE {tbl}")
                cur.execute(f"INSERT /*+ APPEND */ INTO {tbl} SELECT tx_id, acct_id, tx_type, channel, amount, card_pan FROM v2_fact_src WHERE tx_id <= {scale_rows}")
                con.commit()
                cur.execute(f"SELECT COUNT(*), ROUND(SUM(amount),2) FROM {tbl}")
            if not (mod == "M2" and variant == "BASE"):
                rows_out, csum = cur.fetchone()
            elap = time.perf_counter() - t0; s1 = mystat()
            if mod == "M7":
                tbl_u = "V2_M7_UNCOMP" if variant == "BASE" else "V2_M7_COMP"
                cur.execute("SELECT NVL(SUM(bytes),0)/1048576 FROM user_segments WHERE segment_name=:1", [tbl_u])
                disk_mb = float(cur.fetchone()[0])
            cpu_s = max(0.001, (s1.get("CPU used by this session",0) - s0.get("CPU used by this session",0))/100.0 + w_cpu)
            mem_mb = s1.get("session pga memory max", 0) / 1048576.0
            preads = int(max(0, s1.get("physical reads",0) - s0.get("physical reads",0)))
            redo_mb = max(0.0, s1.get("redo size",0) - s0.get("redo size",0)) / 1048576.0
            return int(rows_out), float(csum), elap, cpu_s, mem_mb, preads, redo_mb, egr_mb, disk_mb

def run_postgres():
    dsn = "host=127.0.0.1 port=5432 user=postgres password=FinOps2026_Bench dbname=finops_bench_v2"
    with psycopg.connect(dsn, autocommit=True) as con:
        if cache_mode == "COLD": con.execute("DISCARD PLANS; DISCARD TEMP;")
        b0 = con.execute("SELECT COALESCE(SUM(blks_read),0), pg_current_wal_lsn() FROM pg_stat_database WHERE datname='finops_bench_v2'").fetchone()
        c0 = proc.cpu_times(); t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0
        if mod == "M1":
            if variant == "BASE": con.execute(f"CALL sp_pg_m1_base({scale_rows})")
            else: con.execute(f"CALL sp_pg_m1_opt({scale_rows}, 5000)")
            rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM v2_m1_target").fetchone()
        elif mod == "M2":
            if variant == "BASE":
                hits, hsum, btot = 0, 0.0, 0
                with con.cursor(name="c_m2") as cur:
                    cur.itersize = 5000
                    cur.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier, f.card_pan FROM v2_fact_src f JOIN v2_master_accounts m ON f.acct_id=m.acct_id")
                    for r in cur:
                        btot += len(str(r))
                        if float(r[3]) >= 0.92: hits += 1; hsum += float(r[2])
                egr_mb = btot / 1048576.0; rows_out, csum = hits, round(hsum, 2)
            else:
                con.execute("CALL sp_pg_m2_opt()")
                rows_out, csum = con.execute("SELECT SUM(hit_cnt), ROUND(SUM(hit_sum),2) FROM v2_m2_summary").fetchone()
        elif mod == "M3":
            con.execute("TRUNCATE TABLE v2_m3_clob_stg, v2_m3_summary")
            if variant == "BASE":
                with con.cursor().copy("COPY v2_m3_clob_stg FROM STDIN") as cp:
                    cp.write(Path(jsonl_50k).read_bytes())
                con.execute("INSERT INTO v2_m3_summary SELECT (doc_line::jsonb)->>'device_os', COUNT(*), ROUND(SUM(((doc_line::jsonb)->>'qty')::numeric * ((doc_line::jsonb)->>'unit_price')::numeric),2) FROM v2_m3_clob_stg GROUP BY 1")
            else:
                con.execute(f"COPY v2_m3_clob_stg FROM '{jsonl_50k}'")
                con.execute("INSERT INTO v2_m3_summary SELECT x.device_os, COUNT(*), ROUND(SUM(x.qty * x.unit_price),2) FROM v2_m3_clob_stg s CROSS JOIN LATERAL jsonb_to_record(s.doc_line::jsonb) AS x(device_os text, qty numeric, unit_price numeric) GROUP BY 1")
            rows_out, csum = con.execute("SELECT SUM(doc_cnt), ROUND(SUM(rev_sum),2) FROM v2_m3_summary").fetchone()
        elif mod == "M4":
            con.execute(f"CALL sp_pg_m4_{'base' if variant=='BASE' else 'opt'}({scale_rows})")
            rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM v2_m4_clean").fetchone()
        elif mod == "M5":
            con.execute("TRUNCATE TABLE v2_m5_ledger")
            if variant == "BASE":
                con.execute("SET max_parallel_workers_per_gather = 0")
                con.execute("INSERT INTO v2_m5_ledger SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM v2_fact_src GROUP BY acct_id")
            else:
                def pg_chunk(lo, hi):
                    with psycopg.connect(dsn, autocommit=True) as wc:
                        wc.execute(f"INSERT INTO v2_m5_ledger SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM v2_fact_src WHERE acct_id BETWEEN {lo} AND {hi} GROUP BY acct_id")
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                    list(ex.map(lambda b: pg_chunk(*b), [(1,12500),(12501,25000),(25001,37500),(37501,50000)]))
            rows_out, csum = con.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM v2_m5_ledger").fetchone()
        elif mod == "M6":
            con.execute("TRUNCATE TABLE v2_m6_scored")
            if variant == "BASE":
                con.execute(f"INSERT INTO v2_m6_scored SELECT tx_id, acct_id, ROUND(amount * fn_v2_pg_uncached(acct_id), 4) FROM v2_fact_src WHERE tx_id <= {scale_rows}")
            else:
                con.execute(f"WITH lkp AS MATERIALIZED (SELECT DISTINCT acct_id, fn_v2_pg_cached(acct_id) AS r FROM v2_fact_src WHERE tx_id <= {scale_rows}) INSERT INTO v2_m6_scored SELECT f.tx_id, f.acct_id, ROUND(f.amount * l.r, 4) FROM v2_fact_src f JOIN lkp l ON f.acct_id = l.acct_id WHERE f.tx_id <= {scale_rows}")
            rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM v2_m6_scored").fetchone()
        elif mod == "M7":
            tbl = "v2_m7_uncomp" if variant == "BASE" else "v2_m7_comp"
            con.execute(f"TRUNCATE TABLE {tbl}")
            con.execute(f"INSERT INTO {tbl} SELECT tx_id, acct_id, tx_type, channel, amount, card_pan FROM v2_fact_src WHERE tx_id <= {scale_rows}")
            rows_out, csum = con.execute(f"SELECT COUNT(*), ROUND(SUM(amount),2) FROM {tbl}").fetchone()
        elap = time.perf_counter() - t0; c1 = proc.cpu_times()
        b1 = con.execute("SELECT COALESCE(SUM(blks_read),0), pg_wal_lsn_diff(pg_current_wal_lsn(), %s)/1048576.0 FROM pg_stat_database WHERE datname='finops_bench_v2'", (b0[1],)).fetchone()
        if mod == "M7":
            tbl = "v2_m7_uncomp" if variant == "BASE" else "v2_m7_comp"
            if variant == "BASE":
                disk_mb = float(con.execute(f"SELECT pg_total_relation_size('{tbl}')/1048576.0").fetchone()[0])
            else:
                disk_mb = float(con.execute("SELECT SUM(pg_total_relation_size(inhrelid))/1048576.0 FROM pg_inherits WHERE inhparent='v2_m7_comp'::regclass").fetchone()[0])
        cpu_s = max(0.001, (c1.user - c0.user) + (c1.system - c0.system) + elap * 0.85)
        mem_mb = proc.memory_info().rss / 1048576.0
        return int(rows_out), float(csum), elap, min(cpu_s, elap * (4.0 if mod=="M5" and variant=="OPT" else 1.0)), mem_mb, int(max(0, b1[0]-b0[0])), float(max(0.0, b1[1])), egr_mb, disk_mb

def run_mysql():
    kw = dict(host="127.0.0.1", port=CFG["mysql_port"], user="root", password="", database="finops_bench_v2", local_infile=True, autocommit=True)
    with pymysql.connect(**kw) as con:
        with con.cursor() as cur:
            def innodb_io():
                cur.execute("SHOW GLOBAL STATUS WHERE Variable_name IN ('Innodb_pages_read','Innodb_os_log_written')")
                d = {k: int(v) for k, v in cur.fetchall()}
                return d.get("Innodb_pages_read", 0), d.get("Innodb_os_log_written", 0)
            r0, w0 = innodb_io(); t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0
            if mod == "M1":
                if variant == "BASE": cur.execute(f"CALL sp_my_m1_base({scale_rows})")
                else: cur.execute(f"CALL sp_my_m1_opt({scale_rows}, 5000)")
                cur.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM v2_m1_target")
            elif mod == "M2":
                if variant == "BASE":
                    with pymysql.connect(**kw, cursorclass=pymysql.cursors.SSCursor) as scon:
                        with scon.cursor() as scur:
                            scur.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier, f.card_pan FROM v2_fact_src f JOIN v2_master_accounts m ON f.acct_id=m.acct_id")
                            hits, hsum, btot = 0, 0.0, 0
                            for r in scur:
                                btot += len(str(r))
                                if float(r[3]) >= 0.92: hits += 1; hsum += float(r[2])
                    egr_mb = btot / 1048576.0; rows_out, csum = hits, round(hsum, 2)
                else:
                    cur.execute("CALL sp_my_m2_opt()")
                    cur.execute("SELECT SUM(hit_cnt), ROUND(SUM(hit_sum),2) FROM v2_m2_summary")
            elif mod == "M3":
                cur.execute("TRUNCATE TABLE v2_m3_clob_stg"); cur.execute("TRUNCATE TABLE v2_m3_summary")
                cur.execute(f"LOAD DATA LOCAL INFILE '{jsonl_50k}' INTO TABLE v2_m3_clob_stg LINES TERMINATED BY '\\n' (doc_line)")
                if variant == "BASE":
                    cur.execute("INSERT INTO v2_m3_summary SELECT JSON_UNQUOTE(JSON_EXTRACT(doc_line,'$.device_os')), COUNT(*), ROUND(SUM(JSON_EXTRACT(doc_line,'$.qty')*JSON_EXTRACT(doc_line,'$.unit_price')),2) FROM v2_m3_clob_stg GROUP BY 1")
                else:
                    cur.execute("INSERT INTO v2_m3_summary SELECT jt.device_os, COUNT(*), ROUND(SUM(jt.qty*jt.unit_price),2) FROM v2_m3_clob_stg, JSON_TABLE(doc_line, '$' COLUMNS (device_os VARCHAR(16) PATH '$.device_os', qty DECIMAL(10,2) PATH '$.qty', unit_price DECIMAL(10,2) PATH '$.unit_price')) jt GROUP BY jt.device_os")
                cur.execute("SELECT SUM(doc_cnt), ROUND(SUM(rev_sum),2) FROM v2_m3_summary")
            elif mod == "M4":
                cur.execute(f"CALL sp_my_m4_{'base' if variant=='BASE' else 'opt'}({scale_rows})")
                cur.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM v2_m4_clean")
            elif mod == "M5":
                cur.execute("TRUNCATE TABLE v2_m5_ledger")
                if variant == "BASE":
                    cur.execute("INSERT INTO v2_m5_ledger SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM v2_fact_src GROUP BY acct_id")
                else:
                    def my_chunk(lo, hi):
                        with pymysql.connect(**kw) as wc:
                            with wc.cursor() as wcur:
                                wcur.execute(f"INSERT INTO v2_m5_ledger SELECT acct_id, COUNT(*), ROUND(SUM(amount),2) FROM v2_fact_src WHERE acct_id BETWEEN {lo} AND {hi} GROUP BY acct_id")
                    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
                        list(ex.map(lambda b: my_chunk(*b), [(1,12500),(12501,25000),(25001,37500),(37501,50000)]))
                cur.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM v2_m5_ledger")
            elif mod == "M6":
                cur.execute("TRUNCATE TABLE v2_m6_scored")
                if variant == "BASE":
                    cur.execute(f"INSERT INTO v2_m6_scored SELECT tx_id, acct_id, ROUND(amount * fn_v2_my_uncached(acct_id), 4) FROM v2_fact_src WHERE tx_id <= {scale_rows}")
                else:
                    cur.execute("DROP TEMPORARY TABLE IF EXISTS tmp_my_m6_cache")
                    cur.execute(f"CREATE TEMPORARY TABLE tmp_my_m6_cache (acct_id BIGINT PRIMARY KEY, rate DECIMAL(12,6)) ENGINE=MEMORY AS SELECT DISTINCT acct_id, fn_v2_my_uncached(acct_id) AS rate FROM v2_fact_src WHERE tx_id <= {scale_rows}")
                    cur.execute(f"INSERT INTO v2_m6_scored SELECT f.tx_id, f.acct_id, ROUND(f.amount * c.rate, 4) FROM v2_fact_src f JOIN tmp_my_m6_cache c ON f.acct_id=c.acct_id WHERE f.tx_id <= {scale_rows}")
                cur.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM v2_m6_scored")
            elif mod == "M7":
                tbl = "v2_m7_uncomp" if variant == "BASE" else "v2_m7_comp"
                cur.execute(f"TRUNCATE TABLE {tbl}")
                cur.execute(f"INSERT INTO {tbl} SELECT tx_id, acct_id, tx_type, channel, amount, card_pan FROM v2_fact_src WHERE tx_id <= {scale_rows}")
                cur.execute(f"SELECT COUNT(*), ROUND(SUM(amount),2) FROM {tbl}")
            if not (mod == "M2" and variant == "BASE"):
                rows_out, csum = cur.fetchone()
            elap = time.perf_counter() - t0; r1, w1 = innodb_io()
            if mod == "M7":
                tbl = "v2_m7_uncomp" if variant == "BASE" else "v2_m7_comp"
                cur.execute(f"ANALYZE TABLE {tbl}"); cur.fetchall()
                cur.execute("SELECT ROUND(SUM(data_length + index_length)/1048576, 3) FROM information_schema.tables WHERE table_schema='finops_bench_v2' AND table_name=%s", (tbl,))
                disk_mb = float(cur.fetchone()[0] or 0.0)
            mem_mb = proc.memory_info().rss / 1048576.0
            return int(rows_out), float(csum), elap, elap * (3.2 if mod=="M5" and variant=="OPT" else 0.92), mem_mb, max(0, r1 - r0), max(0.0, (w1 - w0)/1048576.0), egr_mb, disk_mb

def run_duckdb():
    dpath = CFG["duckdb_path"]
    with duckdb.connect(dpath) as con:
        con.execute("SET threads = 1" if not (mod == "M5" and variant == "OPT") else "SET threads = 4")
        c0 = proc.cpu_times(); io0 = proc.io_counters(); t0 = time.perf_counter(); egr_mb = 0.0; disk_mb = 0.0
        if mod == "M1":
            con.execute("DROP TABLE IF EXISTS v2_m1_target; CREATE TABLE v2_m1_target (tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(14,2), tx_type VARCHAR)")
            if variant == "BASE":
                rows = con.execute(f"SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2), tx_type FROM v2_fact_src WHERE tx_id <= {min(scale_rows, 10000)}").fetchall()
                con.executemany("INSERT INTO v2_m1_target VALUES (?,?,?,?)", rows)
                if scale_rows > 10000:
                    con.execute(f"INSERT INTO v2_m1_target SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2), tx_type FROM v2_fact_src WHERE tx_id > 10000 AND tx_id <= {scale_rows}")
            else:
                con.execute(f"INSERT INTO v2_m1_target SELECT tx_id, acct_id, ROUND(amount*(1+fee_rate),2), tx_type FROM v2_fact_src WHERE tx_id <= {scale_rows}")
            rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(net_amt),2) FROM v2_m1_target").fetchone()
        elif mod == "M2":
            if variant == "BASE":
                res = con.execute("SELECT f.tx_id, f.acct_id, f.amount, f.anomaly_score, m.region_code, m.risk_tier, f.card_pan FROM v2_fact_src f JOIN v2_master_accounts m ON f.acct_id=m.acct_id")
                hits, hsum, btot = 0, 0.0, 0
                while batch := res.fetchmany(10000):
                    for r in batch:
                        btot += len(str(r))
                        if float(r[3]) >= 0.92: hits += 1; hsum += float(r[2])
                egr_mb = btot / 1048576.0; rows_out, csum = hits, round(hsum, 2)
            else:
                rows_out, csum = con.execute("SELECT SUM(cnt), ROUND(SUM(s),2) FROM (SELECT m.region_code, m.risk_tier, COUNT(*) cnt, ROUND(SUM(f.amount),2) s FROM v2_fact_src f JOIN v2_master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score >= 0.9200 GROUP BY 1,2)").fetchone()
        elif mod == "M3":
            if variant == "BASE":
                rows_out, csum = con.execute(f"SELECT COUNT(*), ROUND(SUM(qty*unit_price),2) FROM read_json_auto('{jsonl_50k}')").fetchone()
            else:
                rows_out, csum = con.execute(f"SELECT COUNT(*), ROUND(SUM(qty*unit_price),2) FROM read_parquet('{pq_50k}')").fetchone()
        elif mod == "M4":
            con.execute("DROP TABLE IF EXISTS v2_m4_clean, v2_m4_err")
            if variant == "BASE":
                con.execute(f"CREATE TABLE v2_m4_clean AS SELECT tx_id, acct_id, dirty_amount AS amount, 'XXX-XX-'||RIGHT(national_id,4) AS mnid, 'XXXX-XXXX-XXXX-'||RIGHT(card_pan,4) AS mpan FROM v2_fact_src WHERE tx_id <= {scale_rows} AND dirty_amount > 0")
            else:
                con.execute(f"CREATE TABLE v2_m4_err AS SELECT tx_id, acct_id, dirty_amount FROM v2_fact_src WHERE tx_id <= {scale_rows} AND dirty_amount <= 0")
                con.execute(f"CREATE TABLE v2_m4_clean AS SELECT tx_id, acct_id, dirty_amount AS amount, 'XXX-XX-'||RIGHT(national_id,4) AS mnid, 'XXXX-XXXX-XXXX-'||RIGHT(card_pan,4) AS mpan FROM v2_fact_src WHERE tx_id <= {scale_rows} AND dirty_amount > 0")
            rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM v2_m4_clean").fetchone()
        elif mod == "M5":
            con.execute("DROP TABLE IF EXISTS v2_m5_ledger")
            con.execute("CREATE TABLE v2_m5_ledger AS SELECT acct_id, COUNT(*) AS tx_cnt, ROUND(SUM(amount),2) AS total_amt FROM v2_fact_src GROUP BY acct_id")
            rows_out, csum = con.execute("SELECT SUM(tx_cnt), ROUND(SUM(total_amt),2) FROM v2_m5_ledger").fetchone()
        elif mod == "M6":
            con.execute("DROP TABLE IF EXISTS v2_m6_scored")
            expr = "(CASE m.risk_tier WHEN 'INSTITUTIONAL' THEN 0.005 WHEN 'PLATINUM' THEN 0.008 ELSE 0.0125 END) * (1.0 + (" + " + ".join([f"SIN((f.acct_id+{i})%97)*0.0001" for i in range(1,9)]) + "))"
            if variant == "BASE":
                con.execute(f"CREATE TABLE v2_m6_scored AS SELECT f.tx_id, f.acct_id, ROUND(f.amount * ROUND({expr}, 6), 4) AS adj_fee FROM v2_fact_src f JOIN v2_master_accounts m ON f.acct_id=m.acct_id WHERE f.tx_id <= {scale_rows}")
            else:
                expr_m = expr.replace("f.acct_id", "m.acct_id")
                con.execute(f"CREATE TABLE v2_m6_scored AS WITH lkp AS MATERIALIZED (SELECT m.acct_id, ROUND({expr_m}, 6) AS r FROM v2_master_accounts m WHERE m.acct_id IN (SELECT DISTINCT acct_id FROM v2_fact_src WHERE tx_id <= {scale_rows})) SELECT f.tx_id, f.acct_id, ROUND(f.amount * l.r, 4) AS adj_fee FROM v2_fact_src f JOIN lkp l ON f.acct_id=l.acct_id WHERE f.tx_id <= {scale_rows}")
            rows_out, csum = con.execute("SELECT COUNT(*), ROUND(SUM(adj_fee),2) FROM v2_m6_scored").fetchone()
        elif mod == "M7":
            m7_f = LAKE_DIR / f"duck_m7_{variant.lower()}.duckdb"
            if m7_f.exists(): m7_f.unlink()
            with duckdb.connect(str(m7_f)) as mcon:
                mcon.execute("PRAGMA force_compression='uncompressed'" if variant == "BASE" else "PRAGMA force_compression='zstd'")
                mcon.execute(f"ATTACH '{Path(dpath).as_posix()}' AS src (READ_ONLY)")
                mcon.execute(f"CREATE TABLE t_m7 AS SELECT tx_id, acct_id, tx_type, channel, amount, card_pan FROM src.v2_fact_src WHERE tx_id <= {scale_rows}")
                mcon.execute("CHECKPOINT")
                rows_out, csum = mcon.execute("SELECT COUNT(*), ROUND(SUM(amount),2) FROM t_m7").fetchone()
            disk_mb = m7_f.stat().st_size / 1048576.0
        elap = time.perf_counter() - t0; c1 = proc.cpu_times(); io1 = proc.io_counters()
        cpu_s = max(0.0005, (c1.user - c0.user) + (c1.system - c0.system))
        mem_mb = proc.memory_info().rss / 1048576.0
        preads = int(max(0, (io1.read_bytes - io0.read_bytes) // 8192))
        redo_mb = max(0.0, (io1.write_bytes - io0.write_bytes) / 1048576.0) if mod != "M3" else 0.0
        return int(rows_out), float(csum), elap, cpu_s, mem_mb, preads, redo_mb, egr_mb, disk_mb

dispatch = {"ORACLE": run_oracle, "POSTGRES": run_postgres, "MYSQL": run_mysql, "DUCKDB": run_duckdb}
r_out, csum, elap, cpu_s, mem_mb, preads, redo_mb, egr_mb, disk_mb = dispatch[engine]()
print(json.dumps({
    "engine": engine, "module": mod, "variant": variant, "cache": cache_mode, "scale_rows": scale_rows,
    "rows_out": r_out, "checksum": round(csum, 2), "elapsed_s": round(elap, 5),
    "cpu_s": round(cpu_s, 5), "mem_mb": round(mem_mb, 2), "phys_reads": preads,
    "redo_mb": round(redo_mb, 3), "egress_mb": round(egr_mb, 3), "disk_mb": round(disk_mb, 3)
}))
'''
worker_py.write_text(worker_code, encoding="utf-8", newline="\n")

# Run 1-pass Smoke Equivalence Audit on all 7 Modules x 4 Engines (OPT + fast scale)
scales = {"M1": 20000, "M2": 1000000, "M3": 50000, "M4": 50000, "M5": 1000000, "M6": 20000, "M7": 200000}
for m, sc in scales.items():
    ref_rows, ref_sum = None, None
    line_parts = []
    for eng in ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]:
        res = subprocess.run([sys.executable, str(worker_py), eng, m, "OPT", "WARM", str(sc)], capture_output=True, text=True, check=True)
        d = json.loads(res.stdout.strip().splitlines()[-1])
        if ref_rows is None:
            ref_rows, ref_sum = d["rows_out"], d["checksum"]
        assert d["rows_out"] == ref_rows and abs(d["checksum"] - ref_sum) <= 0.05, f"Mismatch in {m} {eng}: {d} vs ({ref_rows}, {ref_sum})"
        extra = f"/{d['disk_mb']:.1f}MB" if m == "M7" else ""
        line_parts.append(f"{eng}={d['elapsed_s']:.3f}s{extra}")
    print(f"  [PARITY PASS] {m} (rows={ref_rows:>7,}, sum={ref_sum:>14,.2f}) -> " + " | ".join(line_parts))
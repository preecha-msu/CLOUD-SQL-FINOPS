import os
import concurrent.futures, csv, datetime, hashlib, json, random, ssl, statistics, subprocess, sys, threading, time, urllib.parse, urllib.request
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

V2        = Path(os.environ.get("FINOPS_ROOT", "/mnt/pd_ssd/finops_workspace"))
STACK_DIR = Path(os.environ.get("FINOPS_STACK_DIR", str(V2 / "portable_runner")))
RAW_OUT   = V2 / "07_experiments_v2/raw_logs_5engines_oss"
RAW_OUT.mkdir(parents=True, exist_ok=True)

COMPOSE_F = STACK_DIR / "docker-compose.locked.yml"
MAN_PATH  = STACK_DIR / "VERSION_PARITY_MANIFEST.json"
LAKE_500K = Path(os.environ.get("FINOPS_LAKE_DIR", "/mnt/pd_ssd/finops_data_lake") + "/core_500k")
GT_500K   = json.loads((LAKE_500K / "ground_truth_500k.json").read_text(encoding="utf-8"))
PASS      = "FinOps2026_Bench"

MAN         = json.loads(MAN_PATH.read_text(encoding="utf-8"))
PY_BASE_IMG = MAN["locked_images"]["py_base"]["locked_digest_ref"]
CSV_OUT     = RAW_OUT / "telemetry_onprem_concurrency_5engines_150runs.csv"

def dec2(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

# Pre-compute exact decimal ground-truth sums for CONC_MIXED_RW (C * 5,000 rows: 5K, 20K, 40K)
print("=== [STEP C1.4A] Computing Exact Decimal Ground Truth for C={1, 4, 8} Disjoint Write Slices ===", flush=True)
MULT_M1 = Decimal("1.0125")
slice_sums = {1: Decimal("0.00"), 4: Decimal("0.00"), 8: Decimal("0.00")}
with open(LAKE_500K / "fact_tx.csv", "r", encoding="utf-8") as ff:
    for r in csv.DictReader(ff):
        tid = int(r["tx_id"])
        if tid > 40000:
            break
        net = (Decimal(r["amount"]) * MULT_M1).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if tid <= 5000:  slice_sums[1] += net
        if tid <= 20000: slice_sums[4] += net
        if tid <= 40000: slice_sums[8] += net

EXP_M2_ROWS = int(GT_500K["M2"]["rows_out"])
EXP_M2_SUM  = dec2(GT_500K["M2"]["checksum"])
EXP_M5_ROWS = int(GT_500K["M5"]["rows_out"])
EXP_M5_SUM  = dec2(GT_500K["M5"]["checksum"])
print(f"  [OK] Write-Slice Checksums: C=1(5K)={slice_sums[1]:,.2f} | C=4(20K)={slice_sums[4]:,.2f} | C=8(40K)={slice_sums[8]:,.2f}", flush=True)

def compose_cmd(args: list, check: bool = True):
    r = subprocess.run(["docker", "compose", "-f", str(COMPOSE_F)] + args, cwd=str(STACK_DIR), capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"compose {args} failed:\n{r.stderr}\n{r.stdout}")
    return r

def stop_all():
    for p in ["pg17", "mysql84", "mariadb_plsql", "clickhouse", "duckdb"]:
        compose_cmd(["--profile", p, "stop"], check=False)

def flush_os_page_cache():
    subprocess.run(
        ["docker", "run", "--rm", "--privileged", PY_BASE_IMG, "sh", "-c", "sync && echo 3 > /proc/sys/vm/drop_caches"],
        check=True, capture_output=True
    )

def dexec(cname: str, cmd: list, stdin_txt: str = None, check: bool = True) -> str:
    r = subprocess.run(["docker", "exec", "-i", cname] + cmd, input=stdin_txt, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"exec {cname} failed:\n{r.stderr}\n{r.stdout}")
    return r.stdout.strip()

def wait_ready(prof: str, cname: str):
    for _ in range(90):
        try:
            if prof == "pg17":
                dexec(cname, ["env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atc", "SELECT 1;"])
            elif prof == "mysql84":
                dexec(cname, ["mysql", "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
            elif prof == "mariadb_plsql":
                dexec(cname, ["mariadb", "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Nse", "SELECT 1;"])
            elif prof == "clickhouse":
                dexec(cname, ["clickhouse-client", "--password", PASS, "-q", "SELECT 1;"])
            elif prof == "duckdb":
                dexec(cname, ["python3", "-c", "print(1)"])
            return
        except Exception:
            time.sleep(2.0)
    raise RuntimeError(f"Timeout waiting for {cname}")

def read_cgroup_snapshot(cname: str) -> dict:
    raw = dexec(
        cname,
        [
            "sh", "-c",
            "cat /sys/fs/cgroup/cpu.stat 2>/dev/null; echo '===SEP==='; "
            "cat /sys/fs/cgroup/memory.current 2>/dev/null; echo '===SEP==='; "
            "cat /sys/fs/cgroup/io.stat 2>/dev/null; true"
        ]
    )
    parts = raw.split("===SEP===")
    cpu_usec, mem_bytes, rbytes, wbytes = 0, 0, 0, 0
    for ln in (parts[0] if len(parts) > 0 else "").splitlines():
        t = ln.split()
        if len(t) >= 2 and t[0] == "usage_usec": cpu_usec = int(t[1]); break
    for ln in (parts[1] if len(parts) > 1 else "").splitlines():
        if ln.strip().isdigit(): mem_bytes = int(ln.strip()); break
    for ln in (parts[2] if len(parts) > 2 else "").splitlines():
        for tok in ln.split():
            if tok.startswith("rbytes="): rbytes += int(tok.split("=", 1)[1])
            elif tok.startswith("wbytes="): wbytes += int(tok.split("=", 1)[1])
    return {"cpu_usec": cpu_usec, "mem_bytes": mem_bytes, "rbytes": rbytes, "wbytes": wbytes}

def connect_pymysql_safe(port: int):
    import pymysql
    try:
        return pymysql.connect(host="127.0.0.1", port=port, user="root", password=PASS, database="finops_bench", autocommit=True)
    except Exception:
        sctx = ssl.create_default_context(); sctx.check_hostname = False; sctx.verify_mode = ssl.CERT_NONE
        return pymysql.connect(host="127.0.0.1", port=port, user="root", password=PASS, database="finops_bench", ssl=sctx, autocommit=True)

def pct95(vals: list) -> float:
    if len(vals) == 1:
        return vals[0]
    s = sorted(vals)
    idx = min(len(s) - 1, int(round(0.95 * (len(s) - 1))))
    return s[idx]

def run_concurrency_burst(eng: str, mode: str, c_clients: int) -> dict:
    # Returns {wall_s, p50_ms, p95_ms, total_ops, rows_verified, checksum_str, retries}
    SQL_M2 = "SELECT COUNT(*), SUM(s_amt) FROM (SELECT m.region_code, m.risk_tier, SUM(f.amount) AS s_amt FROM fact_tx f JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=0.9000 GROUP BY m.region_code, m.risk_tier) t"
    SQL_M5 = "SELECT COUNT(*), SUM(total_exp) FROM (SELECT acct_id, SUM(amount) AS total_exp FROM fact_tx GROUP BY acct_id) t"

    if eng == "PG17":
        import psycopg
        if mode == "CONC_MIXED_RW":
            dexec("finops_pg17", ["env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atqc",
                  "DROP TABLE IF EXISTS conc_sink; CREATE TABLE conc_sink (worker_id INT, tx_id BIGINT, acct_id BIGINT, net_amt NUMERIC(18,2), PRIMARY KEY (worker_id, tx_id));"])
        conns = [psycopg.connect(f"host=127.0.0.1 port=15432 user=postgres password={PASS} dbname=finops_bench", autocommit=True) for _ in range(c_clients)]
        flush_os_page_cache()
        barrier = threading.Barrier(c_clients)
        lats_ms = [0.0] * c_clients

        def pg_worker(k: int):
            cn = conns[k]
            barrier.wait()
            tw0 = time.perf_counter()
            if mode == "CONC_ANALYTIC":
                r2 = cn.execute(SQL_M2).fetchone()
                r5 = cn.execute(SQL_M5).fetchone()
                assert int(r2[0]) == EXP_M2_ROWS and dec2(r2[1]) == EXP_M2_SUM
                assert int(r5[0]) == EXP_M5_ROWS and dec2(r5[1]) == EXP_M5_SUM
            else:
                lo, hi = k * 5000 + 1, (k + 1) * 5000
                cn.execute(f"INSERT INTO conc_sink SELECT {k}, tx_id, acct_id, ROUND(amount::numeric(18,4)*(1.0000+fee_rate), 2) FROM fact_tx WHERE tx_id BETWEEN {lo} AND {hi}")
                r2 = cn.execute(SQL_M2).fetchone()
                assert int(r2[0]) == EXP_M2_ROWS and dec2(r2[1]) == EXP_M2_SUM
            lats_ms[k] = (time.perf_counter() - tw0) * 1000.0

        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=c_clients) as ex:
            futs = [ex.submit(pg_worker, k) for k in range(c_clients)]
            for f in futs: f.result()
        wall_s = time.perf_counter() - t0

        if mode == "CONC_MIXED_RW":
            vc, vs = conns[0].execute("SELECT COUNT(*), SUM(net_amt) FROM conc_sink").fetchone()
            assert int(vc) == 5000 * c_clients and dec2(vs) == slice_sums[c_clients], f"PG17 conc_sink mismatch: {vc}, {vs}"
            for cn in conns: cn.close()
            dexec("finops_pg17", ["env", f"PGPASSWORD={PASS}", "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "finops_bench", "-Atqc", "DROP TABLE IF EXISTS conc_sink;"])
            v_rows, v_sum = int(vc), f"{dec2(vs):.2f}"
        else:
            for cn in conns: cn.close()
            v_rows, v_sum = EXP_M5_ROWS * c_clients, f"{EXP_M5_SUM:.2f}"

        return {"wall_s": wall_s, "p50_ms": statistics.median(lats_ms), "p95_ms": pct95(lats_ms), "total_ops": c_clients * 2, "rows_verified": v_rows, "checksum": v_sum, "retries": 0}

    if eng in ("MYSQL84", "MARIADB123"):
        is_m  = (eng == "MARIADB123")
        cname = "finops_mariadb_plsql" if is_m else "finops_mysql84"
        cli   = "mariadb" if is_m else "mysql"
        port  = 13308 if is_m else 13306
        if is_m:
            dexec(cname, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Ns"],
                  stdin_txt=f"GRANT ALL PRIVILEGES ON *.* TO 'root'@'%' IDENTIFIED BY '{PASS}' WITH GRANT OPTION; FLUSH PRIVILEGES;")
        if mode == "CONC_MIXED_RW":
            dexec(cname, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"],
                  stdin_txt="DROP TABLE IF EXISTS conc_sink; CREATE TABLE conc_sink (worker_id INT, tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(18,2), PRIMARY KEY (worker_id, tx_id)) ENGINE=InnoDB;")

        conns = [connect_pymysql_safe(port) for _ in range(c_clients)]
        flush_os_page_cache()
        barrier = threading.Barrier(c_clients)
        lats_ms = [0.0] * c_clients

        def my_worker(k: int):
            cn = conns[k]
            barrier.wait()
            tw0 = time.perf_counter()
            with cn.cursor() as cur:
                if mode == "CONC_ANALYTIC":
                    cur.execute(SQL_M2); r2 = cur.fetchone()
                    cur.execute(SQL_M5); r5 = cur.fetchone()
                    assert int(r2[0]) == EXP_M2_ROWS and dec2(r2[1]) == EXP_M2_SUM
                    assert int(r5[0]) == EXP_M5_ROWS and dec2(r5[1]) == EXP_M5_SUM
                else:
                    lo, hi = k * 5000 + 1, (k + 1) * 5000
                    cur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
                    cur.execute(f"INSERT INTO conc_sink SELECT {k}, tx_id, acct_id, ROUND(CAST(amount AS DECIMAL(18,4))*(1.0000+fee_rate), 2) FROM fact_tx WHERE tx_id BETWEEN {lo} AND {hi}")
                    cur.execute(SQL_M2); r2 = cur.fetchone()
                    assert int(r2[0]) == EXP_M2_ROWS and dec2(r2[1]) == EXP_M2_SUM
            lats_ms[k] = (time.perf_counter() - tw0) * 1000.0

        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=c_clients) as ex:
            futs = [ex.submit(my_worker, k) for k in range(c_clients)]
            for f in futs: f.result()
        wall_s = time.perf_counter() - t0

        if mode == "CONC_MIXED_RW":
            with conns[0].cursor() as cur:
                cur.execute("SELECT COUNT(*), SUM(net_amt) FROM conc_sink")
                vc, vs = cur.fetchone()
            assert int(vc) == 5000 * c_clients and dec2(vs) == slice_sums[c_clients], f"{eng} conc_sink mismatch: {vc}, {vs}"
            for cn in conns: cn.close()
            dexec(cname, [cli, "--protocol=TCP", "-h", "127.0.0.1", "-P", "3306", "-uroot", f"-p{PASS}", "-Ns", "finops_bench"], stdin_txt="DROP TABLE IF EXISTS conc_sink;")
            v_rows, v_sum = int(vc), f"{dec2(vs):.2f}"
        else:
            for cn in conns: cn.close()
            v_rows, v_sum = EXP_M5_ROWS * c_clients, f"{EXP_M5_SUM:.2f}"

        return {"wall_s": wall_s, "p50_ms": statistics.median(lats_ms), "p95_ms": pct95(lats_ms), "total_ops": c_clients * 2, "rows_verified": v_rows, "checksum": v_sum, "retries": 0}

    if eng == "CLICKHOUSE":
        if mode == "CONC_MIXED_RW":
            dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "--multiquery"],
                  stdin_txt="DROP TABLE IF EXISTS finops_bench.conc_sink; CREATE TABLE finops_bench.conc_sink (worker_id Int32, tx_id Int64, acct_id Int64, net_amt Decimal(18,2)) ENGINE=MergeTree ORDER BY (worker_id, tx_id);")

        base_url = f"http://127.0.0.1:18123/?user=default&password={urllib.parse.quote(PASS)}&database=finops_bench&async_insert=0"
        def ch_post(sql_q: str) -> str:
            req = urllib.request.Request(base_url, data=sql_q.encode("utf-8"), method="POST")
            with urllib.request.urlopen(req, timeout=120) as resp:
                return resp.read().decode("utf-8").strip()

        # Warm HTTP keep-alive check
        assert ch_post("SELECT 1") == "1"
        flush_os_page_cache()
        barrier = threading.Barrier(c_clients)
        lats_ms = [0.0] * c_clients

        CH_M2 = "SELECT toString(count()), toString(sum(s_amt)) FROM (SELECT m.region_code, m.risk_tier, sum(f.amount) AS s_amt FROM fact_tx f INNER JOIN master_accounts m ON f.acct_id=m.acct_id WHERE f.anomaly_score>=toDecimal64('0.9000',4) GROUP BY 1,2) FORMAT TabSeparated"
        CH_M5 = "SELECT toString(count()), toString(sum(total_exp)) FROM (SELECT acct_id, sum(amount) AS total_exp FROM fact_tx GROUP BY acct_id) FORMAT TabSeparated"

        def ch_worker(k: int):
            barrier.wait()
            tw0 = time.perf_counter()
            if mode == "CONC_ANALYTIC":
                c2, s2 = ch_post(CH_M2).split("\t")
                c5, s5 = ch_post(CH_M5).split("\t")
                assert int(c2) == EXP_M2_ROWS and dec2(s2) == EXP_M2_SUM
                assert int(c5) == EXP_M5_ROWS and dec2(s5) == EXP_M5_SUM
            else:
                lo, hi = k * 5000 + 1, (k + 1) * 5000
                ch_post(f"INSERT INTO conc_sink SELECT {k}, tx_id, acct_id, toDecimal64(round(toDecimal128(amount,4)*(toDecimal128('1.0000',4)+toDecimal128(fee_rate,4)),2),2) FROM fact_tx WHERE tx_id BETWEEN {lo} AND {hi}")
                c2, s2 = ch_post(CH_M2).split("\t")
                assert int(c2) == EXP_M2_ROWS and dec2(s2) == EXP_M2_SUM
            lats_ms[k] = (time.perf_counter() - tw0) * 1000.0

        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=c_clients) as ex:
            futs = [ex.submit(ch_worker, k) for k in range(c_clients)]
            for f in futs: f.result()
        wall_s = time.perf_counter() - t0

        if mode == "CONC_MIXED_RW":
            vc, vs = ch_post("SELECT toString(count()), toString(sum(net_amt)) FROM conc_sink FORMAT TabSeparated").split("\t")
            assert int(vc) == 5000 * c_clients and dec2(vs) == slice_sums[c_clients], f"ClickHouse conc_sink mismatch: {vc}, {vs}"
            dexec("finops_clickhouse", ["clickhouse-client", "--password", PASS, "-q", "DROP TABLE IF EXISTS finops_bench.conc_sink;"])
            v_rows, v_sum = int(vc), f"{dec2(vs):.2f}"
        else:
            v_rows, v_sum = EXP_M5_ROWS * c_clients, f"{EXP_M5_SUM:.2f}"

        return {"wall_s": wall_s, "p50_ms": statistics.median(lats_ms), "p95_ms": pct95(lats_ms), "total_ops": c_clients * 2, "rows_verified": v_rows, "checksum": v_sum, "retries": 0}

    if eng == "DUCKDB":
        flush_os_page_cache()
        py_duck = f"""
import concurrent.futures, duckdb, json, statistics, threading, time
from decimal import Decimal, ROUND_HALF_UP

def dec2(v):
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

mode = "{mode}"
C = {c_clients}
con = duckdb.connect('/var/lib/duckdb/finops_core500k.duckdb')
con.execute("SET memory_limit='16GiB'; SET threads=8;")
if mode == "CONC_MIXED_RW":
    con.execute("DROP TABLE IF EXISTS conc_sink; CREATE TABLE conc_sink (worker_id INT, tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(18,2));")

cursors = [con.cursor() for _ in range(C)]
barrier = threading.Barrier(C)
lats_ms = [0.0] * C
retries = [0] * C
SQL_M2 = {SQL_M2!r}
SQL_M5 = {SQL_M5!r}

def dk_worker(k: int):
    cur = cursors[k]
    barrier.wait()
    tw0 = time.perf_counter()
    if mode == "CONC_ANALYTIC":
        r2 = cur.execute(SQL_M2).fetchone()
        r5 = cur.execute(SQL_M5).fetchone()
        assert int(r2[0]) == {EXP_M2_ROWS} and str(dec2(r2[1])) == "{EXP_M2_SUM}"
        assert int(r5[0]) == {EXP_M5_ROWS} and str(dec2(r5[1])) == "{EXP_M5_SUM}"
    else:
        lo, hi = k * 5000 + 1, (k + 1) * 5000
        for att in range(20):
            try:
                cur.execute(f"INSERT INTO conc_sink SELECT {{k}}, tx_id, acct_id, ROUND(amount::DECIMAL(18,4)*(1.0000+fee_rate), 2) FROM fact_tx WHERE tx_id BETWEEN {{lo}} AND {{hi}}")
                break
            except Exception:
                retries[k] += 1
                time.sleep(0.005 * (att + 1))
        r2 = cur.execute(SQL_M2).fetchone()
        assert int(r2[0]) == {EXP_M2_ROWS} and str(dec2(r2[1])) == "{EXP_M2_SUM}"
    lats_ms[k] = (time.perf_counter() - tw0) * 1000.0

t0 = time.perf_counter()
with concurrent.futures.ThreadPoolExecutor(max_workers=C) as ex:
    futs = [ex.submit(dk_worker, k) for k in range(C)]
    for f in futs: f.result()
wall_s = time.perf_counter() - t0

for c_h in cursors:
    c_h.close()

if mode == "CONC_MIXED_RW":
    vc, vs = con.execute("SELECT COUNT(*), SUM(net_amt) FROM conc_sink").fetchone()
    con.execute("DROP TABLE IF EXISTS conc_sink;")
    con.execute("FORCE CHECKPOINT;")
    v_rows, v_sum = int(vc), str(dec2(vs))
else:
    v_rows, v_sum = {EXP_M5_ROWS} * C, "{EXP_M5_SUM}"

s_lat = sorted(lats_ms)
p95 = s_lat[0] if len(s_lat) == 1 else s_lat[min(len(s_lat)-1, int(round(0.95*(len(s_lat)-1))))]
con.close()
print(json.dumps({{"wall_s": wall_s, "p50_ms": statistics.median(lats_ms), "p95_ms": p95, "total_ops": C*2, "rows_verified": v_rows, "checksum": v_sum, "retries": sum(retries)}}))
"""
        obj = json.loads(dexec("finops_duckdb", ["python3", "-"], stdin_txt=py_duck).splitlines()[-1])
        if mode == "CONC_MIXED_RW":
            assert obj["rows_verified"] == 5000 * c_clients and dec2(obj["checksum"]) == slice_sums[c_clients], f"DuckDB conc_sink mismatch: {obj}"
        return obj

def main():
    ENGINES = [
        ("PG17",       "pg17",          "finops_pg17"),
        ("MYSQL84",    "mysql84",       "finops_mysql84"),
        ("MARIADB123", "mariadb_plsql", "finops_mariadb_plsql"),
        ("CLICKHOUSE", "clickhouse",    "finops_clickhouse"),
        ("DUCKDB",     "duckdb",        "finops_duckdb"),
    ]
    MODES   = ["CONC_ANALYTIC", "CONC_MIXED_RW"]
    C_LIST  = [1, 4, 8]
    N_REPS  = 5
    FIELDS  = [
        "run_id", "env", "tier_rows", "engine", "workload_mode", "concurrency_c", "rep_no",
        "total_ops", "wall_elapsed_s", "throughput_qps", "client_p50_ms", "client_p95_ms",
        "mvcc_retries", "cgroup_cpu_s", "cgroup_mem_mb", "rows_verified", "checksum", "captured_utc"
    ]

    done = set()
    next_id = 1
    if CSV_OUT.exists():
        with open(CSV_OUT, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done.add((r["engine"], r["workload_mode"], int(r["concurrency_c"]), int(r["rep_no"])))
                next_id = max(next_id, int(r["run_id"]) + 1)

    eng_order = list(ENGINES)
    random.Random(20265501).shuffle(eng_order)

    write_hdr = not CSV_OUT.exists()
    with open(CSV_OUT, "a", encoding="utf-8", newline="\n") as cf:
        wr = csv.DictWriter(cf, fieldnames=FIELDS)
        if write_hdr:
            wr.writeheader()

        for eng_name, prof, cname in eng_order:
            tasks = [(m, c, r) for r in range(1, N_REPS + 1) for m in MODES for c in C_LIST if (eng_name, m, c, r) not in done]
            if not tasks:
                print(f"  [SKIP] {eng_name} concurrency suite already completed (30/30).", flush=True)
                continue

            print(f"\n======================================================================", flush=True)
            print(f"=== [MULTI-CLIENT CONCURRENCY C={{1,4,8}} | {eng_name}] Starting 30 Bursts ===", flush=True)
            print(f"======================================================================", flush=True)
            stop_all()
            compose_cmd(["--profile", prof, "up", "-d"])
            wait_ready(prof, cname)

            for rep in range(1, N_REPS + 1):
                mc_pairs = [(m, c) for m in MODES for c in C_LIST]
                random.Random(20265500 + rep * 29 + len(eng_name)).shuffle(mc_pairs)
                for mode, c_val in mc_pairs:
                    if (eng_name, mode, c_val, rep) in done:
                        continue
                    s0 = read_cgroup_snapshot(cname)
                    res = run_concurrency_burst(eng_name, mode, c_val)
                    s1 = read_cgroup_snapshot(cname)

                    cpu_s = max(0.0, (s1["cpu_usec"] - s0["cpu_usec"]) / 1e6)
                    qps   = res["total_ops"] / max(1e-6, res["wall_s"])
                    row = {
                        "run_id": next_id, "env": os.environ.get("FINOPS_ENV_TAG", "GCE_CLOUD_PDSSD"), "tier_rows": 500000,
                        "engine": eng_name, "workload_mode": mode, "concurrency_c": c_val, "rep_no": rep,
                        "total_ops": res["total_ops"], "wall_elapsed_s": f"{res['wall_s']:.4f}",
                        "throughput_qps": f"{qps:.2f}", "client_p50_ms": f"{res['p50_ms']:.2f}",
                        "client_p95_ms": f"{res['p95_ms']:.2f}", "mvcc_retries": res["retries"],
                        "cgroup_cpu_s": f"{cpu_s:.4f}", "cgroup_mem_mb": f"{s1['mem_bytes']/1048576.0:.2f}",
                        "rows_verified": res["rows_verified"], "checksum": res["checksum"],
                        "captured_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }
                    wr.writerow(row); cf.flush()
                    done.add((eng_name, mode, c_val, rep))
                    print(f"  [Conc #{next_id:03d}/150 | Rep {rep}/5] {eng_name:<10} {mode:<13} C={c_val} -> wall={res['wall_s']:6.3f}s | qps={qps:6.2f} | p95={res['p95_ms']:7.1f}ms | cpu={cpu_s:5.2f}s", flush=True)
                    next_id += 1

            stop_all()

    sha = hashlib.sha256(CSV_OUT.read_bytes()).hexdigest()
    (RAW_OUT / "concurrency_sha256.txt").write_text(f"{sha}  {CSV_OUT.name}\n", encoding="utf-8", newline="\n")
    print(f"\n=== [STEP C1.4 COMPLETE: 150/150 MULTI-CLIENT CONCURRENCY RUNS VERIFIED!] SHA-256 = {sha[:24]}... ===", flush=True)

if __name__ == "__main__":
    main()
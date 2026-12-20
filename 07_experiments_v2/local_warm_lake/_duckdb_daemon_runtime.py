
import concurrent.futures, duckdb, json, os, socketserver, threading, time
from decimal import Decimal

DB_PATH = os.environ.get("DUCK_DB_PATH", "/var/lib/duckdb/bench.duckdb")
MEM_LIM = os.environ.get("DUCK_MEM_LIMIT", "10649MB")
THREADS = int(os.environ.get("DUCK_THREADS", "8"))

STATE = {"con": None, "lock": threading.Lock()}

def open_main(read_only=False):
    if STATE["con"] is not None:
        try:
            STATE["con"].close()
        except Exception:
            pass
    c = duckdb.connect(DB_PATH, read_only=read_only)
    c.execute(f"SET memory_limit='{MEM_LIM}'; SET threads={THREADS};")
    STATE["con"] = c
    return c

open_main(read_only=False)

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        raw = self.rfile.readline().decode("utf-8").strip()
        if not raw:
            return
        req = json.loads(raw)
        op = req.get("op")
        try:
            if op == "ping":
                resp = {"ok": True, "ver": duckdb.__version__}
            elif op == "sql_exec":
                c = STATE["con"]
                t0 = time.perf_counter()
                for stmt in req["stmts"]:
                    c.execute(stmt)
                el = time.perf_counter() - t0
                row = c.execute(req["fetch_sql"]).fetchone() if req.get("fetch_sql") else (0, "0.00")
                resp = {"ok": True, "elapsed_s": el, "c": int(row[0]), "s": str(row[1])}
            elif op == "m1_base":
                c = STATE["con"]
                n_m1 = int(req["n_m1"])
                t0 = time.perf_counter()
                c.execute("CREATE OR REPLACE TABLE m1_out(tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(18,2));")
                rows = c.execute(f"SELECT tx_id, acct_id, amount, fee_rate FROM fact_tx WHERE tx_id<={n_m1} ORDER BY tx_id").fetchall()
                c.execute("BEGIN TRANSACTION;")
                for r in rows:
                    c.execute("INSERT INTO m1_out VALUES (?,?,ROUND(?::DECIMAL(18,4)*(1.0000+?),2))", r)
                c.execute("COMMIT;")
                el = time.perf_counter() - t0
                rc, rs = c.execute("SELECT COUNT(*), SUM(net_amt) FROM m1_out").fetchone()
                resp = {"ok": True, "elapsed_s": el, "c": int(rc), "s": str(rs)}
            elif op == "m2_base":
                c = STATE["con"]
                t0 = time.perf_counter()
                mm = {r[0]: (r[1], r[2]) for r in c.execute("SELECT acct_id,region_code,risk_tier FROM master_accounts").fetchall()}
                wb, grp = 0, {}
                for _, aid, tt, ch, amt, anom in c.execute("SELECT tx_id,acct_id,tx_type,channel,amount,anomaly_score FROM fact_tx").fetchall():
                    wb += 56 + len(tt) + len(ch)
                    if anom >= Decimal("0.9000"):
                        k = mm[aid]
                        grp[k] = grp.get(k, Decimal("0.00")) + amt
                el = time.perf_counter() - t0
                resp = {"ok": True, "elapsed_s": el, "c": len(grp), "s": str(sum(grp.values())), "egr": wb / 1048576.0}
            elif op == "m7_test":
                spec = req["spec"]
                STATE["con"].close()
                STATE["con"] = None
                dbf = f"/var/lib/duckdb/{spec.lower()}_tmp.duckdb"
                for ext in ("", ".wal"):
                    if os.path.exists(dbf + ext):
                        os.remove(dbf + ext)
                t0 = time.perf_counter()
                cm = duckdb.connect(dbf)
                cm.execute(f"SET memory_limit='{MEM_LIM}'; SET threads={THREADS};")
                comp = "uncompressed" if spec == "M7_BASE" else "zstd"
                cm.execute(f"PRAGMA force_compression='{comp}';")
                cm.execute(f"ATTACH '{DB_PATH}' AS src (READ_ONLY); CREATE TABLE m7_tbl AS SELECT * FROM src.fact_tx; CHECKPOINT;")
                rc, rs = cm.execute("SELECT COUNT(*), SUM(amount) FROM m7_tbl").fetchone()
                cm.close()
                el = time.perf_counter() - t0
                dsk = os.path.getsize(dbf) / 1048576.0
                for ext in ("", ".wal"):
                    if os.path.exists(dbf + ext):
                        os.remove(dbf + ext)
                open_main(read_only=False)
                resp = {"ok": True, "elapsed_s": el, "c": int(rc), "s": str(rs), "dsk": dsk}
            elif op == "conc_burst":
                c = STATE["con"]
                c_lvl = int(req["c_clients"])
                mode = req["mode"]
                sql_m2 = req["sql_m2"]
                sql_m5 = req["sql_m5"]
                c.execute(f"SET threads={max(1, THREADS // c_lvl)};")
                if mode == "CONC_MIXED_RW":
                    c.execute("DROP TABLE IF EXISTS conc_sink; CREATE TABLE conc_sink (worker_id INT, tx_id BIGINT, acct_id BIGINT, net_amt DECIMAL(18,2));")
                barrier = threading.Barrier(c_lvl)
                lats = [0.0] * c_lvl
                def w_fn(k):
                    cur = c.cursor()
                    barrier.wait()
                    ts = time.perf_counter()
                    if mode == "CONC_ANALYTIC":
                        r2 = cur.execute(sql_m2).fetchone()
                        r5 = cur.execute(sql_m5).fetchone()
                    else:
                        lo, hi = k * 5000 + 1, (k + 1) * 5000
                        with STATE["lock"]:
                            cur.execute(f"INSERT INTO conc_sink SELECT {k}, tx_id, acct_id, ROUND(amount::DECIMAL(18,4)*(1.0000+fee_rate), 2) FROM fact_tx WHERE tx_id BETWEEN {lo} AND {hi}")
                        r2 = cur.execute(sql_m2).fetchone()
                    lats[k] = (time.perf_counter() - ts) * 1000.0
                t0 = time.perf_counter()
                with concurrent.futures.ThreadPoolExecutor(max_workers=c_lvl) as ex:
                    futs = [ex.submit(w_fn, k) for k in range(c_lvl)]
                    for f in futs:
                        f.result()
                wall = time.perf_counter() - t0
                if mode == "CONC_MIXED_RW":
                    vc, vs = c.execute("SELECT COUNT(*), SUM(net_amt) FROM conc_sink").fetchone()
                    c.execute("DROP TABLE IF EXISTS conc_sink;")
                else:
                    vc, vs = c.execute(sql_m5).fetchone()
                    vc = int(vc) * c_lvl
                c.execute(f"SET threads={THREADS};")
                resp = {"ok": True, "wall_s": wall, "lats_ms": lats, "c": int(vc), "s": str(vs)}
            else:
                resp = {"ok": False, "err": f"Unknown op {op}"}
        except Exception as ex:
            resp = {"ok": False, "err": str(ex)}
        self.wfile.write((json.dumps(resp) + "\n").encode("utf-8"))

class ThreadedServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True

with ThreadedServer(("0.0.0.0", 18889), Handler) as srv:
    srv.serve_forever()

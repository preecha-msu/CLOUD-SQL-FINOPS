import ast
from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")

# 1. Patch Local `rev2_step03_local_telemetry_and_duckdb_harness.py`
p_loc = v2 / "07_experiments_v2/scripts/rev2_step03_local_telemetry_and_duckdb_harness.py"
t_loc = p_loc.read_text("utf-8")

old_queries = '''    queries = [
        ("M2_OPT_AGG", "SELECT acct_id % 1000 AS b, COUNT(*), ROUND(SUM(amount), 2) FROM fact_tx WHERE amount > 100.0 GROUP BY 1"),
        ("M5_OPT_ROLLUP", "SELECT region_id, status_code, COUNT(*), ROUND(SUM(amount), 2) FROM fact_tx GROUP BY 1, 2"),
        ("M6_OPT_JOIN", "SELECT d.tier_name, COUNT(*), ROUND(SUM(f.amount), 2) FROM fact_tx f JOIN dim_acct d ON f.acct_id = d.acct_id GROUP BY 1"),
    ]'''

new_queries = '''    queries = [
        ("M2_OPT_PUSHDOWN", "SELECT m.region_code, COUNT(*), ROUND(SUM(f.amount), 2) FROM fact_tx f JOIN master_accounts m ON f.acct_id = m.acct_id WHERE f.anomaly_score >= 0.9000 GROUP BY 1"),
        ("M5_OPT_ROLLUP", "SELECT tx_type, channel, COUNT(*), ROUND(SUM(amount), 2) FROM fact_tx GROUP BY 1, 2"),
        ("M6_OPT_JOIN", "SELECT m.risk_tier, COUNT(*), ROUND(SUM(f.amount), 2) FROM fact_tx f JOIN master_accounts m ON f.acct_id = m.acct_id GROUP BY 1"),
    ]'''

assert old_queries in t_loc, "Could not match old_queries in rev2_step03"
t_loc = t_loc.replace(old_queries, new_queries)

# Fix RPC response keys (`c`, `s`) and measure inner query timing via temp-table/fetch cleanly
old_rpc_block = '''                    t0 = time.perf_counter()
                    resp = W.duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": f"SELECT COUNT(*), COALESCE(ROUND(SUM(s),2),0) FROM ({sql}) t(k1, c, s)" if "ROLLUP" not in qname else f"SELECT COUNT(*), COALESCE(ROUND(SUM(s),2),0) FROM ({sql}) t(k1, k2, c, s)"})
                    wall_s = time.perf_counter() - t0
                    rc, rs = int(resp["row"][0]), Decimal(str(resp["row"][1]))
                    W.append_csv(DUCK_AB_CSV, {
                        "env": env_tag, "cpu_model": cpu_model, "tier_rows": tr, "harness_mode": "PERSISTENT_DAEMON_RPC",
                        "query_spec": qname, "rep": rep, "wall_elapsed_s": round(wall_s, 6),
                        "daemon_inner_s": round(float(resp.get("el", wall_s)), 6),
                        "rpc_overhead_ms": round(max(0.0, (wall_s - float(resp.get("el", wall_s))) * 1000.0), 4),
                        "rows_out": rc, "checksum": f"{rs:.2f}", "utc": W.utc_now()
                    })'''

new_rpc_block = '''                    agg_q = f"SELECT COUNT(*), COALESCE(ROUND(SUM(s),2),0) FROM ({sql}) t(k1, c, s)" if "ROLLUP" not in qname else f"SELECT COUNT(*), COALESCE(ROUND(SUM(s),2),0) FROM ({sql}) t(k1, k2, c, s)"
                    if rep == 1:
                        W.duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": agg_q})  # warm once before rep 1
                    t0 = time.perf_counter()
                    resp = W.duck_rpc({"op": "sql_exec", "stmts": [f"CREATE OR REPLACE TEMP TABLE _ab_res AS {agg_q};"], "fetch_sql": "SELECT * FROM _ab_res"})
                    wall_s = time.perf_counter() - t0
                    inner_s = float(resp.get("elapsed_s", wall_s))
                    rc, rs = int(resp["c"]), Decimal(str(resp["s"]))
                    W.append_csv(DUCK_AB_CSV, {
                        "env": env_tag, "cpu_model": cpu_model, "tier_rows": tr, "harness_mode": "PERSISTENT_DAEMON_RPC",
                        "query_spec": qname, "rep": rep, "wall_elapsed_s": round(wall_s, 6),
                        "daemon_inner_s": round(inner_s, 6),
                        "rpc_overhead_ms": round(max(0.0, (wall_s - inner_s) * 1000.0), 4),
                        "rows_out": rc, "checksum": f"{rs:.2f}", "utc": W.utc_now()
                    })'''

assert old_rpc_block in t_loc, "Could not match old_rpc_block in rev2_step03"
t_loc = t_loc.replace(old_rpc_block, new_rpc_block)

# Fix DuckDB file path `/data/finops.duckdb` -> `/var/lib/duckdb/bench.duckdb` and volume mount `/var/lib/duckdb`
t_loc = t_loc.replace("/data/finops.duckdb", "/var/lib/duckdb/bench.duckdb")
t_loc = t_loc.replace("/data/ro_native.duckdb", "/var/lib/duckdb/ro_native.duckdb")
t_loc = t_loc.replace('f"{W.VOL_NAME}:/data"', 'f"{W.VOL_NAME}:/var/lib/duckdb"')

# Ensure clean checkpoint flush before copying bench.duckdb -> ro_native.duckdb
t_loc = t_loc.replace(
    'subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", "cp -f /var/lib/duckdb/bench.duckdb /var/lib/duckdb/ro_native.duckdb"], check=True)',
    'W.duck_rpc({"op": "sql_exec", "stmts": ["CHECKPOINT;"], "fetch_sql": ""})\n                subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", "cp -f /var/lib/duckdb/bench.duckdb /var/lib/duckdb/ro_native.duckdb"], check=True)'
)

ast.parse(t_loc, filename=str(p_loc))
p_loc.write_text(t_loc, encoding="utf-8", newline="\n")
print("[PATCHED & AST OK] rev2_step03_local_telemetry_and_duckdb_harness.py")

# 2. Patch Cloud `rev2_cloud_controlled_worker.py` (DuckDB path & `resp['c']`, `resp['s']`)
p_cld = v2 / "07_experiments_v2/gcp_cloud_payload/rev2_cloud_controlled_worker.py"
if p_cld.exists():
    t_cld = p_cld.read_text("utf-8")
    t_cld = t_cld.replace(
        'subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", "cp -f /mnt/lake/tpch_sf10/sf10.duckdb /data/finops.duckdb"], check=True)\n                # Restart DuckDB daemon against copied sf10 DB\n                ',
        ''
    )
    t_cld = t_cld.replace(
        'rc, ck = int(resp["row"][0]), float(resp["row"][1])',
        'rc, ck = int(resp["c"]), float(resp["s"])'
    )
    ast.parse(t_cld, filename=str(p_cld))
    p_cld.write_text(t_cld, encoding="utf-8", newline="\n")
    print("[PATCHED & AST OK] rev2_cloud_controlled_worker.py")
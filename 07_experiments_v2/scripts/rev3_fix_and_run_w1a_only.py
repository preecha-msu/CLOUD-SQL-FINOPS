import ast, subprocess, sys
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
SCRIPTS = EXP / "scripts"

# 1. Patch rev3_cloud_worker.py so DuckDB writes Parquet to writable /var/lib/duckdb (NOT read-only /mnt/lake!)
w_path = PAYLOAD / "rev3_cloud_worker.py"
wt = w_path.read_text("utf-8")

old_b12_block = '''    # 1) Measure DuckDB SF=10 CSV -> ZSTD(3) Parquet & Native .duckdb ingestion time (N=3 reps)
    print("=== [B1.2] Measuring DuckDB SF=10 Raw CSV -> ZSTD(3) Parquet & Native Table Materialization ===", flush=True)
    W.start_engine("DUCKDB", lake_root, profile="UNIFORM_65PCT")
    try:
        for rep in range(1, 4):
            pq_dir = sf10_dir / f"pq_build_r{rep}"
            shutil.rmtree(pq_dir, ignore_errors=True)
            pq_dir.mkdir(parents=True, exist_ok=True)
            W.flush_os_page_cache()
            t0 = time.perf_counter()
            stmts = [
                f"COPY (SELECT * FROM read_csv('/mnt/lake/tpch_sf10/orders.csv', delim='|', header=False, columns={{'o_orderkey':'BIGINT','o_custkey':'INT','o_orderstatus':'VARCHAR','o_totalprice':'DECIMAL(15,2)','o_orderdate':'DATE','o_orderpriority':'VARCHAR','o_clerk':'VARCHAR','o_shippriority':'INT','o_comment':'VARCHAR'}})) TO '/mnt/lake/tpch_sf10/pq_build_r{rep}/orders.parquet' (FORMAT PARQUET, CODEC 'ZSTD', COMPRESSION_LEVEL 3);",
                f"COPY (SELECT * FROM read_csv('/mnt/lake/tpch_sf10/lineitem.csv', delim='|', header=False, columns={{'l_orderkey':'BIGINT','l_partkey':'INT','l_suppkey':'INT','l_linenumber':'INT','l_quantity':'DECIMAL(15,2)','l_extendedprice':'DECIMAL(15,2)','l_discount':'DECIMAL(15,2)','l_tax':'DECIMAL(15,2)','l_returnflag':'VARCHAR','l_linestatus':'VARCHAR','l_shipdate':'DATE','l_commitdate':'DATE','l_receiptdate':'DATE','l_shipinstruct':'VARCHAR','l_shipmode':'VARCHAR','l_comment':'VARCHAR'}})) TO '/mnt/lake/tpch_sf10/pq_build_r{rep}/lineitem.parquet' (FORMAT PARQUET, CODEC 'ZSTD', COMPRESSION_LEVEL 3);",
            ]
            W.duck_rpc({"op": "sql_exec", "stmts": stmts, "fetch_sql": f"SELECT COUNT(*), ROUND(SUM(l_extendedprice * l_discount), 2) FROM read_parquet('/mnt/lake/tpch_sf10/pq_build_r{rep}/lineitem.parquet') WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24"})
            build_and_q6_s = time.perf_counter() - t0
            pq_mib = sum(p.stat().st_size for p in pq_dir.glob("*.parquet")) / 1048576.0
            t1 = time.perf_counter()
            resp = W.duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": f"SELECT COUNT(*), ROUND(SUM(l_extendedprice * l_discount), 2) FROM read_parquet('/mnt/lake/tpch_sf10/pq_build_r{rep}/lineitem.parquet') WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24"})
            warm_q6_pq_s = time.perf_counter() - t1
            W.append_csv(out_pq, {
                "env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "rep": rep,
                "csv_to_zstd3_parquet_s": round(build_and_q6_s - warm_q6_pq_s, 3),
                "warm_parquet_q6_s": round(warm_q6_pq_s, 4),
                "parquet_total_mib": round(pq_mib, 2),
                "q6_checksum": f"{float(resp['s']):.2f}", "utc": utc_now(),
            })
            print(f"  [DUCKDB SF10 CSV->PARQUET r={rep}] build={build_and_q6_s - warm_q6_pq_s:.2f}s | warm_q6={warm_q6_pq_s:.4f}s | size={pq_mib:.1f} MiB", flush=True)
            shutil.rmtree(pq_dir, ignore_errors=True)
    finally:
        W.teardown_active_engine()'''

new_b12_block = '''    # 1) Measure DuckDB SF=10 CSV -> ZSTD(3) Parquet materialization time (N=3 reps) inside writable /var/lib/duckdb!
    print("=== [B1.2] Measuring DuckDB SF=10 Raw CSV -> ZSTD(3) Parquet Materialization (Writable /var/lib/duckdb) ===", flush=True)
    W.start_engine("DUCKDB", lake_root, profile="UNIFORM_65PCT")
    try:
        for rep in range(1, 4):
            W.sh(["docker", "exec", W.CN_NAME, "rm", "-rf", f"/var/lib/duckdb/pq_r{rep}"])
            W.sh(["docker", "exec", W.CN_NAME, "mkdir", "-p", f"/var/lib/duckdb/pq_r{rep}"])
            W.flush_os_page_cache()
            t0 = time.perf_counter()
            stmts = [
                f"COPY (SELECT * FROM read_csv('/mnt/lake/tpch_sf10/orders.csv', delim='|', header=False, columns={{'o_orderkey':'BIGINT','o_custkey':'INT','o_orderstatus':'VARCHAR','o_totalprice':'DECIMAL(15,2)','o_orderdate':'DATE','o_orderpriority':'VARCHAR','o_clerk':'VARCHAR','o_shippriority':'INT','o_comment':'VARCHAR'}})) TO '/var/lib/duckdb/pq_r{rep}/orders.parquet' (FORMAT PARQUET, CODEC 'ZSTD', COMPRESSION_LEVEL 3)",
                f"COPY (SELECT * FROM read_csv('/mnt/lake/tpch_sf10/lineitem.csv', delim='|', header=False, columns={{'l_orderkey':'BIGINT','l_partkey':'INT','l_suppkey':'INT','l_linenumber':'INT','l_quantity':'DECIMAL(15,2)','l_extendedprice':'DECIMAL(15,2)','l_discount':'DECIMAL(15,2)','l_tax':'DECIMAL(15,2)','l_returnflag':'VARCHAR','l_linestatus':'VARCHAR','l_shipdate':'DATE','l_commitdate':'DATE','l_receiptdate':'DATE','l_shipinstruct':'VARCHAR','l_shipmode':'VARCHAR','l_comment':'VARCHAR'}})) TO '/var/lib/duckdb/pq_r{rep}/lineitem.parquet' (FORMAT PARQUET, CODEC 'ZSTD', COMPRESSION_LEVEL 3)",
            ]
            W.duck_rpc({"op": "sql_exec", "stmts": stmts, "fetch_sql": "SELECT 1, 1.0"})
            build_only_s = time.perf_counter() - t0
            sz_out = W.sh(["docker", "exec", W.CN_NAME, "du", "-sb", f"/var/lib/duckdb/pq_r{rep}"]).stdout.strip().split()[0]
            pq_mib = float(sz_out) / 1048576.0
            t1 = time.perf_counter()
            resp = W.duck_rpc({"op": "sql_exec", "stmts": [], "fetch_sql": f"SELECT COUNT(*), ROUND(SUM(l_extendedprice * l_discount), 2) FROM read_parquet('/var/lib/duckdb/pq_r{rep}/lineitem.parquet') WHERE l_shipdate >= DATE '1994-01-01' AND l_shipdate < DATE '1995-01-01' AND l_discount BETWEEN 0.05 AND 0.07 AND l_quantity < 24"})
            warm_q6_pq_s = time.perf_counter() - t1
            W.append_csv(out_pq, {
                "env": env_tag, "ssd_gib": ssd_gib, "cpu_model": cpu_model, "rep": rep,
                "csv_to_zstd3_parquet_s": round(build_only_s, 3),
                "warm_parquet_q6_s": round(warm_q6_pq_s, 4),
                "parquet_total_mib": round(pq_mib, 2),
                "q6_checksum": f"{float(resp['s']):.2f}", "utc": utc_now(),
            })
            print(f"  [DUCKDB SF10 CSV->PARQUET r={rep}] build={build_only_s:.2f}s | warm_q6={warm_q6_pq_s:.4f}s | size={pq_mib:.1f} MiB", flush=True)
            W.sh(["docker", "exec", W.CN_NAME, "rm", "-rf", f"/var/lib/duckdb/pq_r{rep}"])
    finally:
        W.teardown_active_engine()'''

assert old_b12_block in wt or "/var/lib/duckdb/pq_r" in wt, "Could not locate old_b12_block in rev3_cloud_worker.py"
if old_b12_block in wt:
    wt = wt.replace(old_b12_block, new_b12_block, 1)

ast.parse(wt, filename=str(w_path))
w_path.write_text(wt, encoding="utf-8", newline="\n")
print(f"[AST OK] Patched DuckDB writable /var/lib/duckdb Parquet output in {w_path.name}")

# 2. Import rev3_step05_gce_orchestrator and run ONLY the W1A slot (120 GiB pd-ssd in asia-southeast1-c; leaves W2_360E2E untouched!)
sys.path.insert(0, str(SCRIPTS))
import rev3_step05_gce_orchestrator as O

w1a_spec = {
    "tag": "N2D_W1A_CTL", "vm": "finops-r3-w1a-ctl", "disk": "finops-r3-ssd-w1a",
    "zone": "asia-southeast1-c", "mtype": "n2d-standard-8", "ssd_gb": 120,
    "local_nvme": False, "role": "w1a_ctl_tpch"
}
print("=== [LAUNCHING ISOLATED W1A SLOT (120 GiB pd-ssd, 8 free vCPUs — DOES NOT TOUCH W2_360E2E)] ===", flush=True)
res = O.run_vm_slot(w1a_spec)
print("[W1A ISOLATED RUN COMPLETE]:", res, flush=True)
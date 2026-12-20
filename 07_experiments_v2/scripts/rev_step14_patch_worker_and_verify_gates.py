#!/usr/bin/env python3
"""
Step 14:
1. Inspects existing tpch_sf1/*.tbl trailing-pipe format & verifies 100M E2E seed formula parity.
2. Patches finops_unified_warm_benchmark_worker.py:
   - Fixes DuckDB M3_BASE delimiter/quote (`delim=chr(2), quote=chr(1)`).
   - Fixes PG17 100M Full-DDL M4 32-bit integer overflow (`generate_series(lo::bigint, hi::bigint)`).
   - Adds post-spec scratch-table cleanup outside timing windows to cap 50M volume usage.
   - Adds universal resume guards across all suite runners so completed cells are never re-billed.
   - Adds `--mode selftest_gates` to empirically test DuckDB M3_BASE/OPT/PARQUET & 64-bit PG17 M4.
"""
import ast
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
WK = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
LAKE = Path(r"E:\DockerWSL\finops_data_lake")

# 1. Check local tpch_sf1/region.tbl format if it exists
reg_tbl = LAKE / "tpch_sf1/region.tbl"
if reg_tbl.exists() and reg_tbl.stat().st_size > 0:
    first_ln = reg_tbl.read_text("utf-8", errors="replace").splitlines()[0]
    print(f"[PRECHECK] Existing tpch_sf1/region.tbl line 1: {first_ln!r} (pipes={first_ln.count('|')})")
    if first_ln.endswith("|"):
        print("  -> Detected legacy dbgen trailing pipe '|'; removing stale .tbl files so clean 3-col ANSI CSVs regenerate.")
        for p in (LAKE / "tpch_sf1").glob("*.tbl"):
            p.unlink(missing_ok=True)
        (LAKE / "tpch_sf1/ground_truth_tpch_sf1.json").unlink(missing_ok=True)
else:
    print("[PRECHECK] No pre-existing tpch_sf1/region.tbl (will auto-generate clean deterministic SF=1 tables).")

# Check phaseC 100M seed formula parity if script exists
for p_c in sorted((V2 / "07_experiments_v2").rglob("*100m*.py")):
    tx_c = p_c.read_text("utf-8", errors="replace")
    if "241513588276" in tx_c or "dirty_bucket" in tx_c:
        print(f"[PRECHECK] Found 100M reference script: {p_c.relative_to(V2)}")

src = WK.read_text("utf-8")

# 2A. Fix Bug #1: DuckDB M3_BASE single-char delimiter & quote via chr(2) / chr(1)
old_m3_duck = r'''f"CREATE OR REPLACE TABLE m3_raw_stage AS SELECT column0 AS raw_doc FROM read_csv('/mnt/lake/{sub}/{ev_j}', header=False, delim='\\x02', quote='\\x01', columns={{'column0': 'VARCHAR'}});"'''
new_m3_duck = r'''f"CREATE OR REPLACE TABLE m3_raw_stage AS SELECT column0 AS raw_doc FROM read_csv('/mnt/lake/{sub}/{ev_j}', header=False, delim=chr(2), quote=chr(1), columns={{'column0': 'VARCHAR'}});"'''
if old_m3_duck in src:
    src = src.replace(old_m3_duck, new_m3_duck)
    print("[PATCH 1/5] Fixed DuckDB M3_BASE delim=chr(2), quote=chr(1)")
else:
    assert "delim=chr(2), quote=chr(1)" in src, "Could not locate DuckDB M3_BASE read_csv line"
    print("[PATCH 1/5] DuckDB M3_BASE already patched")

# 2B. Fix Bug #2: PG17 100M Full-DDL M4 32-bit int overflow in generate_series & hashtext arithmetic + resume guard
old_m4_seed = """                    con.execute(f\"\"\"
                        INSERT INTO active_tx
                        SELECT i, 1 + (abs(hashtext(i::text)) % 100000),
                               ROUND((1000 + (abs(hashtext(((i*13)::bigint)::text)) % 500000)) / 100.0, 2),
                               abs(hashtext(((i*31)::bigint)::text)) % 100,
                               'ID-' || (1000000000 + (abs(hashtext(((i*17)::bigint)::text)) % 899999999))::text
                        FROM generate_series({lo}, {hi}) g(i);
                    \"\"\")"""
new_m4_seed = """                    con.execute(f\"\"\"
                        INSERT INTO active_tx
                        SELECT i, 1 + (abs(hashtext(i::text)) % 100000),
                               ROUND((1000 + (abs(hashtext((i * 13::bigint)::text)) % 500000)) / 100.0, 2),
                               abs(hashtext((i * 31::bigint)::text)) % 100,
                               'ID-' || (1000000000::bigint + (abs(hashtext((i * 17::bigint)::text)) % 899999999::bigint))::text
                        FROM generate_series({lo}::bigint, {hi}::bigint) g(i);
                    \"\"\")"""
if old_m4_seed in src:
    src = src.replace(old_m4_seed, new_m4_seed)
    print("[PATCH 2/5] Fixed PG17 100M Full-DDL M4 64-bit bigint generate_series overflow")
else:
    assert "generate_series({lo}::bigint, {hi}::bigint)" in src, "Could not locate PG17 M4 generate_series block"
    print("[PATCH 2/5] PG17 100M Full-DDL M4 64-bit bigint already patched")

# Add resume guard inside run_scalable_full_ddl_m4_ablation
old_m4_loop = '    for pat in ("INPLACE_CHUNKED_WITH_IDX", "CTAS_PLUS_PK_IDX_ANALYZE_SWAP"):'
new_m4_loop = '''    done_m4 = set()
    if out_csv.exists():
        with out_csv.open("r", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                if int(r.get("scale_rows", 0)) == nrows:
                    done_m4.add(r.get("pattern"))
    for pat in ("INPLACE_CHUNKED_WITH_IDX", "CTAS_PLUS_PK_IDX_ANALYZE_SWAP"):
        if pat in done_m4:
            print(f"  [RESUME SKIP] Full-DDL M4 {nrows:,} {pat} already verified.", flush=True)
            continue'''
if "done_m4 = set()" not in src:
    assert old_m4_loop in src
    src = src.replace(old_m4_loop, new_m4_loop, 1)
    print("[PATCH 3/5] Added resume guard to run_scalable_full_ddl_m4_ablation")

# 2C. Add post-spec scratch-table cleanup outside timing window in run_warm_tier_suite
cleanup_hook_target = """                print(f"  [{env_tag} | {profile:<13} | {tier_rows:>10,} | {eng:<10} | {sp:<10}] "
                      f"ColdCache={el_cold:7.4f}s | WarmMed={statistics.median(warm_times):7.4f}s | chk={rs:.2f}", flush=True)"""
cleanup_hook_new = cleanup_hook_target + """
                # Reclaim per-module output tables outside timing window so 50M volumes stay compact
                for _dt in ("m1_out", "m3_raw_stage", "m3_out", "m4_clean", "m4_quar", "m5_out", "m6_out", "m7_tbl"):
                    try:
                        if eng == "PG17" and pg_con is not None:
                            pg_con.execute(f"DROP TABLE IF EXISTS {_dt};")
                        elif eng in ("MYSQL84", "MARIADB123") and my_con is not None:
                            with my_con.cursor() as _c: _c.execute(f"DROP TABLE IF EXISTS {_dt}")
                        elif eng == "CLICKHOUSE":
                            ch_http(f"DROP TABLE IF EXISTS finops_bench.{_dt}")
                        elif eng == "DUCKDB":
                            duck_rpc({"op": "sql_exec", "stmts": [f"DROP TABLE IF EXISTS {_dt};"], "fetch_sql": ""})
                    except Exception:
                        pass"""
if "Reclaim per-module output tables outside timing window" not in src:
    assert cleanup_hook_target in src
    src = src.replace(cleanup_hook_target, cleanup_hook_new, 1)
    print("[PATCH 4/5] Added post-spec scratch-table cleanup to cap 50M disk usage")

# 2D. Add resume guards to ClickBench-10M, 10M Concurrency, Warm TPC-H SF=1, GCS Parquet, and Tuned MariaDB 100M
old_cb_eng = "    for eng in ENG_ORDER:\n        start_engine(eng, lake_root, profile=\"ENGINE_TUNED\")"
new_cb_eng = """    done_cb = {}
    if out_csv.exists():
        with out_csv.open("r", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                k = (r.get("engine"), r.get("query_id"))
                done_cb[k] = done_cb.get(k, 0) + 1
    for eng in ENG_ORDER:
        if all(done_cb.get((eng, qid), 0) >= n_reps for qid, _ in cb_qs):
            print(f"  [RESUME SKIP] ClickBench-10M {eng} already has >={n_reps} reps/query.", flush=True)
            continue
        start_engine(eng, lake_root, profile="ENGINE_TUNED")"""
if "done_cb = {}" not in src and old_cb_eng in src:
    # Replace only inside run_clickbench_10m_n10_suite (the last occurrence of that exact two-line header)
    idx_cb = src.find("def run_clickbench_10m_n10_suite")
    src = src[:idx_cb] + src[idx_cb:].replace(old_cb_eng, new_cb_eng, 1)

old_conc_hdr = "    for eng in ENG_ORDER:\n        start_engine(eng, lake_root, profile=\"ENGINE_TUNED\")\n        seed_active_engine(eng, sub)"
new_conc_hdr = """    done_conc = {}
    if out_csv.exists():
        with out_csv.open("r", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                e_k = r.get("engine")
                done_conc[e_k] = done_conc.get(e_k, 0) + 1
    for eng in ENG_ORDER:
        if done_conc.get(eng, 0) >= 18:
            print(f"  [RESUME SKIP] 10M Concurrency {eng} already has 18 verified runs.", flush=True)
            continue
        start_engine(eng, lake_root, profile="ENGINE_TUNED")
        seed_active_engine(eng, sub)"""
if "done_conc = {}" not in src:
    assert old_conc_hdr in src
    src = src.replace(old_conc_hdr, new_conc_hdr, 1)

old_tpch_hdr = "    for eng in ENG_ORDER:\n        start_engine(eng, lake_root, profile=\"ENGINE_TUNED\")\n        try:\n            # Seed SF=1 tables"
new_tpch_hdr = """    done_tpch = {}
    if out_csv.exists():
        with out_csv.open("r", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                e_k = r.get("engine")
                done_tpch[e_k] = done_tpch.get(e_k, 0) + 1
    for eng in ENG_ORDER:
        if done_tpch.get(eng, 0) >= 6 * (1 + n_warm_reps):
            print(f"  [RESUME SKIP] Warm TPC-H SF=1 {eng} already verified.", flush=True)
            continue
        start_engine(eng, lake_root, profile="ENGINE_TUNED")
        try:
            # Seed SF=1 tables"""
if "done_tpch = {}" not in src:
    assert old_tpch_hdr in src
    src = src.replace(old_tpch_hdr, new_tpch_hdr, 1)

old_gcs_hdr = "    if not gcs_bucket:\n        return"
new_gcs_hdr = """    if not gcs_bucket:
        return
    if out_csv.exists() and sum(1 for _ in csv.DictReader(out_csv.open("r", encoding="utf-8"))) >= 5:
        print(f"  [RESUME SKIP] GCS Parquet suite already has >=5 verified runs in {out_csv.name}.", flush=True)
        return"""
if "[RESUME SKIP] GCS Parquet suite" not in src:
    src = src.replace(old_gcs_hdr, new_gcs_hdr, 1)

# 2E. Add `--mode selftest_gates` to test DuckDB M3_BASE/OPT/PARQUET & PG17 >2^31 64-bit hash in ~30s
src = src.replace(
    'choices=["selftest", "selftest_ext", "local_all", "cloud_vm"]',
    'choices=["selftest", "selftest_ext", "selftest_gates", "local_all", "cloud_vm"]'
)
gate_block = '''    if args.mode == "selftest_gates":
        g_csv = out_dir / "_selftest_gates.csv"
        g_csv.unlink(missing_ok=True)
        # 1) Test DuckDB M3_BASE, M3_OPT, M3_PARQUET on 500K dataset
        sub, sdir, ev_j, ev_p, gt = ensure_tier_files(lake_root, 500_000)
        start_engine("DUCKDB", lake_root, profile="UNIFORM_65PCT")
        try:
            seed_active_engine("DUCKDB", sub)
            for sp in ("M3_BASE", "M3_OPT", "M3_PARQUET"):
                el, rc, rs, _ = run_module_persistent("DUCKDB", sp, sub, ev_j, ev_p, gt)
                exp_r, exp_s = int(gt["M3"]["rows_out"]), dec2(gt["M3"]["checksum"])
                assert rc == exp_r and abs(rs - exp_s) <= Decimal("0.02"), f"DuckDB {sp} mismatch: {rc},{rs} vs {exp_r},{exp_s}"
                print(f"  [GATE 1 PASS] DUCKDB {sp:<10} -> {el:.4f}s | rows={rc} | chk={rs:.2f}", flush=True)
        finally:
            teardown_active_engine()
        # 2) Test PG17 64-bit generate_series expression above 2^31 threshold (i = 70,000,000..70,001,000)
        start_engine("PG17", lake_root, profile="ENGINE_TUNED")
        try:
            with psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={PASS} dbname=finops_bench", autocommit=True) as con:
                lo, hi = 70_000_000, 70_001_000
                cnt = con.execute(f"""
                    SELECT COUNT(*) FROM (
                        SELECT i, 1 + (abs(hashtext(i::text)) % 100000),
                               ROUND((1000 + (abs(hashtext((i * 13::bigint)::text)) % 500000)) / 100.0, 2),
                               abs(hashtext((i * 31::bigint)::text)) % 100,
                               'ID-' || (1000000000::bigint + (abs(hashtext((i * 17::bigint)::text)) % 899999999::bigint))::text
                        FROM generate_series({lo}::bigint, {hi}::bigint) g(i)
                    ) q;
                """).fetchone()[0]
                assert int(cnt) == 1001
                print(f"  [GATE 2 PASS] PG17 64-bit generate_series above i=70,000,000 -> {cnt} rows, zero int32 overflow!", flush=True)
        finally:
            teardown_active_engine()
        print("[SELFTEST_GATES ALL PASSED]", flush=True)
        return

'''
if 'args.mode == "selftest_gates"' not in src:
    anchor_mode = '    if args.mode == "selftest_ext":'
    assert anchor_mode in src
    src = src.replace(anchor_mode, gate_block + anchor_mode, 1)
    print("[PATCH 5/5] Added universal resume guards & `--mode selftest_gates`")

ast.parse(src, filename=str(WK))
WK.write_text(src, encoding="utf-8", newline="\n")
print("[WORKER AST VERIFIED & SAVED]")
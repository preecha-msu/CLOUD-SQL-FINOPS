import subprocess, sys
from pathlib import Path

SCRIPT_C14 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\step_c1_4_concurrency_5engines.py")
txt = SCRIPT_C14.read_text(encoding="utf-8")

# 1. Close all worker cursors before querying/dropping conc_sink and use FORCE CHECKPOINT in DuckDB
old_dk_tail = """t0 = time.perf_counter()
with concurrent.futures.ThreadPoolExecutor(max_workers=C) as ex:
    futs = [ex.submit(dk_worker, k) for k in range(C)]
    for f in futs: f.result()
wall_s = time.perf_counter() - t0

if mode == "CONC_MIXED_RW":
    vc, vs = con.execute("SELECT COUNT(*), SUM(net_amt) FROM conc_sink").fetchone()
    con.execute("DROP TABLE IF EXISTS conc_sink; CHECKPOINT;")"""

new_dk_tail = """t0 = time.perf_counter()
with concurrent.futures.ThreadPoolExecutor(max_workers=C) as ex:
    futs = [ex.submit(dk_worker, k) for k in range(C)]
    for f in futs: f.result()
wall_s = time.perf_counter() - t0

for c_h in cursors:
    c_h.close()

if mode == "CONC_MIXED_RW":
    vc, vs = con.execute("SELECT COUNT(*), SUM(net_amt) FROM conc_sink").fetchone()
    con.execute("DROP TABLE IF EXISTS conc_sink;")
    con.execute("FORCE CHECKPOINT;")"""

if "FORCE CHECKPOINT;" not in txt:
    assert old_dk_tail in txt, "Could not locate DuckDB tail block in step_c1_4!"
    txt = txt.replace(old_dk_tail, new_dk_tail)

# 2. Ensure ClickHouse HTTP endpoint passes async_insert=0 cleanly in URL query string
txt = txt.replace(
    'base_url = f"http://127.0.0.1:18123/?user=default&password={urllib.parse.quote(PASS)}&database=finops_bench"',
    'base_url = f"http://127.0.0.1:18123/?user=default&password={urllib.parse.quote(PASS)}&database=finops_bench&async_insert=0"'
)
txt = txt.replace(
    'INSERT INTO conc_sink SETTINGS async_insert=0 SELECT',
    'INSERT INTO conc_sink SELECT'
)

SCRIPT_C14.write_text(txt, encoding="utf-8", newline="\n")
print("=== [1/2] Patched DuckDB cursor release + FORCE CHECKPOINT & ClickHouse HTTP async_insert=0 ===", flush=True)
print("=== [2/2] Smart-Resuming Concurrency Suite (#091 -> #150) ===", flush=True)
subprocess.run([sys.executable, str(SCRIPT_C14)], check=True)
import ast
from pathlib import Path

WORKER = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\gcp_cloud_payload\rev3_cloud_worker.py")
src = WORKER.read_text(encoding="utf-8")

old_copy = "COPY clean_tx TO '/mnt/lake/e2e_100m_stage/clean_out.parquet' (FORMAT PARQUET, CODEC 'ZSTD', COMPRESSION_LEVEL 3); CHECKPOINT;"
new_copy = "COPY clean_tx TO '/var/lib/duckdb/clean_out.parquet' (FORMAT PARQUET, CODEC 'ZSTD', COMPRESSION_LEVEL 3); CHECKPOINT;"
assert old_copy in src or new_copy in src, "Target DuckDB COPY statement not found"
src = src.replace(old_copy, new_copy)

old_unlink = '(edir / "clean_out.parquet").unlink(missing_ok=True)'
new_unlink = 'W.sh(["docker", "exec", W.CN_NAME, "rm", "-f", "/var/lib/duckdb/clean_out.parquet"])'
if old_unlink in src:
    src = src.replace(old_unlink, new_unlink)

anchor = "    for eng, prof in suites:\n        for rep in range(1, n_reps + 1):"
resume_guard = """    done_pairs = set()
    if out_csv.exists():
        import pandas as _pd
        _df = _pd.read_csv(out_csv)
        if {"engine", "tuning_profile", "rep"}.issubset(_df.columns):
            _cnt = _df.groupby(["engine", "tuning_profile"])["rep"].nunique()
            done_pairs = {k for k, v in _cnt.items() if v >= n_reps}
    for eng, prof in suites:
        if (eng, prof) in done_pairs:
            print(f"  [RESUME SKIP B3] {eng} | {prof} already has {n_reps} reps", flush=True)
            continue
        for rep in range(1, n_reps + 1):"""
if "done_pairs = set()" not in src:
    assert anchor in src, "B3 loop anchor not found"
    src = src.replace(anchor, resume_guard, 1)

ast.parse(src, filename=str(WORKER))
WORKER.write_text(src, encoding="utf-8", newline="\n")
print("[OK] Patched B3 DuckDB writable path + resume guard")

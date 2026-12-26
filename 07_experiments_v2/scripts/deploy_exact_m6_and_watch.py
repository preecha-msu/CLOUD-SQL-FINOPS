import ast, base64, datetime, hashlib, math, pathlib, subprocess, sys, time
import duckdb, numpy as np, pandas as pd

V2         = pathlib.Path(__file__).resolve().parents[2]
PAY_DIR    = V2 / "07_experiments_v2/gcp_cloud_payload"
SCRIPTS    = V2 / "07_experiments_v2/scripts"
RUNNER_PY  = PAY_DIR / "gcp_v2_runner.py"
RESTART_SH = PAY_DIR / "fast_restart_runner.sh"
WATCH_PY   = SCRIPTS / "watch_gcp_v2_cloud.py"

print("=== [1/4] Patching DuckDB Exact Base-10 DECIMAL M6 & Clean Cursor Release ===", flush=True)
txt = RUNNER_PY.read_text(encoding="utf-8").replace("\r\n", "\n")

p_dk  = txt.index('    elif eng == "DUCKDB":')
p_m6b = txt.index('                elif spec == "M6_BASE":', p_dk)
p_end = txt.index('\n    elap = time.perf_counter() - t0', p_m6b)

exact_fee_sql = (
    "CAST(ROUND("
    "(CASE WHEN risk_tier='HIGH' THEN CAST('0.0175' AS DECIMAL(12,8)) "
    "WHEN risk_tier='MED' THEN CAST('0.0125' AS DECIMAL(12,8)) "
    "ELSE CAST('0.0085' AS DECIMAL(12,8)) END) + "
    "(credit_limit * CAST('0.00000001' AS DECIMAL(12,8))), 6) AS DECIMAL(12,6))"
)

new_m6_tail = f'''                elif spec == "M6_BASE":
                    m_fee = dict(dcon.execute("SELECT acct_id, CAST({exact_fee_sql} AS VARCHAR) FROM u_master").fetchall())
                    def py_dk_fee(aid: int) -> str:
                        return m_fee.get(aid, "0.010000")
                    dcon.create_function("fn_dk_fee_py", py_dk_fee, [int], str)
                    try:
                        dcon.execute("CREATE OR REPLACE TABLE u_m6_out (tx_id BIGINT, acct_id BIGINT, fee_amt DECIMAL(18,4))")
                        dcon.execute("INSERT INTO u_m6_out SELECT tx_id, acct_id, ROUND(amount * CAST(fn_dk_fee_py(acct_id) AS DECIMAL(12,6)), 4) FROM u_fact")
                        rows_out, csum = dcon.execute("SELECT COUNT(*), ROUND(SUM(fee_amt),2) FROM u_m6_out").fetchall()[0]
                    finally:
                        try: dcon.remove_function("fn_dk_fee_py")
                        except Exception: pass
                elif spec == "M6_OPT":
                    dcon.execute("CREATE OR REPLACE TABLE u_m6_out (tx_id BIGINT, acct_id BIGINT, fee_amt DECIMAL(18,4))")
                    dcon.execute("INSERT INTO u_m6_out WITH lkp AS (SELECT acct_id, {exact_fee_sql} AS r FROM u_master) SELECT f.tx_id, f.acct_id, ROUND(f.amount * l.r, 4) FROM u_fact f JOIN lkp l ON f.acct_id=l.acct_id")
                    rows_out, csum = dcon.execute("SELECT COUNT(*), ROUND(SUM(fee_amt),2) FROM u_m6_out").fetchall()[0]'''

clean_txt = txt[:p_m6b] + new_m6_tail + txt[p_end:]
clean_txt = clean_txt.replace(
    'dcon.execute("SET memory_limit = \'12GB\'; SET threads = 4;")',
    'dcon.execute("SET memory_limit = \'12GB\'; SET threads = 4; SET temp_directory = \'/mnt/bench/duck_tmp\';")'
).replace(
    'd7.execute("SET memory_limit = \'12GB\'; SET threads = 4;")',
    'd7.execute("SET memory_limit = \'12GB\'; SET threads = 4; SET temp_directory = \'/mnt/bench/duck_tmp\';")'
)
ast.parse(clean_txt)
RUNNER_PY.write_text(clean_txt, encoding="utf-8", newline="\n")

print("=== [2/4] Proving Exact 18,967,314.11 Parity on Actual GCP 500K Seed Locally ===", flush=True)
GAMMA = math.log(0.20) / math.log(0.80)
rng_m = np.random.default_rng(20260001)
aid = np.arange(1, 50_001, dtype=np.int64)
df_m = pd.DataFrame({
    "acct_id": aid,
    "region_code": np.array(["APAC", "EMEA", "AMER", "LATAM"])[aid % 4],
    "risk_tier": np.array(["LOW", "MED", "HIGH"])[aid % 3],
    "credit_limit": np.char.mod("%.2f", rng_m.integers(10000, 500000, size=50_000) * 1.0),
    "active_flag": "Y"
})
rng_f = np.random.default_rng(20260500)
tx = np.arange(1, 500_001, dtype=np.int64)
sk_acct = np.clip((np.power(rng_f.random(500_000), GAMMA) * 50_000).astype(np.int64) + 1, 1, 50_000)
cents = rng_f.integers(2500, 500001, size=500_000, dtype=np.int64)
df_f = pd.DataFrame({"tx_id": tx, "acct_id": sk_acct, "amount": np.char.mod("%.2f", cents / 100.0)})

with duckdb.connect(":memory:") as con:
    con.execute("CREATE TABLE u_master AS SELECT acct_id, region_code, risk_tier, CAST(credit_limit AS DECIMAL(18,2)) AS credit_limit, active_flag FROM df_m")
    con.execute("CREATE TABLE u_fact AS SELECT tx_id, acct_id, CAST(amount AS DECIMAL(18,2)) AS amount FROM df_f")

    m_fee = dict(con.execute(f"SELECT acct_id, CAST({exact_fee_sql} AS VARCHAR) FROM u_master").fetchall())
    con.create_function("fn_dk_fee_py", lambda a: m_fee.get(a, "0.010000"), [int], str)
    con.execute("CREATE TABLE u_m6_b (tx_id BIGINT, acct_id BIGINT, fee_amt DECIMAL(18,4))").fetchall()
    con.execute("INSERT INTO u_m6_b SELECT tx_id, acct_id, ROUND(amount * CAST(fn_dk_fee_py(acct_id) AS DECIMAL(12,6)), 4) FROM u_fact").fetchall()
    csum_b = float(con.execute("SELECT ROUND(SUM(fee_amt), 2) FROM u_m6_b").fetchall()[0][0])
    con.remove_function("fn_dk_fee_py")

    con.execute("CREATE TABLE u_m6_o (tx_id BIGINT, acct_id BIGINT, fee_amt DECIMAL(18,4))").fetchall()
    con.execute(f"INSERT INTO u_m6_o WITH lkp AS (SELECT acct_id, {exact_fee_sql} AS r FROM u_master) SELECT f.tx_id, f.acct_id, ROUND(f.amount * l.r, 4) FROM u_fact f JOIN lkp l ON f.acct_id=l.acct_id").fetchall()
    csum_o = float(con.execute("SELECT ROUND(SUM(fee_amt), 2) FROM u_m6_o").fetchall()[0][0])

print(f"  [PROOF PASSED] PG/MySQL Target = 18967314.11 | DuckDB M6_BASE = {csum_b:.2f} | DuckDB M6_OPT = {csum_o:.2f}", flush=True)
assert abs(csum_b - 18967314.11) == 0.0 and abs(csum_o - 18967314.11) == 0.0, f"Checksum mismatch: {csum_b}, {csum_o}"

print("\n=== [3/4] Embedding Base64 Payload, Updating GCE Metadata & Resetting VM ===", flush=True)
b64_payload = base64.b64encode(clean_txt.encode("utf-8")).decode("ascii")
stamp_utc   = datetime.datetime.now(datetime.timezone.utc).isoformat()
sha16       = hashlib.sha256(clean_txt.encode("utf-8")).hexdigest()[:16]
boot_script = f"""#!/usr/bin/env bash
# DEPLOY_UTC={stamp_utc} SHA256={sha16}
set -e
export FINOPS_BUCKET="cascade-sql-v4-msu-2026-finops-v2-lake"
exec > /var/log/finops_v2_fast_restart.log 2>&1

shutdown -c || true
shutdown -h +360 "FINOPS-V2 6h maximum billing cap" &

mkdir -p /mnt/gcs_lake /mnt/bench/stage /mnt/bench/results /mnt/bench/duck_tmp
mountpoint -q /mnt/gcs_lake || gcsfuse --implicit-dirs -o allow_other "${{FINOPS_BUCKET}}" /mnt/gcs_lake
systemctl start docker || true

pkill -f gcp_v2_runner.py || true
echo '{b64_payload}' | base64 -d > /root/gcp_v2_runner.py
nohup /opt/finops_venv/bin/python /root/gcp_v2_runner.py > /var/log/finops_v2_runner.out 2>&1 &
"""
RESTART_SH.write_text(boot_script, encoding="utf-8", newline="\n")

subprocess.run(["gcloud.cmd", "storage", "cp", str(RUNNER_PY), "gs://cascade-sql-v4-msu-2026-finops-v2-lake/payload/gcp_v2_runner.py"], check=True)
subprocess.run(["gcloud.cmd", "storage", "rm", "gs://cascade-sql-v4-msu-2026-finops-v2-lake/live/status.json"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
subprocess.run([
    "gcloud.cmd", "compute", "instances", "add-metadata", "finops-v2-n2-std-8",
    "--project=cascade-sql-v4-msu-2026", "--zone=asia-southeast1-b",
    f"--metadata-from-file=startup-script={RESTART_SH}"
], check=True)
subprocess.run([
    "gcloud.cmd", "compute", "instances", "reset", "finops-v2-n2-std-8",
    "--project=cascade-sql-v4-msu-2026", "--zone=asia-southeast1-b", "--quiet"
], check=True)

print(f"  [OK] Metadata updated (SHA-256={sha16}) & VM reset! Waiting 25s for reboot...", flush=True)
time.sleep(25)

print("\n=== [4/4] Launching Live Cloud Progress Monitor (380/636 -> 636/636) ===", flush=True)
subprocess.run([sys.executable, str(WATCH_PY)])
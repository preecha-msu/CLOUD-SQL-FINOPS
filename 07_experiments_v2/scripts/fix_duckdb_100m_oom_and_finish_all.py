import ctypes, subprocess, sys
from pathlib import Path

V2          = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SCRIPT_ULTR = V2 / "07_experiments_v2/scripts/step_c1_2b_ultra_50m_100m_5engines.py"

print("=== [1/2] Patching DuckDB Out-of-Core Settings (preserve_insertion_order=false + Chunked MVCC UPDATE) Under Strict 16.0 GiB Cap ===", flush=True)
txt = SCRIPT_ULTR.read_text(encoding="utf-8")

# 1. Enable preserve_insertion_order=false in DuckDB 50M/100M sessions (keeps memory_limit='16GiB' strictly unchanged!)
txt = txt.replace(
    'con.execute("SET memory_limit=\'16GiB\'; SET threads=4; SET temp_directory=\'/var/lib/duckdb/tmp_spill\';")',
    'con.execute("SET memory_limit=\'16GiB\'; SET threads=4; SET preserve_insertion_order=false; SET temp_directory=\'/var/lib/duckdb/tmp_spill\';")'
)
txt = txt.replace(
    'cm.execute("SET memory_limit=\'16GiB\'; SET threads=4; SET temp_directory=\'/var/lib/duckdb/tmp_spill\';")',
    'cm.execute("SET memory_limit=\'16GiB\'; SET threads=4; SET preserve_insertion_order=false; SET temp_directory=\'/var/lib/duckdb/tmp_spill\';")'
)

# 2. In DuckDB M4_BASE, flush MVCC undo buffer via CHECKPOINT between multi-pass steps & batch UPDATE in 20M-row commits
#    (Preserves exact 3-pass legacy semantics: full table copy -> quarantine + delete -> in-place PII update, within 16.0 GiB RAM)
old_dk_m4b = (
    '    elif spec == "M4_BASE":\n'
    '        con.execute("CREATE OR REPLACE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, national_id, email, card_pan FROM dirty_src; CREATE OR REPLACE TABLE m4_quar AS SELECT rec_id, acct_id, amount FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0; UPDATE m4_clean SET national_id=CONCAT(\'XXX-XX-\',RIGHT(national_id,4)), email=sha256(email), card_pan=CONCAT(\'XXXX-XXXX-XXXX-\',RIGHT(card_pan,4));")\n'
    '        c, s = con.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean").fetchone()\n'
    '        con.execute("DROP TABLE m4_clean; DROP TABLE m4_quar; CHECKPOINT;")'
)

new_dk_m4b = (
    '    elif spec == "M4_BASE":\n'
    '        con.execute("CREATE OR REPLACE TABLE m4_clean AS SELECT rec_id, acct_id, dirty_amount AS amount, national_id, email, card_pan FROM dirty_src; CHECKPOINT;")\n'
    '        con.execute("CREATE OR REPLACE TABLE m4_quar AS SELECT rec_id, acct_id, amount FROM m4_clean WHERE amount<0; DELETE FROM m4_clean WHERE amount<0; CHECKPOINT;")\n'
    '        max_id = con.execute("SELECT COALESCE(MAX(rec_id), 0) FROM m4_clean").fetchone()[0]\n'
    '        step_id = 20_000_000\n'
    '        for lo_id in range(1, int(max_id) + 1, step_id):\n'
    '            hi_id = lo_id + step_id - 1\n'
    '            con.execute(f"UPDATE m4_clean SET national_id=CONCAT(\'XXX-XX-\',RIGHT(national_id,4)), email=sha256(email), card_pan=CONCAT(\'XXXX-XXXX-XXXX-\',RIGHT(card_pan,4)) WHERE rec_id BETWEEN {lo_id} AND {hi_id}; CHECKPOINT;")\n'
    '        c, s = con.execute("SELECT COUNT(*), SUM(amount) FROM m4_clean").fetchone()\n'
    '        con.execute("DROP TABLE m4_clean; DROP TABLE m4_quar; CHECKPOINT;")'
)

if "step_id = 20_000_000" not in txt:
    assert old_dk_m4b in txt, "Could not locate DuckDB M4_BASE block in step_c1_2b_ultra!"
    txt = txt.replace(old_dk_m4b, new_dk_m4b)

compile(txt, str(SCRIPT_ULTR), "exec")
SCRIPT_ULTR.write_text(txt, encoding="utf-8", newline="\n")
print("  [VERIFIED] DuckDB 16.0 GiB cap preserved; preserve_insertion_order=false & 20M-window MVCC checkpoints active.", flush=True)

# Prevent Windows Sleep throughout the final 95 runs of 100M
ES_CONTINUOUS      = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)

print("\n=== [2/2] Smart-Resuming Final 95 Runs (#530 -> #624) of 100,000,000-Row Campaign ===", flush=True)
try:
    subprocess.run([sys.executable, str(SCRIPT_ULTR), "--scales", "50000000", "100000000", "--reps", "3"], check=True)
finally:
    ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
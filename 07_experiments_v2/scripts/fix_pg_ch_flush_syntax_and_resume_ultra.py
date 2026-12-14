import ctypes, subprocess, sys
from pathlib import Path

V2          = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SCRIPT_ULTR = V2 / "07_experiments_v2/scripts/step_c1_2b_ultra_50m_100m_5engines.py"

print("=== [1/2] Fixing Engine-Specific Log Flush Syntax in step_c1_2b_ultra_50m_100m_5engines.py ===", flush=True)
txt = SCRIPT_ULTR.read_text(encoding="utf-8")

# 1. PostgreSQL uses CHECKPOINT; (not MySQL's FLUSH LOGS;)
txt = txt.replace(
    "SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar; FLUSH LOGS;\").splitlines()[-1].split(\"|\")",
    "SELECT COUNT(*), SUM(amount) FROM m4_clean; DROP TABLE m4_clean, m4_quar; CHECKPOINT;\").splitlines()[-1].split(\"|\")"
)

# 2. ClickHouse uses standard DROP TABLE (not MySQL's FLUSH LOGS;)
txt = txt.replace(
    "FORMAT TabSeparated; DROP TABLE m4_clean, m4_quar; FLUSH LOGS;",
    "FORMAT TabSeparated; DROP TABLE m4_clean, m4_quar;"
)

# Verify FLUSH LOGS remains ONLY on MySQL/MariaDB lines (which split by '\t')
for idx, ln in enumerate(txt.splitlines(), 1):
    if "FLUSH LOGS;" in ln:
        assert 'split("\\t")' in ln and "mq(" in ln, f"Unexpected FLUSH LOGS on line {idx}: {ln}"

# Compile check before running
compile(txt, str(SCRIPT_ULTR), "exec")
SCRIPT_ULTR.write_text(txt, encoding="utf-8", newline="\n")
print("  [VERIFIED] PG17 -> CHECKPOINT; | ClickHouse -> clean DROP; | MySQL/MariaDB -> FLUSH LOGS;", flush=True)

# Keep Windows awake during the remaining 50M & 100M runs
ES_CONTINUOUS      = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)

print("\n=== [2/2] Smart-Resuming Ultra-Scale Campaign From Run #432 -> #624 (50M Remainder + Full 100M) ===", flush=True)
try:
    subprocess.run([sys.executable, str(SCRIPT_ULTR), "--scales", "50000000", "100000000", "--reps", "3"], check=True)
finally:
    ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
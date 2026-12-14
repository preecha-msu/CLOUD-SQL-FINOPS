import ctypes, subprocess, sys
from pathlib import Path

V2          = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SCRIPT_ULTR = V2 / "07_experiments_v2/scripts/step_c1_2b_ultra_50m_100m_5engines.py"

print("=== [1/2] Replacing Nested f-string Braces With Parameterized DuckDB Query (? AND ?) ===", flush=True)
txt = SCRIPT_ULTR.read_text(encoding="utf-8")

bad_line = (
    '            con.execute(f"UPDATE m4_clean SET national_id=CONCAT(\'XXX-XX-\',RIGHT(national_id,4)), '
    'email=sha256(email), card_pan=CONCAT(\'XXXX-XXXX-XXXX-\',RIGHT(card_pan,4)) '
    'WHERE rec_id BETWEEN {lo_id} AND {hi_id}; CHECKPOINT;")'
)

clean_lines = (
    '            con.execute("UPDATE m4_clean SET national_id=CONCAT(\'XXX-XX-\',RIGHT(national_id,4)), '
    'email=sha256(email), card_pan=CONCAT(\'XXXX-XXXX-XXXX-\',RIGHT(card_pan,4)) '
    'WHERE rec_id BETWEEN ? AND ?", [lo_id, hi_id])\n'
    '            con.execute("CHECKPOINT;")'
)

if bad_line in txt:
    txt = txt.replace(bad_line, clean_lines)
elif "{lo_id}" in txt or "{hi_id}" in txt:
    raise RuntimeError("Found unexpected {lo_id}/{hi_id} pattern; please inspect step_c1_2b_ultra_50m_100m_5engines.py")

assert "{lo_id}" not in txt and "{hi_id}" not in txt, "Unescaped lo_id/hi_id still present!"
compile(txt, str(SCRIPT_ULTR), "exec")
SCRIPT_ULTR.write_text(txt, encoding="utf-8", newline="\n")
print("  [VERIFIED] Zero nested f-string braces; DuckDB parameterized chunked UPDATE + CHECKPOINT ready.", flush=True)

# Keep Windows awake until all 624/624 Multi-Scale runs finish
ES_CONTINUOUS      = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)

print("\n=== [2/2] Smart-Resuming Final 95 Runs (#530 -> #624) of 100,000,000-Row Campaign ===", flush=True)
try:
    subprocess.run([sys.executable, str(SCRIPT_ULTR), "--scales", "50000000", "100000000", "--reps", "3"], check=True)
finally:
    ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
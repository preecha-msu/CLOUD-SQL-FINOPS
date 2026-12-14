import datetime, subprocess, sys, time
from pathlib import Path

SCRIPT_C1 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\step_c1_1_core500k_randomized_10reps.py")
TARGET_UTC_DATE = datetime.date(2026, 12, 12)

while True:
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    if now_utc.date() >= TARGET_UTC_DATE and (now_utc.date() > TARGET_UTC_DATE or now_utc.minute >= 5 or now_utc.hour >= 1):
        print(f"\n=== [UTC DAY-2 ACTIVE: {now_utc.isoformat()}] Launching Core 500K Randomized Block Reps 6..10 ===", flush=True)
        break
    target_dt = datetime.datetime(2026, 12, 12, 0, 5, 0, tzinfo=datetime.timezone.utc)
    rem_min = max(0.0, (target_dt - now_utc).total_seconds() / 60.0)
    print(f"  [WAITING FOR UTC DATE 2026-12-12T00:05Z (07:05 THA)] Current UTC={now_utc.strftime('%Y-%m-%d %H:%M:%S')}Z (~{rem_min:.1f} min remaining)...", flush=True)
    time.sleep(min(300, max(10, int((target_dt - now_utc).total_seconds()))))

subprocess.run([sys.executable, str(SCRIPT_C1), "--start-rep", "6", "--end-rep", "10"], check=True)

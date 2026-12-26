import csv, datetime, io, shutil, sys, time
from pathlib import Path
import psutil

V2      = Path(__file__).resolve().parents[2]
U_CSV   = V2 / "07_experiments_v2/raw_logs/telemetry_v2_ultrascale_4engines.csv"
TZ_TH   = datetime.timezone(datetime.timedelta(hours=7))
TOTAL   = 108  # 9 specs x 4 engines x 3 reps (for 10M tier)

def now_th():
    return datetime.datetime.now(TZ_TH).strftime("%Y-%m-%d %H:%M:%S")

def read_completed_rows():
    if not U_CSV.exists():
        return []
    raw = U_CSV.read_bytes().decode("utf-8", errors="ignore")
    lines = [ln for ln in raw.splitlines() if ln.strip()]
    if len(lines) <= 1:
        return []
    return list(csv.DictReader(io.StringIO("\n".join(lines))))

def get_active_tasks():
    runner_alive = False
    worker_info  = None
    db_cpu = []
    for p in psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
        try:
            cmd = " ".join(p.info["cmdline"] or [])
            nm  = (p.info["name"] or "").lower()
            if "step07b" in cmd or "step06" in cmd:
                runner_alive = True
            if "v2_ultra_worker.py" in cmd or "v2_isolated_worker.py" in cmd:
                args = (p.info["cmdline"] or [])[-3:]
                age  = time.time() - p.info["create_time"]
                mem  = p.memory_info().rss / 1048576.0
                worker_info = f"PID={p.pid} | Task={' '.join(args)} | Running={age:.1f}s | RSS={mem:.0f}MB"
            if nm in ("oracle.exe", "postgres.exe", "mysqld.exe"):
                c = p.cpu_percent(interval=None)
                if c > 1.0:
                    db_cpu.append(f"{nm.split('.')[0]}:{c:.0f}%")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return runner_alive, worker_info, ", ".join(db_cpu[:3])

# Prime psutil CPU counters
for p in psutil.process_iter():
    try: p.cpu_percent(interval=None)
    except Exception: pass

print(f"[{now_th()}] === LIVE MONITOR STARTED (Polling every 5s | Press Ctrl+C to exit monitor safely) ===", flush=True)
last_count = -1

try:
    while True:
        time.sleep(5)
        rows = read_completed_rows()
        done = len(rows)
        pct  = (done / TOTAL) * 100.0
        runner_ok, worker, active_db = get_active_tasks()
        c_gb = shutil.disk_usage("C:\\").free / (1024**3)
        e_gb = shutil.disk_usage("E:\\").free / (1024**3)

        last_str = "None yet"
        eta_str  = "calc..."
        if rows:
            r_last = rows[-1]
            last_str = f"Rep{r_last['rep_no']} {r_last['spec']} {r_last['engine']} ({float(r_last['elapsed_s']):.2f}s)"
            t0 = datetime.datetime.fromisoformat(rows[0]["captured_utc"])
            t1 = datetime.datetime.fromisoformat(rows[-1]["captured_utc"])
            if done >= 2:
                avg_s = max(0.5, (t1 - t0).total_seconds() / (done - 1))
                rem_m = ((TOTAL - done) * avg_s) / 60.0
                eta_str = f"~{rem_m:.1f}m left"

        if done != last_count and rows:
            print(f"[{now_th()}] [SAVED {done:>3}/{TOTAL} ({pct:5.1f}%)] Last Done: {last_str} | {eta_str}", flush=True)
            last_count = done

        cur_act = worker if worker else ("Switching next subprocess..." if runner_ok else "IDLE / STOPPED")
        db_tag  = f" | DB Load=[{active_db}]" if active_db else ""
        print(f"[{now_th()}]   -> Active Now: {cur_act}{db_tag} | Disk Free C:={c_gb:.2f}GB, E:={e_gb:.1f}GB", flush=True)

        if done >= TOTAL:
            print(f"\n[{now_th()}] === [COMPLETE] All {done}/{TOTAL} runs of 10M Tier finished! ===", flush=True)
            break
        if not runner_ok and not worker:
            print(f"\n[{now_th()}] [WARNING] Main benchmark process is no longer running at {done}/{TOTAL} runs! Check main window.", flush=True)
            break
except KeyboardInterrupt:
    print(f"\n[{now_th()}] Monitor closed safely (Benchmark in main window continues unaffected).")
import csv, datetime, io, shutil, time
from pathlib import Path
import psutil

V2        = Path(__file__).resolve().parents[2]
U_CSV     = V2 / "07_experiments_v2/raw_logs/telemetry_v2_ultrascale_4engines.csv"
CSV_STAGE = V2 / "_local_engines/ultra_e_storage/csv_stage"
TZ_TH     = datetime.timezone(datetime.timedelta(hours=7))
TARGET    = 300  # 10M (108) + 50M (96) + 100M (96)

def now_th():
    return datetime.datetime.now(TZ_TH).strftime("%Y-%m-%d %H:%M:%S")

def read_rows():
    if not U_CSV.exists():
        return []
    raw = U_CSV.read_bytes().decode("utf-8", errors="ignore")
    lines = [ln for ln in raw.splitlines() if ln.strip()]
    return list(csv.DictReader(io.StringIO("\n".join(lines)))) if len(lines) > 1 else []

def detect_live_phase():
    runner_pid = None
    runner_nm  = ""
    runner_age = 0.0
    worker_str = None
    db_active  = []

    for p in psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
        try:
            cmd = " ".join(p.info["cmdline"] or [])
            nm  = (p.info["name"] or "").lower()
            if any(k in cmd for k in ("step07b2_resume", "step07b2_run", "step07b1", "step06")):
                runner_pid = p.pid
                runner_nm  = [x for x in (p.info["cmdline"] or []) if "step0" in x][-1]
                runner_age = (time.time() - p.info["create_time"]) / 60.0
            if "v2_ultra_worker.py" in cmd:
                args  = (p.info["cmdline"] or [])[-3:]
                w_age = time.time() - p.info["create_time"]
                w_mem = p.memory_info().rss / 1048576.0
                t_m   = int(args[2]) // 1_000_000 if len(args) == 3 and args[2].isdigit() else args[-1]
                worker_str = f"WORKER RUNNING [Tier={t_m}M | Engine={args[0]} | Spec={args[1]}] Elapsed={w_age:.1f}s (RSS={w_mem:.0f}MB)"
            if nm in ("oracle.exe", "postgres.exe", "mysqld.exe"):
                c = p.cpu_percent(interval=None)
                if c >= 15.0:
                    db_active.append(f"{nm.split('.')[0]}:{c:.0f}%")
        except (psutil.NoSuchProcess, psutil.AccessDenied, ValueError, IndexError):
            pass

    fact_files = []
    if CSV_STAGE.exists():
        for f in sorted(CSV_STAGE.glob("ultra_fact_*.csv")):
            if f.is_file():
                fact_files.append(f"{f.name}={f.stat().st_size/1048576:.0f}MB")

    if worker_str:
        phase = worker_str
    elif runner_pid and fact_files and not db_active:
        phase = f"STREAMING CSV TO E:\\ ({', '.join(fact_files)})"
    elif runner_pid and db_active:
        phase = f"DB BULK-LOAD / INDEXING ({', '.join(db_active)})"
    elif runner_pid:
        phase = f"RUNNER ACTIVE ({Path(runner_nm).name}, PID={runner_pid}, up {runner_age:.1f}m)"
    else:
        phase = "IDLE / NO ACTIVE RUNNER DETECTED"

    return runner_pid is not None, phase, ", ".join(db_active[:3])

for p in psutil.process_iter():
    try: p.cpu_percent(interval=None)
    except Exception: pass

print(f"[{now_th()}] === V2 LIVE STATUS MONITOR (Target: 300 Runs = 10M:108 + 50M:96 + 100M:96) ===", flush=True)
t0_sess   = time.time()
base_done = None
last_done = -1

try:
    while True:
        time.sleep(5)
        rows = read_rows()
        done = len(rows)
        if base_done is None:
            base_done = done

        c10  = sum(1 for r in rows if r["tier_rows"] == "10000000")
        c50  = sum(1 for r in rows if r["tier_rows"] == "50000000")
        c100 = sum(1 for r in rows if r["tier_rows"] == "100000000")

        alive, phase_desc, db_str = detect_live_phase()
        c_gb = shutil.disk_usage("C:\\").free / (1024**3)
        e_gb = shutil.disk_usage("E:\\").free / (1024**3)

        gained = done - base_done
        eta_tag = f"ETA ~{(((TARGET - done) * ((time.time() - t0_sess) / gained)) / 60.0):.1f}m" if gained >= 2 else "ETA calibrating..."

        if done != last_done and rows:
            rl = rows[-1]
            tm = int(rl["tier_rows"]) // 1_000_000
            print(
                f"[{now_th()}] [SAVED {done:>3}/{TARGET} ({done/TARGET*100:5.1f}%)] "
                f"Tiers=[10M:{c10}/108 | 50M:{c50}/96 | 100M:{c100}/96] | "
                f"Last={tm}M Rep{rl['rep_no']} {rl['spec']} {rl['engine']} ({float(rl['elapsed_s']):.2f}s) | {eta_tag}",
                flush=True
            )
            last_done = done

        db_tag = f" | Active_DB=[{db_str}]" if db_str else ""
        print(f"[{now_th()}]   -> {phase_desc}{db_tag} | Free C:={c_gb:.2f}GB, E:={e_gb:.1f}GB", flush=True)

        if done >= TARGET:
            print(f"\n[{now_th()}] === [100% COMPLETE] All {done}/{TARGET} Ultra-Scale runs finished! ===", flush=True)
            break
        if not alive and "WORKER RUNNING" not in phase_desc:
            print(f"\n[{now_th()}] [ALERT] Runner is NOT running (Saved={done}/{TARGET}). Please run step07b2_resume_50m_100m.py in main window!", flush=True)
            break
except KeyboardInterrupt:
    print(f"\n[{now_th()}] Monitor closed safely (benchmark continues running).")
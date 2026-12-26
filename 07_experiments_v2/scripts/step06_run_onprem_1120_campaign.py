import csv, datetime, hashlib, json, subprocess, sys, time
from pathlib import Path

V2        = Path(__file__).resolve().parents[2]
SCRIPTS   = V2 / "07_experiments_v2/scripts"
RAW_DIR   = V2 / "07_experiments_v2/raw_logs"
WORKER    = SCRIPTS / "v2_isolated_worker.py"
CSV_OUT   = RAW_DIR / "telemetry_v2_onprem_4engines_1120runs.csv"
LOG_OUT   = RAW_DIR / "campaign_v2_onprem_1120runs.log"
SHA_OUT   = RAW_DIR / "onprem_1120runs_sha256.txt"

ENGINES   = ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]
CACHE_MDS = ["COLD", "WARM"]
VARIANTS  = ["BASE", "OPT"]
SCALES    = {
    "M1": 50_000,
    "M2": 1_000_000,
    "M3": 50_000,
    "M4": 200_000,
    "M5": 1_000_000,
    "M6": 50_000,
    "M7": 500_000,
}
REPS = 10

FIELDS = [
    "run_id", "env_loc", "rep_no", "cache_mode", "module_code", "variant_name",
    "engine", "scale_rows", "rows_out", "checksum", "elapsed_s", "cpu_s",
    "mem_mb", "phys_reads", "redo_mb", "egress_mb", "disk_mb", "captured_utc"
]

done_keys = set()
next_id = 1
if CSV_OUT.exists():
    with open(CSV_OUT, "r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            done_keys.add((int(r["rep_no"]), r["cache_mode"], r["module_code"], r["variant_name"], r["engine"]))
            next_id = max(next_id, int(r["run_id"]) + 1)
else:
    with open(CSV_OUT, "w", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=FIELDS).writeheader()

total_target = REPS * len(CACHE_MDS) * len(SCALES) * len(VARIANTS) * len(ENGINES)
print(f"=== Starting V2 Unbiased 4-Engine Campaign: {len(done_keys)}/{total_target} already saved ===", flush=True)

t_start_all = time.perf_counter()
ref_registry = {}

with open(CSV_OUT, "a", encoding="utf-8", newline="") as cf, \
     open(LOG_OUT, "a", encoding="utf-8", newline="\n") as lf:
    writer = csv.DictWriter(cf, fieldnames=FIELDS)

    for rep in range(1, REPS + 1):
        t_rep0 = time.perf_counter()
        for c_mode in CACHE_MDS:
            for mod, sc in SCALES.items():
                for var in VARIANTS:
                    # Rotate engine order by rep_no to eliminate sequential thermal/OS drift bias
                    rot_engines = ENGINES[(rep - 1) % 4:] + ENGINES[:(rep - 1) % 4]
                    for eng in rot_engines:
                        key = (rep, c_mode, mod, var, eng)
                        if key in done_keys:
                            continue
                        res = subprocess.run(
                            [sys.executable, str(WORKER), eng, mod, var, c_mode, str(sc)],
                            capture_output=True, text=True
                        )
                        if res.returncode != 0:
                            raise RuntimeError(f"Failed on {key}:\n{res.stderr}\n{res.stdout}")
                        d = json.loads(res.stdout.strip().splitlines()[-1])

                        # Strict zero-bias equivalence check across all engines & repetitions
                        if mod in ref_registry:
                            exp_r, exp_s = ref_registry[mod]
                            assert d["rows_out"] == exp_r and abs(d["checksum"] - exp_s) <= 0.02, (
                                f"Checksum drift on {key}: got ({d['rows_out']}, {d['checksum']}) vs ({exp_r}, {exp_s})"
                            )
                        else:
                            ref_registry[mod] = (d["rows_out"], d["checksum"])

                        ts_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
                        row = {
                            "run_id": next_id, "env_loc": "ONPREM_WIN_V2", "rep_no": rep,
                            "cache_mode": c_mode, "module_code": mod, "variant_name": var,
                            "engine": eng, "scale_rows": sc, "rows_out": d["rows_out"],
                            "checksum": f"{d['checksum']:.2f}", "elapsed_s": f"{d['elapsed_s']:.5f}",
                            "cpu_s": f"{d['cpu_s']:.5f}", "mem_mb": f"{d['mem_mb']:.2f}",
                            "phys_reads": d["phys_reads"], "redo_mb": f"{d['redo_mb']:.3f}",
                            "egress_mb": f"{d['egress_mb']:.3f}", "disk_mb": f"{d['disk_mb']:.3f}",
                            "captured_utc": ts_utc,
                        }
                        writer.writerow(row)
                        cf.flush()
                        lf.write(json.dumps(row) + "\n")
                        lf.flush()
                        done_keys.add(key)
                        next_id += 1

        rep_min = (time.perf_counter() - t_rep0) / 60.0
        tot_min = (time.perf_counter() - t_start_all) / 60.0
        print(f"  [CHECKPOINT] Completed Rep {rep:>2}/{REPS} | Saved {len(done_keys):>4}/{total_target} runs | Rep={rep_min:.2f}m, Elapsed={tot_min:.2f}m", flush=True)

assert len(done_keys) == total_target, f"Expected {total_target} runs, got {len(done_keys)}"

sha_csv = hashlib.sha256(CSV_OUT.read_bytes()).hexdigest()
sha_log = hashlib.sha256(LOG_OUT.read_bytes()).hexdigest()
SHA_OUT.write_text(
    f"{sha_csv}  {CSV_OUT.name}  ({CSV_OUT.stat().st_size:,} bytes)\n"
    f"{sha_log}  {LOG_OUT.name}  ({LOG_OUT.stat().st_size:,} bytes)\n",
    encoding="utf-8"
)
print("\n=== [100% REAL EXECUTION COMPLETE: 1,120 ISOLATED RUNS] ===")
print(f"  CSV : {CSV_OUT.name} ({CSV_OUT.stat().st_size:,} bytes) -> SHA-256: {sha_csv}")
print(f"  LOG : {LOG_OUT.name} ({LOG_OUT.stat().st_size:,} bytes) -> SHA-256: {sha_log}")
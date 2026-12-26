import csv, os, shutil, subprocess, sys, time
from decimal import Decimal
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
OUT_DIR = EXP / "raw_logs/gcp_rev5_empirical_closure"
OUT_DIR.mkdir(parents=True, exist_ok=True)
LAKE_DIR = EXP / "_tmp_rev5_lake_20m_rv"
LAKE_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(PAYLOAD))
import finops_unified_warm_benchmark_worker as W
import psycopg

OUT_CSV = OUT_DIR / "telemetry_rev5_local_20m_warm_resource_vectors.csv"

def snap_container_counters() -> dict:
    sh_probe = (
        'awk \'/usage_usec/{u=$2}/user_usec/{us=$2}/system_usec/{sy=$2}END{printf "%d %d %d\\n",u+0,us+0,sy+0}\' /sys/fs/cgroup/cpu.stat 2>/dev/null || echo "0 0 0"; '
        'cat /sys/fs/cgroup/memory.current 2>/dev/null || echo 0; '
        'cat /sys/fs/cgroup/io.stat 2>/dev/null || true; '
        'echo "---PROCIO---"; '
        'cat /proc/[0-9]*/io 2>/dev/null || true'
    )
    r = subprocess.run(["docker", "exec", W.CN_NAME, "sh", "-c", sh_probe], capture_output=True, text=True, check=True)
    lines = r.stdout.splitlines()
    u_us, us_us, sy_us = [int(x) for x in lines[0].split()[:3]]
    cg_mem = int(lines[1].strip() or "0")
    cg_rb = cg_wb = cg_rio = cg_wio = 0
    pr_rb = pr_wb = pr_scr = pr_scw = 0
    in_proc = False
    for ln in lines[2:]:
        if ln.strip() == "---PROCIO---":
            in_proc = True
            continue
        if not in_proc:
            for tok in ln.split()[1:]:
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    if k == "rbytes": cg_rb += int(v)
                    elif k == "wbytes": cg_wb += int(v)
                    elif k == "rios": cg_rio += int(v)
                    elif k == "wios": cg_wio += int(v)
        else:
            if ":" in ln:
                k, v = ln.split(":", 1)
                iv = int(v.strip() or "0")
                if k == "read_bytes": pr_rb += iv
                elif k == "write_bytes": pr_wb += iv
                elif k == "syscr": pr_scr += iv
                elif k == "syscw": pr_scw += iv
    return {
        "cpu_total_s": u_us / 1e6,
        "cpu_user_s": us_us / 1e6,
        "cpu_sys_s": sy_us / 1e6,
        "mem_mib": cg_mem / 1048576.0,
        "cg_r_mib": cg_rb / 1048576.0,
        "cg_w_mib": cg_wb / 1048576.0,
        "cg_rios": cg_rio,
        "cg_wios": cg_wio,
        "pr_r_mib": pr_rb / 1048576.0,
        "pr_w_mib": pr_wb / 1048576.0,
        "pr_syscr": pr_scr,
        "pr_syscw": pr_scw,
    }

def diff_snap(s0: dict, s1: dict) -> dict:
    cg_r = max(0.0, s1["cg_r_mib"] - s0["cg_r_mib"])
    cg_w = max(0.0, s1["cg_w_mib"] - s0["cg_w_mib"])
    pr_r = max(0.0, s1["pr_r_mib"] - s0["pr_r_mib"])
    pr_w = max(0.0, s1["pr_w_mib"] - s0["pr_w_mib"])
    return {
        "cpu_total_s": round(max(0.0, s1["cpu_total_s"] - s0["cpu_total_s"]), 5),
        "cpu_user_s": round(max(0.0, s1["cpu_user_s"] - s0["cpu_user_s"]), 5),
        "cpu_sys_s": round(max(0.0, s1["cpu_sys_s"] - s0["cpu_sys_s"]), 5),
        "eff_r_mib": round(max(cg_r, pr_r), 3),
        "eff_w_mib": round(max(cg_w, pr_w), 3),
        "cg_rios": max(0, s1["cg_rios"] - s0["cg_rios"]),
        "cg_wios": max(0, s1["cg_wios"] - s0["cg_wios"]),
        "syscr": max(0, s1["pr_syscr"] - s0["pr_syscr"]),
        "syscw": max(0, s1["pr_syscw"] - s0["pr_syscw"]),
        "mem_mib": round(max(s0["mem_mib"], s1["mem_mib"]), 2),
    }

def main():
    env_tag = "LOCAL_WSL2"
    cpu_model = W.host_cpu_model()
    tier_rows = 20_000_000
    n_warm = 2
    specs = ["M1_OPT", "M2_BASE", "M2_OPT", "M3_OPT", "M4_BASE", "M4_OPT", "M5_OPT", "M6_BASE", "M6_OPT", "M7_BASE", "M7_OPT"]

    done = set()
    if OUT_CSV.exists():
        with OUT_CSV.open("r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("cache_mode") == "WARM_INPROC":
                    done.add((int(r["tier_rows"]), r["engine"], r["spec"], int(r["rep"])))

    print(f"=== [REV-5 STEP 2B-1] Local 20,000,000-Row Resource-Vector Anchor (5 Engines x 11 Specs, N={n_warm}) ===", flush=True)
    sub, sdir, ev_j, ev_p, gt = W.ensure_tier_files(LAKE_DIR, tier_rows)

    try:
        for eng in W.ENG_ORDER:
            eng_specs = [sp for sp in specs if not all((tier_rows, eng, sp, r_i) in done for r_i in range(1, n_warm + 1))]
            if not eng_specs:
                print(f"  [RESUME SKIP] {eng} @ 20M resource vectors already complete.", flush=True)
                continue
            print(f"\n  --- Booting & Seeding {eng} @ 20,000,000 rows (UNIFORM_65PCT) ---", flush=True)
            W.start_engine(eng, LAKE_DIR, profile="UNIFORM_65PCT")
            pg_con = None
            my_con = None
            try:
                W.seed_active_engine(eng, sub)
                pg_con = psycopg.connect(f"host=127.0.0.1 port=15433 user=postgres password={W.PASS} dbname=finops_bench", autocommit=True) if eng == "PG17" else None
                my_con = W.connect_mysql_host(eng) if eng in ("MYSQL84", "MARIADB123") else None

                for sp in eng_specs:
                    mk = sp.split("_")[0]
                    exp_r, exp_s = int(gt[mk]["rows_out"]), W.dec2(gt[mk]["checksum"])
                    try:
                        W.flush_os_page_cache()
                    except Exception:
                        pass
                    s0 = snap_container_counters()
                    el_c, rc_c, rs_c, dsk_c = W.run_module_persistent(eng, sp, sub, ev_j, ev_p, gt, pg_con, my_con, False)
                    s1 = snap_container_counters()
                    assert rc_c == exp_r and abs(rs_c - exp_s) <= Decimal("0.02"), f"Cold checksum error {eng} {sp}@20M: {rc_c},{rs_c} vs {exp_r},{exp_s}"
                    d_c = diff_snap(s0, s1)
                    W.append_csv(OUT_CSV, {
                        "env": env_tag, "cpu_model": cpu_model, "cache_mode": "COLD_CACHE_WARM_DAEMON",
                        "tier_rows": tier_rows, "engine": eng, "spec": sp, "rep": 0,
                        "elapsed_s": round(el_c, 5), "disk_mib": round(dsk_c, 3),
                        **d_c, "rows_out": rc_c, "checksum": f"{rs_c:.2f}", "utc": W.utc_now(),
                    })

                    for rep in range(1, n_warm + 1):
                        s0 = snap_container_counters()
                        el_w, rc_w, rs_w, dsk_w = W.run_module_persistent(eng, sp, sub, ev_j, ev_p, gt, pg_con, my_con, False)
                        s1 = snap_container_counters()
                        assert rc_w == exp_r and abs(rs_w - exp_s) <= Decimal("0.02"), f"Warm checksum error {eng} {sp}@20M"
                        d_w = diff_snap(s0, s1)
                        W.append_csv(OUT_CSV, {
                            "env": env_tag, "cpu_model": cpu_model, "cache_mode": "WARM_INPROC",
                            "tier_rows": tier_rows, "engine": eng, "spec": sp, "rep": rep,
                            "elapsed_s": round(el_w, 5), "disk_mib": round(dsk_w, 3),
                            **d_w, "rows_out": rc_w, "checksum": f"{rs_w:.2f}", "utc": W.utc_now(),
                        })
                    print(f"    [LOCAL-20M-RV | {eng:<10} | {sp:<8}] Warm={el_w:7.3f}s | CPU={d_w['cpu_total_s']:6.2f}s | R={d_w['eff_r_mib']:7.1f}M | W={d_w['eff_w_mib']:7.1f}M | Mem={d_w['mem_mib']:6.0f}M", flush=True)

                    for _dt in ("m1_out", "m3_raw_stage", "m3_out", "m4_clean", "m4_quar", "m5_out", "m6_out", "m7_tbl"):
                        try:
                            if eng == "PG17" and pg_con: pg_con.execute(f"DROP TABLE IF EXISTS {_dt};")
                            elif eng in ("MYSQL84", "MARIADB123") and my_con:
                                with my_con.cursor() as _c: _c.execute(f"DROP TABLE IF EXISTS {_dt}")
                            elif eng == "CLICKHOUSE": W.ch_http(f"DROP TABLE IF EXISTS finops_bench.{_dt}")
                            elif eng == "DUCKDB": W.duck_rpc({"op": "sql_exec", "stmts": [f"DROP TABLE IF EXISTS {_dt};"], "fetch_sql": ""})
                        except Exception:
                            pass
            finally:
                if pg_con: pg_con.close()
                if my_con: my_con.close()
                W.teardown_active_engine()
            W.write_sha256_sidecar(OUT_CSV)
    finally:
        shutil.rmtree(LAKE_DIR, ignore_errors=True)

    sha_txt = Path(str(OUT_CSV) + ".sha256").read_text("utf-8").strip()
    print(f"\n=== [STEP 2B-1 COMPLETE] {sha_txt} ===", flush=True)

if __name__ == "__main__":
    main()
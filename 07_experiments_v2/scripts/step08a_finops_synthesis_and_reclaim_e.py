import hashlib, json, os, shutil, subprocess
from pathlib import Path
import numpy as np, oracledb, pandas as pd, psycopg, pymysql

V2        = Path(__file__).resolve().parents[2]
V1        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS")
EXP_DIR   = V2 / "07_experiments_v2"
RAW_DIR   = EXP_DIR / "raw_logs"
PROC_DIR  = EXP_DIR / "processed_csv"
SCRIPTS   = EXP_DIR / "scripts"
ULTRA_DIR = V2 / "_local_engines/ultra_e_storage"
CSV_STAGE = ULTRA_DIR / "csv_stage"
PROC_DIR.mkdir(parents=True, exist_ok=True)
CFG       = json.loads((SCRIPTS / "v2_engines_config.json").read_text(encoding="utf-8"))

print("=== [1/3] Auto-Discovering & Auditing All Real V2 + V1 GCP Telemetry CSVs ===", flush=True)
csv_1120_path = None
for cand in sorted(EXP_DIR.rglob("*.csv")):
    if "summary" in cand.name.lower() or "ultrascale" in cand.name.lower():
        continue
    try:
        df_tmp = pd.read_csv(cand)
        if len(df_tmp) == 1120:
            csv_1120_path = cand
            df_1120 = df_tmp
            break
    except Exception:
        pass

if csv_1120_path is None:
    found_list = [f"{p.name} ({p.stat().st_size:,} B)" for p in sorted(RAW_DIR.glob("*.csv"))]
    raise FileNotFoundError(f"Could not find 1120-row CSV. CSVs in raw_logs: {found_list}")

csv_300_path = RAW_DIR / "telemetry_v2_ultrascale_4engines.csv"
df_300 = pd.read_csv(csv_300_path)
assert len(df_300) == 300, f"Expected 300 ultra-scale rows, got {len(df_300)}"

sha_1120 = hashlib.sha256(csv_1120_path.read_bytes()).hexdigest()
sha_300  = hashlib.sha256(csv_300_path.read_bytes()).hexdigest()

v1_raw_dir = V1 / "06_experiments_results/raw_logs"
v1_gcp_files = sorted(v1_raw_dir.glob("*gcp*.csv")) if v1_raw_dir.exists() else []
v1_gcp_total = sum(len(pd.read_csv(f)) for f in v1_gcp_files)

print(f"  [OK] V2 Core 1,120-Run CSV  : {csv_1120_path.name} (SHA-256={sha_1120[:16]}...)", flush=True)
print(f"  [OK] V2 Ultra 300-Run CSV   : {csv_300_path.name} (SHA-256={sha_300[:16]}...)", flush=True)
print(f"  [OK] V1 Live GCP CSVs Found : {len(v1_gcp_files)} files ({v1_gcp_total:,} verified cloud runs)", flush=True)

print("\n=== [2/3] Computing 300-Run Ultra-Scale Medians, Pareto Frontier & License Break-Even ===", flush=True)
# GCP n2-standard-8 (8 vCPU, 32 GB RAM) rate card parameters aligned with PLSQL-FINOPS configs
R_VM_HR      = 0.3880   # Base 8-vCPU VM compute ($/hr) for BYOL & Zero-License OSS (PG17, MySQL 8.4, DuckDB 2.0)
R_ORA_LIC_HR = 1.4200   # Oracle EE License-Included effective hourly rate ($/hr) on 8-vCPU instance
R_EGR_MB     = 0.0850 / 1024.0
R_IO_1M      = 0.0050
R_SSD_GB_MO  = 0.1700

grp = df_300.groupby(["tier_rows", "spec", "engine"], as_index=False).agg(
    runs=("elapsed_s", "count"),
    med_elap_s=("elapsed_s", "median"),
    iqr_elap_s=("elapsed_s", lambda x: float(np.percentile(x, 75) - np.percentile(x, 25))),
    med_cpu_s=("cpu_s", "median"),
    med_mem_mb=("mem_mb", "median"),
    med_preads=("phys_reads", "median"),
    med_redo_mb=("redo_mb", "median"),
    med_egress_mb=("egress_mb", "median"),
    med_disk_mb=("disk_mb", "median"),
)

costs_byol, costs_incl, batch100m_incl = [], [], []
for _, r in grp.iterrows():
    scale_m = r["tier_rows"] / 1_000_000.0
    t_hr    = r["med_elap_s"] / 3600.0
    io_c    = (r["med_preads"] / 1_000_000.0) * R_IO_1M
    egr_c   = r["med_egress_mb"] * R_EGR_MB
    c_vm    = (R_VM_HR * t_hr + io_c + egr_c) / scale_m
    c_li    = ((R_ORA_LIC_HR if r["engine"] == "ORACLE" else R_VM_HR) * t_hr + io_c + egr_c) / scale_m
    costs_byol.append(round(c_vm, 6))
    costs_incl.append(round(c_li, 6))
    batch100m_incl.append(round(c_li * 100.0, 4))

grp["gcp_byol_usd_per_1m"]    = costs_byol
grp["gcp_incl_usd_per_1m"]    = costs_incl
grp["gcp_incl_usd_100m_eqv"]  = batch100m_incl

pareto_flags = []
for _, r in grp.iterrows():
    peers = grp[(grp["tier_rows"] == r["tier_rows"]) & (grp["spec"] == r["spec"])]
    dominated = any(
        (p["med_elap_s"] <= r["med_elap_s"] and p["gcp_incl_usd_per_1m"] <= r["gcp_incl_usd_per_1m"]) and
        (p["med_elap_s"] <  r["med_elap_s"] or  p["gcp_incl_usd_per_1m"] <  r["gcp_incl_usd_per_1m"])
        for _, p in peers.iterrows()
    )
    pareto_flags.append(not dominated)
grp["pareto_optimal_incl"] = pareto_flags

out_u_sum = PROC_DIR / "summary_v2_ultrascale_300runs_stats.csv"
grp.to_csv(out_u_sum, index=False)

# Compute 100M-Row Engine Break-Even & Payback Table (Oracle License-Included vs Postgres/MySQL/DuckDB)
sub100 = grp[grp["tier_rows"] == 100_000_000].copy()
be_rows = []
ENG_MIG_USD = 24000.0  # Reference 150-person-hour PL/SQL-to-OSS refactoring budget ($160/hr)
for sp in ["M1_OPT", "M2_OPT", "M3_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]:
    s_df = sub100[sub100["spec"] == sp].set_index("engine")
    if "ORACLE" not in s_df.index:
        continue
    ora_t   = float(s_df.loc["ORACLE", "med_elap_s"])
    ora_c   = float(s_df.loc["ORACLE", "gcp_incl_usd_100m_eqv"])
    for oss in ["POSTGRES", "MYSQL", "DUCKDB"]:
        if oss not in s_df.index:
            continue
        oss_t = float(s_df.loc[oss, "med_elap_s"])
        oss_c = float(s_df.loc[oss, "gcp_incl_usd_100m_eqv"])
        delta_c = ora_c - oss_c
        batches_to_payback = round(ENG_MIG_USD / delta_c, 1) if delta_c > 0 else float("inf")
        tau_lic_ratio = round(oss_t / max(ora_t, 1e-6), 3)  # Oracle wins cost only if R_ORA/R_VM < oss_t/ora_t
        be_rows.append({
            "spec_100m": sp, "oss_engine": oss,
            "oracle_med_s": round(ora_t, 2), "oss_med_s": round(oss_t, 2),
            "speedup_oss_vs_ora": round(ora_t / max(oss_t, 1e-6), 2),
            "oracle_incl_usd_100m": round(ora_c, 4), "oss_usd_100m": round(oss_c, 4),
            "savings_usd_per_100m_batch": round(delta_c, 4),
            "tau_lic_max_multiplier": tau_lic_ratio,
            "payback_100m_batches_at_24k": batches_to_payback,
        })
df_be = pd.DataFrame(be_rows)
out_be = PROC_DIR / "finops_v2_100m_pareto_and_payback.csv"
df_be.to_csv(out_be, index=False)

print("\n  --- 100M-ROW MEDIAN LATENCY (s) & GCP LICENSE-INCLUDED COST ($ / 100M BATCH, *=PARETO) ---")
for sp in ["M1_OPT", "M2_OPT", "M3_OPT", "M5_BASE", "M5_OPT", "M6_OPT", "M7_BASE", "M7_OPT"]:
    s_df = sub100[sub100["spec"] == sp].set_index("engine")
    cols = []
    for eng in ["ORACLE", "POSTGRES", "MYSQL", "DUCKDB"]:
        if eng in s_df.index:
            el = s_df.loc[eng, "med_elap_s"]
            bc = s_df.loc[eng, "gcp_incl_usd_100m_eqv"]
            ps = "*" if s_df.loc[eng, "pareto_optimal_incl"] else " "
            cols.append(f"{eng}={el:7.2f}s (${bc:5.3f}){ps}")
    print(f"    {sp:<8} -> " + " | ".join(cols))

print("\n  --- M5 PARALLEL SCALE CROSSOVER ACROSS TIERS (M5_BASE -> M5_OPT SPEEDUP) ---")
for tr in [10_000_000, 50_000_000, 100_000_000]:
    t_df = grp[(grp["tier_rows"] == tr) & (grp["spec"].isin(["M5_BASE", "M5_OPT"]))].pivot(index="engine", columns="spec", values="med_elap_s")
    pts = [f"{e}={t_df.loc[e,'M5_BASE']/t_df.loc[e,'M5_OPT']:.2f}x ({t_df.loc[e,'M5_BASE']:.1f}s->{t_df.loc[e,'M5_OPT']:.1f}s)" for e in ["ORACLE","POSTGRES","MYSQL","DUCKDB"]]
    print(f"    {tr//1_000_000:>3}M -> " + " | ".join(pts))

print("\n=== [3/3] Reclaiming 100M Scratch Tables & Shrinking Datafiles on Drive E:\\ ===", flush=True)
e_before = shutil.disk_usage("E:\\").free / (1024**3)
if CSV_STAGE.exists():
    for f in CSV_STAGE.glob("ultra_*"):
        f.unlink(missing_ok=True)

# 1) Oracle: Truncate + Shrink BIGFILE V2_ULTRA_TBS & V2_ULTRA_TEMP back to 128M on NTFS
try:
    with oracledb.connect(user="finops_bench_v2", password="FinOps2026_V2", dsn=CFG["oracle_dsn"]) as oc:
        with oc.cursor() as cur:
            for t in ["u_fact", "u_master", "u_m1_tgt", "u_m2_sum", "u_m3_sum", "u_m5_led", "u_m6_out", "u_m7_uncomp", "u_m7_comp"]:
                cur.execute(f"BEGIN EXECUTE IMMEDIATE 'DROP TABLE {t} PURGE'; EXCEPTION WHEN OTHERS THEN NULL; END;")
            cur.execute("PURGE USER_RECYCLEBIN")
    ora_env = os.environ.copy(); ora_env["ORACLE_SID"] = "ITMSU"
    subprocess.run(
        ["sqlplus", "-S", "-L", "/ as sysdba"],
        input=(
            "ALTER SESSION SET \"_ORACLE_SCRIPT\"=TRUE;\n"
            "ALTER TABLESPACE v2_ultra_tbs RESIZE 128M;\n"
            "ALTER TABLESPACE v2_ultra_temp RESIZE 128M;\n"
            "EXIT;\n"
        ),
        text=True, env=ora_env, capture_output=True
    )
except Exception as e:
    print("  [WARN] Oracle shrink notice:", e)

# 2) PostgreSQL: Truncate each scratch table safely
try:
    pg_dsn = f"host=127.0.0.1 port={CFG['pg_ultra_port']} user=postgres dbname={CFG['pg_ultra_db']}"
    with psycopg.connect(pg_dsn, autocommit=True) as pc:
        for t in ["u_fact", "u_m1_tgt", "u_m5_led", "u_m6_out", "u_m7_uncomp", "u_m7_comp"]:
            try: pc.execute(f"TRUNCATE TABLE {t} CASCADE;")
            except Exception: pass
except Exception as e:
    print("  [WARN] Postgres cleanup notice:", e)

# 3) MySQL: Truncate each InnoDB table individually to shrink .ibd files immediately
try:
    with pymysql.connect(host="127.0.0.1", port=CFG["mysql_port"], user="root", password="", database="finops_ultra_v2", autocommit=True) as mc:
        with mc.cursor() as cur:
            for t in ["u_fact", "u_m1_tgt", "u_m3_stg", "u_m5_led", "u_m6_out", "u_m7_uncomp", "u_m7_comp", "u_m5_part_0", "u_m5_part_1", "u_m5_part_2", "u_m5_part_3"]:
                try: cur.execute(f"TRUNCATE TABLE {t}")
                except Exception: pass
except Exception as e:
    print("  [WARN] MySQL cleanup notice:", e)

# 4) DuckDB: Remove scratch ultra database file
duck_u = Path(CFG["duck_ultra_db"])
if duck_u.exists():
    duck_u.unlink(missing_ok=True)

e_after = shutil.disk_usage("E:\\").free / (1024**3)
c_after = shutil.disk_usage("C:\\").free / (1024**3)
print(f"  [OK] Saved {out_u_sum.name} & {out_be.name}")
print(f"  [OK] Reclaimed +{e_after - e_before:.2f} GB on E:\\ -> Free C:\\ = {c_after:.2f} GB | Free E:\\ = {e_after:.2f} GB")
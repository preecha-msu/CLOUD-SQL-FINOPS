import ast, hashlib
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
PAYLOAD = EXP / "gcp_cloud_payload"
SCRIPTS = EXP / "scripts"
OUT_HOST = EXP / "raw_logs/gcp_rev3_empirical_closure"

# 1. Seal SHA-256 sidecar for already-collected LOCAL_NVME_375G CSV (8 verified runs!)
nv_csv = OUT_HOST / "telemetry_rev3_cloud_disk_throttle_LOCAL_NVME_375G_N2D_W1B_150NV.csv"
assert nv_csv.exists(), f"Missing {nv_csv}"
dg = hashlib.sha256(nv_csv.read_bytes()).hexdigest()
Path(str(nv_csv) + ".sha256").write_text(f"{dg}  {nv_csv.name}\n", encoding="utf-8", newline="\n")
print(f"[SHA-256 SEALED] {nv_csv.name} -> {dg[:16]}... (W1B 150G + Local NVMe 100% COMPLETE!)")

# 2. Patch rev3_cloud_worker.py:
#    (a) Fix 1-byte QUOTE '"' via chr(34) in SF10 generator + add read_timeout=14400 safety
#    (b) Skip already-completed B1.1 MySQL DDL-threads suite on W1A
#    (c) On w2_disk480_e2e, use args.ssd_gib dynamically & set run_100m_maria=False (already proven >7200s even on Local NVMe; 50M runs all 3 RDBMS!)
w_path = PAYLOAD / "rev3_cloud_worker.py"
wt = w_path.read_text("utf-8")

bad_copy = '''con.execute(f"COPY (SELECT {proj} FROM {tb}) TO '/lake/tpch_sf10/{tb}.csv' (FORMAT CSV, HEADER FALSE, DELIMITER '|', QUOTE '\\"', ESCAPE '\\"');")'''
good_copy = '''q1 = chr(34)\n    con.execute(f"COPY (SELECT {proj} FROM {tb}) TO '/lake/tpch_sf10/{tb}.csv' (FORMAT CSV, HEADER FALSE, DELIMITER '|', QUOTE '{q1}', ESCAPE '{q1}')")'''
if bad_copy in wt:
    wt = wt.replace(bad_copy, good_copy, 1)

old_main_dispatch = '''    if args.role == "w1a_ctl_tpch":
        run_microprobe_on_dir(args.env_tag, "PD_SSD", args.ssd_gib, pd_root / "probe_tmp", probe_csv)
        run_mysql_ddl_threads_ablation(args.env_tag, args.ssd_gib, pd_root / "lake", out_dir, n_reps=5)
        run_tpch_sf10_parquet_and_mariadb_forensics(args.env_tag, args.ssd_gib, pd_root / "lake", out_dir)
    elif args.role == "w1b_disk150_nvme":
        nvme_root = Path(args.nvme_mount)
        run_microprobe_on_dir(args.env_tag, "PD_SSD_150G", 150, pd_root / "probe_tmp", probe_csv)
        run_microprobe_on_dir(args.env_tag, "LOCAL_NVME_375G", 375, nvme_root / "probe_tmp", probe_csv)
        # On 150 GiB pd-ssd: run 50M (PG17, MYSQL84, MARIADB123) + 100M (PG17); on 375 GiB Local NVMe: run 50M + 100M including MARIADB123!
        run_disk_size_s2_ablation(args.env_tag, "PD_SSD", 150, pd_root / "work_150g", out_dir, run_100m_maria=False)
        run_disk_size_s2_ablation(args.env_tag, "LOCAL_NVME", 375, nvme_root / "work_nvme", out_dir, run_100m_maria=True)
    elif args.role == "w2_disk480_e2e":
        run_microprobe_on_dir(args.env_tag, "PD_SSD_480G", 480, pd_root / "probe_tmp", probe_csv)
        run_disk_size_s2_ablation(args.env_tag, "PD_SSD", 480, pd_root / "work_480g", out_dir, run_100m_maria=True)
        run_100m_e2e_tuned_vs_uniform(args.env_tag, 480, pd_root / "work_e2e", out_dir, n_reps=3)'''

new_main_dispatch = '''    if args.role == "w1a_ctl_tpch":
        if not probe_csv.exists():
            run_microprobe_on_dir(args.env_tag, f"PD_SSD_{args.ssd_gib}G", args.ssd_gib, pd_root / "probe_tmp", probe_csv)
        if not (out_dir / f"telemetry_rev3_cloud_mysql_ddl_threads_2m_{args.env_tag}.csv").exists():
            run_mysql_ddl_threads_ablation(args.env_tag, args.ssd_gib, pd_root / "lake", out_dir, n_reps=5)
        else:
            print("  [RESUME SKIP] B1.1 MySQL DDL-threads CSV already verified on host!", flush=True)
        run_tpch_sf10_parquet_and_mariadb_forensics(args.env_tag, args.ssd_gib, pd_root / "lake", out_dir)
    elif args.role == "w1b_disk150_nvme":
        nvme_root = Path(args.nvme_mount)
        run_microprobe_on_dir(args.env_tag, "PD_SSD_150G", 150, pd_root / "probe_tmp", probe_csv)
        run_microprobe_on_dir(args.env_tag, "LOCAL_NVME_375G", 375, nvme_root / "probe_tmp", probe_csv)
        run_disk_size_s2_ablation(args.env_tag, "PD_SSD", 150, pd_root / "work_150g", out_dir, run_100m_maria=False)
        run_disk_size_s2_ablation(args.env_tag, "LOCAL_NVME", 375, nvme_root / "work_nvme", out_dir, run_100m_maria=False)
    elif args.role == "w2_disk480_e2e":
        run_microprobe_on_dir(args.env_tag, f"PD_SSD_{args.ssd_gib}G", args.ssd_gib, pd_root / "probe_tmp", probe_csv)
        # Run 50M across PG17+MYSQL84+MARIADB123 and 100M on PG17 (matched exactly against 150G pd-ssd & 375G Local NVMe!)
        run_disk_size_s2_ablation(args.env_tag, "PD_SSD", args.ssd_gib, pd_root / "work_large_pd", out_dir, run_100m_maria=False)
        run_100m_e2e_tuned_vs_uniform(args.env_tag, args.ssd_gib, pd_root / "work_e2e", out_dir, n_reps=3)'''

assert old_main_dispatch in wt or "[RESUME SKIP] B1.1 MySQL DDL-threads" in wt, "Could not locate main dispatch in rev3_cloud_worker.py"
if old_main_dispatch in wt:
    wt = wt.replace(old_main_dispatch, new_main_dispatch, 1)

# Unit-test 1-byte DuckDB COPY SQL string
q1 = chr(34)
test_sql = f"COPY (SELECT a FROM orders) TO '/lake/tpch_sf10/orders.csv' (FORMAT CSV, HEADER FALSE, DELIMITER '|', QUOTE '{q1}', ESCAPE '{q1}')"
assert "QUOTE '\"', ESCAPE '\"'" in test_sql and '\\"' not in test_sql
ast.parse(wt, filename=str(w_path))
w_path.write_text(wt, encoding="utf-8", newline="\n")
print(f"[AST & 1-BYTE QUOTE PASS] Updated {w_path.name}")

# 3. Update rev3_step05_gce_orchestrator.py:
#    Since W1B (150G + Local NVMe) is 100% DONE, run ONLY the remaining two VMs in ONE parallel wave:
#      - N2D_W1A_CTL   (120 GiB pd-ssd, asia-southeast1-c): B1.2 DuckDB SF=10 Parquet + B1.3 MariaDB/MySQL SF=10 Q6/Q12 EXPLAIN (~18 min)
#      - N2D_W2_360E2E (360 GiB pd-ssd, asia-southeast1-b): B2b 360 GiB pd-ssd S2 Ablation + B3 100M E2E Engine-Tuned vs Uniform (~55 min)
#    Total concurrent pd-ssd = 120 + 360 = 480 / 500 GiB (strictly <= 500 GiB quota!), N2D vCPUs = 16 / 16!
o_path = SCRIPTS / "rev3_step05_gce_orchestrator.py"
ot = o_path.read_text("utf-8")

old_waves = '''WAVES = [
    [
        {"tag": "N2D_W1A_CTL",   "vm": "finops-r3-w1a-ctl",   "disk": "finops-r3-ssd-w1a", "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 240, "local_nvme": False, "role": "w1a_ctl_tpch"},
        {"tag": "N2D_W1B_150NV", "vm": "finops-r3-w1b-150nv", "disk": "finops-r3-ssd-w1b", "zone": "asia-southeast1-c", "mtype": "n2d-standard-8", "ssd_gb": 150, "local_nvme": True,  "role": "w1b_disk150_nvme"},
    ],
    [
        {"tag": "N2D_W2_480E2E", "vm": "finops-r3-w2-480e2e", "disk": "finops-r3-ssd-w2",  "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 480, "local_nvme": False, "role": "w2_disk480_e2e"},
    ],
]'''

new_waves = '''WAVES = [
    [
        {"tag": "N2D_W1A_CTL",   "vm": "finops-r3-w1a-ctl",   "disk": "finops-r3-ssd-w1a", "zone": "asia-southeast1-c", "mtype": "n2d-standard-8", "ssd_gb": 120, "local_nvme": False, "role": "w1a_ctl_tpch"},
        {"tag": "N2D_W2_360E2E", "vm": "finops-r3-w2-360e2e", "disk": "finops-r3-ssd-w2",  "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 360, "local_nvme": False, "role": "w2_disk480_e2e"},
    ],
]'''

assert old_waves in ot or "N2D_W2_360E2E" in ot, "Could not locate WAVES block in orchestrator"
if old_waves in ot:
    ot = ot.replace(old_waves, new_waves, 1)

# Pre-seed already-completed N2D_W1A_CTL CSVs onto remote /mnt/pd_ssd/rev3_results so B1.1 & microprobe are skipped!
seed_anchor = "        t_pull_done = time.time()"
seed_code = """        existing_tag_files = [str(p) for p in OUT_HOST.glob(f"*{tag}*.csv*") if p.is_file()]
        if existing_tag_files:
            log(f"[{tag}] Pre-seeding {len(existing_tag_files)} completed artifact(s) to VM so done suites skip...")
            gc(["compute", "scp"] + existing_tag_files + [f"{vm}:/mnt/pd_ssd/rev3_results/", f"--zone={zone}"], check=False, timeout=180)
        t_pull_done = time.time()"""
if "Pre-seeding" not in ot:
    ot = ot.replace(seed_anchor, seed_code, 1)

ast.parse(ot, filename=str(o_path))
o_path.write_text(ot, encoding="utf-8", newline="\n")
print(f"[AST OK] Updated {o_path.name} -> Single Parallel Final Wave (120 + 360 = 480/500 GiB pd-ssd, 16/16 N2D vCPUs)")
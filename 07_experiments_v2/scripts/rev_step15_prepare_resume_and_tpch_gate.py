#!/usr/bin/env python3
"""
Step 15:
1. Guards ground_truth JSON schemas in finops_unified_warm_benchmark_worker.py, adds GCS Parquet
   to heavy_100m_fix (for 2-zone GCS coverage), and adds `--mode selftest_tpch`.
2. Upgrades rev_step5b_gce_multi_instance_orchestrator.py:
   - Skips already-completed E2_ZB_1 (150/150 rows + hardware manifest on disk).
   - Archives partial 23-row N2D_ZB_2 CSV so N2D_ZB_2 runs a clean 150-row session.
   - Pre-uploads existing CSVs to each VM before starting `bench` so completed suites resume instantly.
   - Allocates 150+160+120+60 = 490 GB pd-ssd in Wave 1 (<=500 GB quota) and isolates per-VM errors.
"""
import ast, shutil
from pathlib import Path

V2   = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
WK   = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
ORCH = V2 / "07_experiments_v2/scripts/rev_step5b_gce_multi_instance_orchestrator.py"
P4   = V2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"

# 1. Archive partial 23-row N2D_ZB_2 file so N2D_ZB_2 produces an exact 150-row N=10 dataset
zb2_csv = P4 / "telemetry_rev_cloud_clickbench10m_n10_N2D_ZB_2.csv"
if zb2_csv.exists():
    arch_dir = V2 / "_local_archive/phase4_partial_runs"
    arch_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(zb2_csv), str(arch_dir / zb2_csv.name))
    zb2_sha = zb2_csv.with_suffix(".csv.sha256")
    if zb2_sha.exists():
        shutil.move(str(zb2_sha), str(arch_dir / zb2_sha.name))
    print("[ARCHIVE] Moved partial 23-row N2D_ZB_2 CSV to _local_archive/phase4_partial_runs/")

# Also archive any leftover partial 5-row 20M E2/N2 CSVs flagged in Phase 1.1 if present
for p_old in sorted((V2 / "07_experiments_v2/raw_logs").rglob("*20m*")):
    if p_old.is_file() and p_old.suffix == ".csv":
        lines = p_old.read_text("utf-8", errors="replace").splitlines()
        if 1 < len(lines) <= 7 and ("E2" in p_old.name or "N2_" in p_old.name):
            arch_dir = V2 / "_local_archive/phaseC_partial_20m"
            arch_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p_old), str(arch_dir / p_old.name))
            print(f"[ARCHIVE] Moved partial 20M file {p_old.name} to _local_archive/phaseC_partial_20m/")

# 2. Harden Worker ground-truth checks, add 2-zone GCS Parquet on heavy_100m_fix, & add selftest_tpch
w_src = WK.read_text("utf-8")

old_tpch_chk = '    if gt_p.exists() and all((tdir / f"{t}.tbl").exists() and (tdir / f"{t}.tbl").stat().st_size > 0 for t in req_tbls):\n        return json.loads(gt_p.read_text("utf-8"))'
new_tpch_chk = '''    if gt_p.exists() and all((tdir / f"{t}.tbl").exists() and (tdir / f"{t}.tbl").stat().st_size > 0 for t in req_tbls):
        _gt = json.loads(gt_p.read_text("utf-8"))
        if "table_counts" in _gt and all(q in _gt and "checksum" in _gt[q] for q in ("TPCH_Q1", "TPCH_Q3", "TPCH_Q5", "TPCH_Q6", "TPCH_Q12", "TPCH_RF1")):
            return _gt'''
if old_tpch_chk in w_src:
    w_src = w_src.replace(old_tpch_chk, new_tpch_chk, 1)

# Add GCS Parquet benchmark to heavy_100m_fix (zone-c) for two-zone GCS Parquet coverage
old_heavy = '        if args.cloud_role == "heavy_100m_fix":\n            run_scalable_full_ddl_m4_ablation(tag, cpu_mod, lake_root, m4_csv, nrows=10_000_000, chunk_sz=100_000)'
new_heavy = '''        if args.cloud_role == "heavy_100m_fix":
            if args.gcs_bucket:
                run_gcs_parquet_retention_and_scan_suite(tag, args.zone, cpu_mod, lake_root, gcs_csv, args.gcs_bucket)
                for fn in ("fact_tx.csv", "dirty_src.csv", "events.jsonl", "events.parquet"):
                    (lake_root / "scale_10000000" / fn).unlink(missing_ok=True)
            run_scalable_full_ddl_m4_ablation(tag, cpu_mod, lake_root, m4_csv, nrows=10_000_000, chunk_sz=100_000)'''
if "if args.cloud_role == \"heavy_100m_fix\":\n            if args.gcs_bucket:" not in w_src and old_heavy in w_src:
    w_src = w_src.replace(old_heavy, new_heavy, 1)

# Add resume guard inside run_tuned_mariadb_100m_e2e_fix
old_ma_loop = "    for rep in (1, 2):"
new_ma_loop = """    if out_csv.exists() and sum(1 for _ in csv.DictReader(out_csv.open("r", encoding="utf-8"))) >= 2:
        print(f"  [RESUME SKIP] Tuned MariaDB 100M E2E already has >=2 reps in {out_csv.name}.", flush=True)
        shutil.rmtree(e2e_dir, ignore_errors=True)
        return
    for rep in (1, 2):"""
if "[RESUME SKIP] Tuned MariaDB 100M E2E" not in w_src and old_ma_loop in w_src:
    w_src = w_src.replace(old_ma_loop, new_ma_loop, 1)

# Add --mode selftest_tpch (runs 1 warm rep of TPC-H-derived SF=1 across all 5 engines to verify checksums)
w_src = w_src.replace(
    'choices=["selftest", "selftest_ext", "selftest_gates", "local_all", "cloud_vm"]',
    'choices=["selftest", "selftest_ext", "selftest_gates", "selftest_tpch", "local_all", "cloud_vm"]'
)
tpch_gate_code = '''    if args.mode == "selftest_tpch":
        tp_csv = out_dir / "_selftest_tpch_sf1.csv"
        tp_csv.unlink(missing_ok=True)
        run_warm_tpch_sf1_suite("LOC_TPCH_GATE", cpu_mod, lake_root, tp_csv, n_warm_reps=1)
        tp_csv.unlink(missing_ok=True)
        tp_csv.with_suffix(".csv.sha256").unlink(missing_ok=True)
        print("[SELFTEST_TPCH PASSED] All 5 engines verified exact TPC-H-derived SF=1 checksums!", flush=True)
        return

'''
if 'args.mode == "selftest_tpch"' not in w_src:
    w_src = w_src.replace('    if args.mode == "selftest_ext":', tpch_gate_code + '    if args.mode == "selftest_ext":', 1)

ast.parse(w_src, filename=str(WK))
WK.write_text(w_src, encoding="utf-8", newline="\n")
print("[WORKER UPDATED & AST OK]")

# 3. Upgrade GCE Orchestrator for smart resume, optimal pd-ssd sizing, and fault isolation
o_src = ORCH.read_text("utf-8")

old_fleet = """FLEET = [
    # Wave-1 immediate slots (130+150+80+60+60 = 480 GB <= 500 GB pd-ssd; N2D=16/16; N2=8/200; E2=16/24; IPs=5/8)
    {"tag": "N2D_ZB_1", "vm": "finops-rev-n2d-zb-1", "disk": "finops-rev-ssd-n2d-zb-1", "fam": "n2d", "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 130, "role": "full_calib",     "vm_hr": 0.38536},
    {"tag": "N2D_ZC_1", "vm": "finops-rev-n2d-zc-1", "disk": "finops-rev-ssd-n2d-zc-1", "fam": "n2d", "zone": "asia-southeast1-c", "mtype": "n2d-standard-8", "ssd_gb": 150, "role": "heavy_100m_fix", "vm_hr": 0.38536},
    {"tag": "N2_ZB_1",  "vm": "finops-rev-n2-zb-1",  "disk": "finops-rev-ssd-n2-zb-1",  "fam": "n2",  "zone": "asia-southeast1-b", "mtype": "n2-standard-8",  "ssd_gb": 80,  "role": "n2_calib",       "vm_hr": 0.44264},
    {"tag": "E2_ZB_1",  "vm": "finops-rev-e2-zb-1",  "disk": "finops-rev-ssd-e2-zb-1",  "fam": "e2",  "zone": "asia-southeast1-b", "mtype": "e2-standard-8",  "ssd_gb": 60,  "role": "cb_multi",       "vm_hr": 0.30242},
    {"tag": "E2_ZC_1",  "vm": "finops-rev-e2-zc-1",  "disk": "finops-rev-ssd-e2-zc-1",  "fam": "e2",  "zone": "asia-southeast1-c", "mtype": "e2-standard-8",  "ssd_gb": 60,  "role": "cb_multi",       "vm_hr": 0.30242},
    # Wave-2 auto-queued slots (enter automatically as soon as fast cb_multi / N2D slots release quota)
    {"tag": "N2_ZC_1",  "vm": "finops-rev-n2-zc-1",  "disk": "finops-rev-ssd-n2-zc-1",  "fam": "n2",  "zone": "asia-southeast1-c", "mtype": "n2-standard-8",  "ssd_gb": 60,  "role": "cb_multi",       "vm_hr": 0.44264},
    {"tag": "N2D_ZB_2", "vm": "finops-rev-n2d-zb-2", "disk": "finops-rev-ssd-n2d-zb-2", "fam": "n2d", "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 60,  "role": "cb_multi",       "vm_hr": 0.38536},
]"""

new_fleet = """FLEET = [
    # Wave-1 immediate slots: E2_ZB_1 already 100% completed (150/150 rows + manifest on disk), freeing quota for 150+160+120+60 = 490 GB <= 500 GB pd-ssd!
    {"tag": "N2D_ZB_1", "vm": "finops-rev-n2d-zb-1", "disk": "finops-rev-ssd-n2d-zb-1", "fam": "n2d", "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 150, "role": "full_calib",     "vm_hr": 0.38536},
    {"tag": "N2D_ZC_1", "vm": "finops-rev-n2d-zc-1", "disk": "finops-rev-ssd-n2d-zc-1", "fam": "n2d", "zone": "asia-southeast1-c", "mtype": "n2d-standard-8", "ssd_gb": 160, "role": "heavy_100m_fix", "vm_hr": 0.38536},
    {"tag": "N2_ZB_1",  "vm": "finops-rev-n2-zb-1",  "disk": "finops-rev-ssd-n2-zb-1",  "fam": "n2",  "zone": "asia-southeast1-b", "mtype": "n2-standard-8",  "ssd_gb": 120, "role": "n2_calib",       "vm_hr": 0.44264},
    {"tag": "E2_ZC_1",  "vm": "finops-rev-e2-zc-1",  "disk": "finops-rev-ssd-e2-zc-1",  "fam": "e2",  "zone": "asia-southeast1-c", "mtype": "e2-standard-8",  "ssd_gb": 60,  "role": "cb_multi",       "vm_hr": 0.30242},
    # Wave-2 auto-queued slots (enter automatically as soon as E2_ZC_1 / N2D release pd-ssd & N2D vCPU quota)
    {"tag": "N2_ZC_1",  "vm": "finops-rev-n2-zc-1",  "disk": "finops-rev-ssd-n2-zc-1",  "fam": "n2",  "zone": "asia-southeast1-c", "mtype": "n2-standard-8",  "ssd_gb": 60,  "role": "cb_multi",       "vm_hr": 0.44264},
    {"tag": "N2D_ZB_2", "vm": "finops-rev-n2d-zb-2", "disk": "finops-rev-ssd-n2d-zb-2", "fam": "n2d", "zone": "asia-southeast1-b", "mtype": "n2d-standard-8", "ssd_gb": 60,  "role": "cb_multi",       "vm_hr": 0.38536},
]"""
if old_fleet in o_src:
    o_src = o_src.replace(old_fleet, new_fleet, 1)

o_src = o_src.replace("w1_ssd = sum(f[\"ssd_gb\"] for f in FLEET[:5])", "w1_ssd = sum(f[\"ssd_gb\"] for f in FLEET[:4])")

# Upload any pre-existing CSVs for `tag` to /tmp/finops_gce_results/ right after boot so Worker resumes seamlessly
boot_anchor = '        run_detached_on_vm(spec, "boot", boot_sh)\n'
resume_upload = '''        run_detached_on_vm(spec, "boot", boot_sh)
        existing_csvs = sorted(OUT_LOCAL.glob(f"telemetry_rev_cloud_*_{tag}.csv"))
        for e_csv in existing_csvs:
            log(f"[{tag}] Uploading existing {e_csv.name} ({e_csv.stat().st_size:,} B) for seamless resume...")
            gc(["compute", "scp", str(e_csv), f"{vm}:/tmp/finops_gce_results/{e_csv.name}", f"--zone={zone}"])
        ssh_vm(vm, zone, "sudo chmod -R 777 /tmp/finops_gce_results", check=False)
'''
if "Uploading existing" not in o_src and boot_anchor in o_src:
    o_src = o_src.replace(boot_anchor, resume_upload, 1)

# Fault-isolate pool futures so all VMs run to completion even if one logs an error
old_pool = """    with concurrent.futures.ThreadPoolExecutor(max_workers=7) as pool:
        futs = [pool.submit(execute_single_vm, sp) for sp in FLEET]
        for fu in concurrent.futures.as_completed(futs):
            fu.result()"""
new_pool = """    vm_errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        fut_map = {pool.submit(execute_single_vm, sp): sp["tag"] for sp in FLEET}
        for fu in concurrent.futures.as_completed(fut_map):
            vt = fut_map[fu]
            try:
                fu.result()
            except Exception as exc:
                log(f"[{vt}] ERROR RECORDED (other VMs continue unaffected): {exc}")
                vm_errors.append((vt, str(exc)))
    if vm_errors:
        log(f"[WARNING] Completed fleet with {len(vm_errors)} VM error(s): {vm_errors}")"""
if old_pool in o_src:
    o_src = o_src.replace(old_pool, new_pool, 1)

ast.parse(o_src, filename=str(ORCH))
ORCH.write_text(o_src, encoding="utf-8", newline="\n")
print("[ORCHESTRATOR UPDATED & AST OK]")
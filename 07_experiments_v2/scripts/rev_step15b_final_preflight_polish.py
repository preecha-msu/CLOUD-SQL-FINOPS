#!/usr/bin/env python3
"""Final pre-launch polish: MariaDB 100M E2E session sql_mode parity, 50M 3-run (1 cold + 2 warm) cadence, and 45s SSH poll interval."""
import ast
from pathlib import Path

V2   = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
WK   = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"
ORCH = V2 / "07_experiments_v2/scripts/rev_step5b_gce_multi_instance_orchestrator.py"

w_src = WK.read_text("utf-8")
w_src = w_src.replace(
    'inp="SET SESSION innodb_sort_buffer_size=67108864; SET SESSION sort_buffer_size=67108864; "',
    'inp="SET SESSION sql_mode=\'STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION\'; SET SESSION innodb_sort_buffer_size=67108864; SET SESSION sort_buffer_size=67108864; "'
)
w_src = w_src.replace(
    'run_warm_tier_suite("LOC_WARM", cpu_mod, lake_root, warm_csv, 50_000_000, ms_50m,\n                            n_warm_reps=3, cleanup_csv_after=True)',
    'run_warm_tier_suite("LOC_WARM", cpu_mod, lake_root, warm_csv, 50_000_000, ms_50m,\n                            n_warm_reps=2, cleanup_csv_after=True)'
)
w_src = w_src.replace(
    'run_warm_tier_suite(tag, cpu_mod, lake_root, warm_csv, 50_000_000, ms_50m, n_warm_reps=3, cleanup_csv_after=True)',
    'run_warm_tier_suite(tag, cpu_mod, lake_root, warm_csv, 50_000_000, ms_50m, n_warm_reps=2, cleanup_csv_after=True)'
)
ast.parse(w_src, filename=str(WK))
WK.write_text(w_src, encoding="utf-8", newline="\n")

o_src = ORCH.read_text("utf-8")
o_src = o_src.replace("time.sleep(25)", "time.sleep(45)")
ast.parse(o_src, filename=str(ORCH))
ORCH.write_text(o_src, encoding="utf-8", newline="\n")
print("[PRE-LAUNCH POLISH & AST VERIFIED] Ready to launch Phase 3 (Local) & Phase 4 (GCE + GCS)!")
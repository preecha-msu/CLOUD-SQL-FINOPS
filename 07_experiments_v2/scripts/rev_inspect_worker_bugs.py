#!/usr/bin/env python3
"""Read-only inspection of synced worker logs and M3/M4/main blocks in finops_unified_warm_benchmark_worker.py."""
import ast
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
P4 = V2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"
WK = V2 / "07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py"

print("=== [1] NON-CSV FILES / LOGS IN gcp_rev_phase4_multivm_warm ===")
for p in sorted(P4.iterdir()):
    if p.suffix.lower() not in (".csv", ".sha256"):
        print(f"  {p.name:<48} | {p.stat().st_size:>9,} B")
        if p.suffix.lower() in (".log", ".txt", ".err"):
            lines = p.read_text("utf-8", errors="replace").splitlines()
            print("    --- tail (last 25 lines) ---")
            for ln in lines[-25:]:
                print("   ", ln[:130])

print("\n=== [2] INSPECTING finops_unified_warm_benchmark_worker.py KEY FUNCTIONS ===")
src = WK.read_text("utf-8", errors="replace")
lines = src.splitlines()
tree = ast.parse(src, filename=str(WK))

TARGETS = {
    "seed_active_engine",
    "run_module_persistent",
    "run_scalable_full_ddl_m4_ablation",
    "run_gcs_parquet_retention_and_scan_suite",
    "main",
}
for node in tree.body:
    if isinstance(node, ast.FunctionDef) and node.name in TARGETS:
        print(f"\n--- Function {node.name} (L{node.lineno}..L{node.end_lineno}) ---")
        for i in range(node.lineno - 1, node.end_lineno):
            print(f"L{i+1:04d}: {lines[i]}")
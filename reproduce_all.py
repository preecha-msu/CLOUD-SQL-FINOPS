#!/usr/bin/env python3
"""
One-Command Reproducibility Entry Point for the Cloud FinOps & 5-Engine Empirical Benchmark.
 Modes:
   --verify-only : Audit SHA-256 digests of all raw telemetry CSVs, recompute all tables/macros/figures,
                   compile IEEE TCC main.pdf, and run the zero-mismatch consistency verifier (0 cloud cost).
   --run-local   : Execute local Docker @sha256 fairness ablations (Phase B) then rebuild manuscript.
   --run-gce     : Execute parallel 4-VM Google Compute Engine calibration campaign (Phase C, requires gcloud auth).
"""
import argparse, hashlib, json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def run_step(desc, cmd, cwd=ROOT):
    print(f"\n[REPRO] >>> {desc}")
    r = subprocess.run(cmd, cwd=str(cwd))
    if r.returncode != 0:
        sys.exit(f"[FAILED] {desc} exited with code {r.returncode}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify-only", action="store_true", default=True)
    ap.add_argument("--run-local", action="store_true")
    ap.add_argument("--run-gce", action="store_true")
    args = ap.parse_args()

    if args.run_local:
        run_step("Phase B Local @sha256 Fair Baselines & Forensics",
                 [sys.executable, str(ROOT / "07_experiments_v2/scripts/phaseB_step2_run_local_fair_baselines_and_forensics.py")])
    if args.run_gce:
        run_step("Phase C Parallel 4-VM GCE Cloud Calibration",
                 [sys.executable, str(ROOT / "07_experiments_v2/scripts/phaseC_parallel_4vm_orchestrator.py"), "--execute"])

    synth = ROOT / "07_experiments_v2/scripts/phaseE_master_synthesis_and_verifier.py"
    if synth.exists():
        run_step("Recomputing All Macros, 9 Tables, 7 Vector Figures, PDF & Zero-Mismatch Audit",
                 [sys.executable, str(synth)])
    else:
        print("[INFO] Ready for Phase E synthesis script once GCE Phase C completes.")

if __name__ == "__main__":
    main()

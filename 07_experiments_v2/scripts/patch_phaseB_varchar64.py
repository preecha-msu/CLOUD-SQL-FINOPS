from pathlib import Path

p = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2\07_experiments_v2\scripts\phaseB_step2_run_local_fair_baselines_and_forensics.py")
s = p.read_text(encoding="utf-8")

# 1. Fix PG17 base_seed column width from VARCHAR(32) to VARCHAR(64) to fit 64-char SHA-256 hex digest
s = s.replace(
    "national_id VARCHAR(32), email VARCHAR(64)",
    "national_id VARCHAR(64), email VARCHAR(64)"
)

# 2. Skip dataset regeneration if m4_2m.csv and m1_50k.csv already exist from Step 1
old_gen = 'sh(["docker", "run", "--rm", "-v", f"{STAGE}:/mnt/stage", IMGS["DUCKDB"], "python3", "-c", gen_py])'
new_gen = 'if not (STAGE / "m4_2m.csv").exists() or not (STAGE / "m1_50k.csv").exists():\n    ' + old_gen + '\nelse:\n    print("  [CACHED] Reusing existing m1_50k.csv and m4_2m.csv in phaseB_scratch_tmp")'
if "Reusing existing m1_50k.csv" not in s:
    assert old_gen in s, "Dataset generation call not found"
    s = s.replace(old_gen, new_gen)

compile(s, str(p), "exec")
p.write_text(s, encoding="utf-8")
print("[PATCHED OK] PG17 national_id widened to VARCHAR(64) and syntax verified.")
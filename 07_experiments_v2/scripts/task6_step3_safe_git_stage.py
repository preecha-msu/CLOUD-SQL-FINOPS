import subprocess
from pathlib import Path

V2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")

# 1. Stage .gitignore and manuscript directory cleanly (respecting .gitignore for .aux/.log)
for base_p in [".gitignore", "08_analysis_and_manuscript_v2"]:
    subprocess.run(["git", "add", base_p], cwd=str(V2), check=True)

# 2. Explicitly stage verified small scripts, GCE payload, and telemetry CSV/JSON artifacts (< 10 MB each)
explicit_dirs = [
    (V2 / "07_experiments_v2/gcp_cloud_payload", {".py", ".sh", ".md"}),
    (V2 / "07_experiments_v2/raw_logs/gcp_live_3tier_and_100m_5engines", {".csv", ".json"}),
    (V2 / "07_experiments_v2/raw_logs_5engines_oss", {".csv", ".json"}),
    (V2 / "07_experiments_v2/scripts", {".py"}),
]

forced_count = 0
for folder, exts in explicit_dirs:
    if not folder.exists():
        continue
    for fp in sorted(folder.glob("*")):
        if fp.is_file() and fp.suffix.lower() in exts and fp.stat().st_size <= 10 * 1048576:
            rel = fp.relative_to(V2).as_posix()
            subprocess.run(["git", "add", "-f", rel], cwd=str(V2), check=True)
            forced_count += 1

# 3. Audit all staged files to verify sizes and count
staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=str(V2), capture_output=True, text=True).stdout.splitlines()
max_sz = 0
oversized = []
for sp in staged:
    fp = V2 / sp
    if fp.exists() and fp.is_file():
        sz = fp.stat().st_size
        max_sz = max(max_sz, sz)
        if sz > 25 * 1048576:
            oversized.append((sp, sz))

assert not oversized, f"Oversized files detected (>25 MB): {oversized}"
print(f"[GIT STAGE READY] Total staged files = {len(staged)} (explicitly added artifacts = {forced_count}, largest file = {max_sz/1024:.1f} KiB)")
for sp in staged:
    print("  +", sp)
import hashlib, json, os, subprocess, time
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
OUT_DIR = EXP / "raw_logs/gcp_rev5_empirical_closure"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Discover exact pinned images & helper scripts already used in the project so 100% parity is preserved
print("=== [PREFLIGHT] Checking existing Docker images & container configs ===")
imgs = subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}} {{.ID}}"], capture_output=True, text=True, check=True).stdout
print(imgs[:1200])

# Locate exact image constants from project scripts
img_map = {}
for sc in sorted((EXP / "scripts").glob("*.py")):
    st = sc.read_text(encoding="utf-8", errors="replace")
    for eng_key, pat in [
        ("PG17", r'postgres[^\s"\']*@sha256:[0-9a-f]{64}|postgres:17[^\s"\']*'),
        ("MYSQL84", r'mysql[^\s"\']*@sha256:[0-9a-f]{64}|mysql:8\.4[^\s"\']*'),
        ("MARIADB123", r'mariadb[^\s"\']*@sha256:[0-9a-f]{64}|mariadb:1[12][^\s"\']*'),
    ]:
        if eng_key not in img_map:
            m = re.search(pat, st) if "re" in globals() else None
import re
for sc in sorted((EXP / "scripts").glob("*rev3*")) + sorted((EXP / "scripts").glob("*rev2*")) + sorted((EXP / "scripts").glob("*phase*")):
    st = sc.read_text(encoding="utf-8", errors="replace")
    for eng_key, pat in [
        ("PG17", r'postgres(?:ql)?[^\s"\',]*@sha256:[0-9a-f]{64}'),
        ("MYSQL84", r'mysql[^\s"\',]*@sha256:[0-9a-f]{64}'),
        ("MARIADB123", r'mariadb[^\s"\',]*@sha256:[0-9a-f]{64}'),
    ]:
        if eng_key not in img_map:
            m = re.search(pat, st)
            if m:
                img_map[eng_key] = m.group(0)

print("  [PINNED @sha256 IMAGES]:", json.dumps(img_map, indent=2))
assert len(img_map) == 3, f"Could not resolve all 3 RDBMS @sha256 digests: {img_map}"

# Inspect exact S2 SQL definition used in rev3_build_worker_and_orchestrator.py so schema & SHA2 expression match 100%
w_txt = (EXP / "scripts/rev3_build_worker_and_orchestrator.py").read_text(encoding="utf-8", errors="replace")
print("\n=== [SCHEMA & S2 SQL PARITY CHECK FROM rev3_build_worker_and_orchestrator.py] ===")
for idx, ln in enumerate(w_txt.splitlines(), 1):
    if any(k in ln for k in ("dirty_tx", "clean_tx", "SHA2", "sha256", "ADD PRIMARY KEY", "idx_clean_acct")) and idx > 310:
        print(f"  L{idx:03d}: {ln.strip()[:135]}")
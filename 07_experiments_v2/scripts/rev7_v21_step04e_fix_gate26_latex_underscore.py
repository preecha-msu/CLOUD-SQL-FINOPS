import datetime, hashlib, json, subprocess, sys
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
SUB_DIR = V2 / "IEEE_TCC_JOURNAL_SUBMISSION"
OUT7 = V2 / "07_experiments_v2/synthesis_rev7_v21"
rep_p = V2 / "reproduce_all.py"

def sha256_file(fp: Path) -> str:
    return hashlib.sha256(fp.read_bytes()).hexdigest()

txt = rep_p.read_text("utf-8")
old_cond = 'n_act == 82 and r_act == 11833 and n_arc == 2 and r_arc == 5 and "_archived_partial_runs" in main_tex,'
new_cond = 'n_act == 82 and r_act == 11833 and n_arc == 2 and r_arc == 5 and (r"\\_archived\\_partial\\_runs" in main_tex or "_archived_partial_runs" in main_tex),'

assert old_cond in txt, "Gate 26 condition string not found in reproduce_all.py!"
txt = txt.replace(old_cond, new_cond, 1)
rep_p.write_text(txt, encoding="utf-8", newline="\n")
print("[OK] Fixed LaTeX escaped-underscore check (\\_archived\\_partial\\_runs) in Gate 26")

# Reseal manifests & checksums
man_json = SUB_DIR / "artifact_verification_manifest.json"
if man_json.exists():
    m_obj = json.loads(man_json.read_text("utf-8"))
    m_obj["sealed_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    m_obj["reproduce_entrypoint_sha256"] = sha256_file(rep_p)
    man_json.write_text(json.dumps(m_obj, indent=2), encoding="utf-8", newline="\n")

sums_lines = [
    f"{sha256_file(fp)}  {fp.name}"
    for fp in sorted(SUB_DIR.glob("*"))
    if fp.is_file() and fp.name != "SHA256SUMS.txt"
]
(SUB_DIR / "SHA256SUMS.txt").write_text("\n".join(sums_lines) + "\n", encoding="utf-8", newline="\n")

root_man = V2 / "SHA256-Manifest.txt"
existing_map = {}
if root_man.exists():
    for ln in root_man.read_text("utf-8").splitlines():
        parts = ln.strip().split(None, 1)
        if len(parts) == 2:
            rel_f = parts[1].strip()
            fp = V2 / rel_f
            if fp.exists() and fp.is_file():
                existing_map[rel_f] = sha256_file(fp)
for fp in sorted(OUT7.glob("*.csv")) + [rep_p] + sorted(SUB_DIR.glob("*")):
    if fp.is_file():
        existing_map[fp.relative_to(V2).as_posix()] = sha256_file(fp)
root_man.write_text("\n".join(f"{dg}  {rf}" for rf, dg in sorted(existing_map.items())) + "\n", encoding="utf-8", newline="\n")

print("\n=== RUNNING FINAL 30-GATE V2.1 CLEAN-ROOM AUDIT ===")
rc = subprocess.run([sys.executable, "-X", "utf8", str(rep_p), "--verify-only"], cwd=str(V2))
if rc.returncode != 0:
    sys.exit(rc.returncode)

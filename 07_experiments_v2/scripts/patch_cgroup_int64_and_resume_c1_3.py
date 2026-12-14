import subprocess, sys
from pathlib import Path

V2        = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
SCRIPT_C1 = V2 / "07_experiments_v2/scripts/step_c1_1_core500k_randomized_10reps.py"
SCRIPT_C3 = V2 / "07_experiments_v2/scripts/step_c1_3_tpch_sf1_out_of_sample.py"

NEW_CGROUP_FN = '''def read_cgroup_snapshot(cname: str) -> dict:
    raw = dexec(
        cname,
        [
            "sh", "-c",
            "cat /sys/fs/cgroup/cpu.stat 2>/dev/null; echo '===SEP==='; "
            "cat /sys/fs/cgroup/memory.current 2>/dev/null; echo '===SEP==='; "
            "cat /sys/fs/cgroup/io.stat 2>/dev/null; true"
        ]
    )
    parts = raw.split("===SEP===")
    cpu_txt = parts[0].strip() if len(parts) > 0 else ""
    mem_txt = parts[1].strip() if len(parts) > 1 else ""
    io_txt  = parts[2].strip() if len(parts) > 2 else ""

    cpu_usec = 0
    for ln in cpu_txt.splitlines():
        toks = ln.split()
        if len(toks) >= 2 and toks[0] == "usage_usec":
            cpu_usec = int(toks[1])
            break

    mem_bytes = 0
    for ln in mem_txt.splitlines():
        s = ln.strip()
        if s.isdigit():
            mem_bytes = int(s)
            break

    rbytes = 0
    wbytes = 0
    for ln in io_txt.splitlines():
        for tok in ln.split():
            if tok.startswith("rbytes="):
                rbytes += int(tok.split("=", 1)[1])
            elif tok.startswith("wbytes="):
                wbytes += int(tok.split("=", 1)[1])

    return {"cpu_usec": cpu_usec, "mem_bytes": mem_bytes, "rbytes": rbytes, "wbytes": wbytes}'''

def patch_cgroup_fn(fpath: Path, next_anchor: str):
    txt = fpath.read_text(encoding="utf-8")
    i0 = txt.find("def read_cgroup_snapshot(cname: str) -> dict:")
    i1 = txt.find(next_anchor)
    assert i0 != -1 and i1 != -1 and i1 > i0, f"Could not find read_cgroup_snapshot anchors in {fpath.name}"
    patched = txt[:i0] + NEW_CGROUP_FN + "\n\n" + txt[i1:]
    if fpath == SCRIPT_C3:
        patched = patched.replace(
            '"DROP DATABASE IF EXISTS finops_tpch;"',
            '"DROP DATABASE IF EXISTS finops_tpch WITH (FORCE);"'
        )
    fpath.write_text(patched, encoding="utf-8", newline="\n")
    print(f"  [OK] Patched pure-Python arbitrary-precision cgroup reader in {fpath.name}", flush=True)

print("=== [1/2] Upgrading read_cgroup_snapshot() in step_c1_3 and step_c1_1 ===", flush=True)
patch_cgroup_fn(SCRIPT_C3, "def ensure_tpch_sf1_files():")
patch_cgroup_fn(SCRIPT_C1, "def ensure_500k_dataset_and_seed():")

print("\n=== [2/2] Smart-Resuming TPC-H SF=1 Out-of-Sample Validation (#074 -> #150) ===", flush=True)
subprocess.run([sys.executable, str(SCRIPT_C3)], check=True)
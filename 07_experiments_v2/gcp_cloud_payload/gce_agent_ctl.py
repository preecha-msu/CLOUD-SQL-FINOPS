#!/usr/bin/env python3
"""Zero-metacharacter remote job controller for Windows-to-GCE SSH orchestration."""
import json, os, subprocess, sys, tarfile
from pathlib import Path

cmd = sys.argv[1]

if cmd == "start":
    tag = sys.argv[2]
    sh_p  = Path(f"/tmp/job_{tag}.sh")
    log_p = Path(f"/tmp/job_{tag}.log")
    rc_p  = Path(f"/tmp/job_{tag}.rc")
    rc_p.unlink(missing_ok=True)
    log_p.unlink(missing_ok=True)
    os.chmod(sh_p, 0o755)
    subprocess.Popen(
        [sys.executable, __file__, "_exec", tag],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        close_fds=True, start_new_session=True
    )
    print("STARTED_OK")

elif cmd == "_exec":
    tag = sys.argv[2]
    sh_p  = Path(f"/tmp/job_{tag}.sh")
    log_p = Path(f"/tmp/job_{tag}.log")
    rc_p  = Path(f"/tmp/job_{tag}.rc")
    rc = 1
    try:
        with log_p.open("w", encoding="utf-8", buffering=1) as lf:
            r = subprocess.run(["bash", str(sh_p)], stdout=lf, stderr=subprocess.STDOUT, text=True)
            rc = r.returncode
    except Exception as exc:
        with log_p.open("a", encoding="utf-8") as lf:
            lf.write(f"\n[EXEC_EXCEPTION] {exc}\n")
        rc = 1
    tmp_rc = Path(f"/tmp/job_{tag}.rc.tmp")
    tmp_rc.write_text(str(rc), encoding="utf-8")
    tmp_rc.replace(rc_p)

elif cmd == "poll":
    tag = sys.argv[2]
    offset = int(sys.argv[3])
    log_p = Path(f"/tmp/job_{tag}.log")
    rc_p  = Path(f"/tmp/job_{tag}.rc")
    lines = log_p.read_text(encoding="utf-8", errors="replace").splitlines() if log_p.exists() else []
    rc = rc_p.read_text(encoding="utf-8").strip() if rc_p.exists() else "RUNNING"
    print("POLL_JSON:" + json.dumps({"next_offset": len(lines), "rc": rc, "lines": lines[offset:]}))

elif cmd == "bundle":
    src_dir = sys.argv[2] if len(sys.argv) > 2 else "/tmp/finops_gce_results"
    src = Path(src_dir)
    dst = Path("/tmp/finops_results_bundle.tar.gz")
    files = sorted(p for p in src.glob("*.*") if p.is_file()) if src.exists() else []
    if not files:
        print("EMPTY")
    else:
        with tarfile.open(dst, "w:gz") as tf:
            for fp in files:
                tf.add(fp, arcname=fp.name)
        print(f"BUNDLE_OK:{len(files)}")

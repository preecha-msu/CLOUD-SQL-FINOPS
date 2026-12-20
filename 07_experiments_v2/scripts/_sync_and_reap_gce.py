import csv, subprocess, tarfile
from pathlib import Path

v2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
p4  = v2 / "07_experiments_v2/raw_logs/gcp_rev_phase4_multivm_warm"
sdk = Path(r"C:\Program Files (x86)\Google\Cloud SDK\google-cloud-sdk")
inv = [str(sdk / "platform/bundledpython/python.exe"), str(sdk / "lib/gcloud.py")]
prj = "cascade-sql-v4-msu-2026"

r_ls = subprocess.run(inv + ["compute", "instances", "list", f"--project={prj}", "--format=csv[no-heading](name,zone,status)"],
                      capture_output=True, text=True, errors="replace")
vms = [ln.split(",") for ln in r_ls.stdout.strip().splitlines() if ln.strip()]
print(f"=== [1] LIVE GCE VMs FOUND: {len(vms)} ===")
for nm, zn, st in vms:
    tag = "N2_ZB_1" if "n2-zb-1" in nm and "n2d" not in nm else "N2D_ZB_1"
    print(f"\n--- Checking {nm} ({tag}) in {zn} [status={st}] ---")
    r_poll = subprocess.run(
        inv + ["compute", "ssh", nm, f"--zone={zn}", f"--project={prj}", "--quiet",
               "--command=sudo python3 /tmp/gce_agent_ctl.py bundle && tail -n 8 /tmp/gce_job_bench.log && echo RC_STATE=$(cat /tmp/gce_job_bench.rc 2>/dev/null || echo RUNNING)"],
        capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    print(r_poll.stdout.strip()[-900:] if r_poll.stdout else r_poll.stderr.strip()[-400:])

    tgz = p4 / f"_manual_sync_{tag}.tar.gz"
    r_scp = subprocess.run(
        inv + ["compute", "scp", f"{nm}:/tmp/finops_results_bundle.tar.gz", str(tgz), f"--zone={zn}", f"--project={prj}", "--quiet"],
        capture_output=True, text=True, errors="replace"
    )
    if r_scp.returncode == 0 and tgz.exists():
        with tarfile.open(tgz, "r:gz") as tf:
            tf.extractall(p4, filter="data")
        tgz.unlink(missing_ok=True)
        w_csv = p4 / f"telemetry_rev_cloud_warm_daemon_{tag}.csv"
        n_rows = sum(1 for _ in csv.DictReader(w_csv.open("r", encoding="utf-8"))) if w_csv.exists() else 0
        print(f"  [SYNCED OK] {w_csv.name} -> {n_rows} rows")

    # If the remote benchmark already finished (RC_STATE=0), delete VM + disk right away so zero idle billing occurs
    if "RC_STATE=0" in (r_poll.stdout or ""):
        dsk = nm.replace("finops-rev-", "finops-rev-ssd-")
        print(f"  [JOB COMPLETE] Deleting {nm} and {dsk} immediately to stop billing...")
        subprocess.run(inv + ["compute", "instances", "delete", nm, f"--zone={zn}", f"--project={prj}", "--quiet"])
        subprocess.run(inv + ["compute", "disks", "delete", dsk, f"--zone={zn}", f"--project={prj}", "--quiet"])

r_rem = subprocess.run(inv + ["compute", "instances", "list", f"--project={prj}"], capture_output=True, text=True)
print("\n=== [2] REMAINING GCE VMs AFTER SYNC ===")
print(r_rem.stdout.strip() or "  (0 active GCE VMs - all cleaned up!)")
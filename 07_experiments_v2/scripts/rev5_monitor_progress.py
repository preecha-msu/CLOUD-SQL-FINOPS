import csv, datetime, json, subprocess, time
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
EXP = V2 / "07_experiments_v2"
OUT_DIR = EXP / "raw_logs/gcp_rev5_empirical_closure"
LAKE_TMP = EXP / "_tmp_rev5_lake_20m_rv"

PROJECT = "cascade-sql-v4-msu-2026"
ZONE = "asia-southeast1-b"
VM_NAME = "finops-r5-360e2e"

def run_cmd(cmd, timeout=25):
    try:
        r = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return -1, "", "TIMEOUT"

now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
print(f"======================================================================")
print(f" [REV-5 LIVE MONITOR] {now_str}")
print(f"======================================================================")

# 1. Check active Python benchmark processes on Windows
print("\n[1] ACTIVE PYTHON PROCESSES (rev5):")
ps_cmd = 'powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \\"Name LIKE \'python%\'\\" | Select-Object ProcessId,CreationDate,CommandLine | ConvertTo-Json -Compress"'
rc, out, _ = run_cmd(ps_cmd)
if rc == 0 and out:
    procs = json.loads(out)
    if isinstance(procs, dict):
        procs = [procs]
    rev5_procs = [p for p in procs if "rev5" in str(p.get("CommandLine", ""))]
    if rev5_procs:
        for p in rev5_procs:
            print(f"  PID={p.get('ProcessId')} | CMD={str(p.get('CommandLine'))[:120]}")
    else:
        print("  (No active rev5 python process found on local host)")
else:
    print("  (Could not query Win32_Process)")

# 2. Check Local Docker containers & live CPU/IO stats
print("\n[2] LOCAL DOCKER CONTAINERS & LIVE ACTIVITY:")
rc, d_ps, _ = run_cmd(["docker", "ps", "--format", "table {{.Names}}\t{{.Image}}\t{{.Status}}"])
print(f"  {d_ps if d_ps else '(No running local containers)'}")
rc_s, d_st, _ = run_cmd(["docker", "stats", "--no-stream", "--format", "  {{.Name}}: CPU={{.CPUPerc}} | MEM={{.MemUsage}} | BLOCK_IO={{.BlockIO}}"])
if rc_s == 0 and d_st:
    print(d_st)

if LAKE_TMP.exists():
    files = list(LAKE_TMP.rglob("*"))
    tot_mb = sum(f.stat().st_size for f in files if f.is_file()) / (1024 * 1024)
    print(f"  Local staging dir (_tmp_rev5_lake_20m_rv): {len(files)} items, {tot_mb:,.1f} MiB")

# 3. Check Local CSV outputs & progress counts
print("\n[3] LOCAL OUTPUT FILES IN raw_logs/gcp_rev5_empirical_closure:")
if OUT_DIR.exists():
    all_fps = sorted(OUT_DIR.glob("*"))
    if not all_fps:
        print("  (Directory exists, no files written yet)")
    for fp in all_fps:
        if fp.is_file():
            age_s = time.time() - fp.stat().st_mtime
            sz_kb = fp.stat().st_size / 1024.0
            print(f"  - {fp.name:<58} | {sz_kb:8.1f} KB | updated {age_s:6.0f}s ago")
            if fp.suffix == ".csv" and fp.stat().st_size > 0:
                with fp.open("r", encoding="utf-8", errors="replace") as f:
                    rows = list(csv.DictReader(f))
                if rows:
                    last = rows[-1]
                    if "engine" in last and "spec" in last:
                        warm_n = sum(1 for r in rows if r.get("cache_mode") == "WARM_INPROC")
                        # Expected for 20M anchor: 5 engines x 11 specs x 2 warm = 110 warm rows (+ 55 cold = 165 total)
                        print(f"      Rows={len(rows)} (WARM_INPROC={warm_n}/110) | Last: engine={last.get('engine')} spec={last.get('spec')} rep={last.get('rep')} elapsed={last.get('elapsed_s')}s")
                    elif "substage" in last:
                        print(f"      Rows={len(rows)} | Last: scale={last.get('scale_rows')} engine={last.get('engine')} sub={last.get('substage')} elapsed={last.get('elapsed_s')}s")
                    elif "query_id" in last:
                        print(f"      Rows={len(rows)} | Last: eng={last.get('engine_config')} q={last.get('query_id')} mode={last.get('cache_mode')} elapsed={last.get('elapsed_s')}s")
                    elif "tuning_profile" in last:
                        print(f"      Rows={len(rows)} | Last: eng={last.get('engine')} prof={last.get('tuning_profile')} rep={last.get('rep')} e2e={last.get('e2e_total_s')}s")
else:
    print("  (OUT_DIR not created yet)")

# 4. Check Live GCE VM & Remote Job Log Tail
print("\n[4] LIVE GCE VM & DISK STATUS:")
rc_i, g_inst, err_i = run_cmd(["gcloud.cmd", f"--project={PROJECT}", "compute", "instances", "list", "--format=json"], timeout=30)
rc_d, g_disk, _ = run_cmd(["gcloud.cmd", f"--project={PROJECT}", "compute", "disks", "list", "--format=table(name,zone.basename(),sizeGb,type.basename(),status)"], timeout=30)

if rc_i == 0 and g_inst:
    vms = json.loads(g_inst)
    if not vms:
        print("  Active GCE VMs: 0 (No VM currently running / $0.00 active burn)")
    else:
        for v in vms:
            vname = v.get("name")
            vstat = v.get("status")
            vctime = v.get("creationTimestamp", "")
            print(f"  Active VM: {vname} | Status={vstat} | Created={vctime}")
            if vname == VM_NAME and vstat == "RUNNING":
                print("\n  >>> Polling live status inside GCE VM (docker stats + active job log tail)...")
                remote_probe = (
                    "echo '--- REMOTE DISK (/mnt/pd_ssd) ---'; df -h /mnt/pd_ssd 2>/dev/null || true; "
                    "echo '--- REMOTE DOCKER STATS ---'; sudo docker stats --no-stream --format '{{.Name}}: CPU={{.CPUPerc}} MEM={{.MemUsage}} IO={{.BlockIO}}' 2>/dev/null || true; "
                    "echo '--- REMOTE JOB STATUS & LAST 18 LOG LINES ---'; "
                    "for f in $(ls -1t /tmp/job_*.log 2>/dev/null | head -n 1); do "
                    "  b=$(basename $f .log); rc_f=/tmp/${b}.rc; "
                    "  echo \"File: $f | RC_STATE: $(cat $rc_f 2>/dev/null || echo RUNNING)\"; "
                    "  tail -n 18 $f; "
                    "done; "
                    "echo '--- REMOTE CSV FILES IN /mnt/pd_ssd/rev5_results ---'; ls -lh /mnt/pd_ssd/rev5_results 2>/dev/null || true"
                )
                rc_ssh, ssh_out, ssh_err = run_cmd(
                    ["gcloud.cmd", f"--project={PROJECT}", "--quiet", "compute", "ssh", VM_NAME, f"--zone={ZONE}", f"--command={remote_probe}"],
                    timeout=45
                )
                if rc_ssh == 0:
                    for ln in ssh_out.splitlines():
                        print("    " + ln)
                else:
                    print(f"    (SSH probe note: {ssh_err[:240]})")
else:
    print(f"  (gcloud instances check note: {err_i[:200]})")

if rc_d == 0 and g_disk:
    print("\n  Disks:\n  " + "\n  ".join(g_disk.splitlines()))
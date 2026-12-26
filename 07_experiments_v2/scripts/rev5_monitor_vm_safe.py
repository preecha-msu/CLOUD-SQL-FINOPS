import json, shutil, subprocess

GCLOUD = shutil.which("gcloud.cmd") or shutil.which("gcloud")
PROJECT = "cascade-sql-v4-msu-2026"
ZONE = "asia-southeast1-b"
VM = "finops-r5-360e2e"

print(f"Using gcloud binary: {GCLOUD}")

def ssh_alnum(cmd_str, timeout=45):
    r = subprocess.run(
        [GCLOUD, f"--project={PROJECT}", "--quiet", "compute", "ssh", VM, f"--zone={ZONE}", f"--command={cmd_str}"],
        capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace"
    )
    return r.returncode, r.stdout.strip(), r.stderr.strip()

# 1. Check disk space & active docker containers (pure alphanumeric flags, zero shell metacharacters!)
for title, cmd in [
    ("REMOTE DISK (/mnt/pd_ssd)", "df -h /mnt/pd_ssd"),
    ("REMOTE DOCKER CONTAINERS", "sudo docker ps --format {{.Names}}___{{.Image}}___{{.Status}}"),
    ("REMOTE DOCKER LIVE CPU/IO", "sudo docker stats --no-stream --format {{.Name}}___CPU={{.CPUPerc}}___MEM={{.MemUsage}}___IO={{.BlockIO}}"),
    ("REMOTE FILES IN /tmp", "ls -la /tmp"),
    ("REMOTE RESULTS IN /mnt/pd_ssd/rev5_results", "ls -lh /mnt/pd_ssd/rev5_results"),
]:
    print(f"\n=== {title} ===")
    rc, out, err = ssh_alnum(cmd)
    print(out if rc == 0 and out else f"(rc={rc}) {out} {err[:250]}")

# 2. Poll all known rev5 job stages via gce_agent_ctl.py (zero metacharacters!)
print("\n=== REMOTE JOB LOG TAILS (via gce_agent_ctl.py) ===")
for job in ["bootstrap_r5", "r5_c1_s2_20m", "r5_c2_anchor_20m", "r5_c3_tpch_matched", "r5_c4_e2e_360g"]:
    rc, out, err = ssh_alnum(f"sudo python3 /tmp/gce_agent_ctl.py poll {job} 0")
    if rc == 0 and "POLL_JSON:" in out:
        idx = out.find("POLL_JSON:")
        data = json.loads(out[idx + len("POLL_JSON:"):].splitlines()[0])
        lines = data.get("lines", [])
        state = data.get("rc", "?")
        if lines or state != "RUNNING":
            print(f"\n  [JOB: {job}] State={state} | Total log lines={len(lines)}")
            for ln in lines[-15:]:
                print(f"    | {ln}")
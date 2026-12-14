import os, shutil, string, subprocess
from pathlib import Path

def gib(b: int) -> float:
    return b / (1024 ** 3)

def folder_bytes(p: Path) -> int:
    if not p.exists():
        return 0
    if p.is_file():
        return p.stat().st_size
    total = 0
    for root, _, files in os.walk(p):
        for fn in files:
            fp = Path(root) / fn
            try:
                total += fp.stat().st_size
            except OSError:
                pass
    return total

print("======================================================================")
print("=== [1/5] PHYSICAL WINDOWS DRIVES CAPACITY & FREE SPACE            ===")
print("======================================================================")
for drv_letter in string.ascii_uppercase:
    drv = f"{drv_letter}:\\"
    if os.path.exists(drv):
        try:
            u = shutil.disk_usage(drv)
            pct_free = (u.free / u.total * 100.0) if u.total else 0.0
            print(f"  Drive {drv:<4} -> Total: {gib(u.total):7.2f} GiB | Used: {gib(u.used):7.2f} GiB | Free: {gib(u.free):7.2f} GiB ({pct_free:5.1f}% free)")
        except OSError as e:
            print(f"  Drive {drv:<4} -> [ inaccessible: {e} ]")

print("\n======================================================================")
print("=== [2/5] E:\\DockerWSL VIRTUAL DISKS & DATA LAKE BREAKDOWN        ===")
print("======================================================================")
wsl_root = Path(r"E:\DockerWSL")
if wsl_root.exists():
    for sub in sorted(wsl_root.iterdir()):
        sz = folder_bytes(sub)
        print(f"  {str(sub):<45} : {gib(sz):7.2f} GiB")
        if sub.name == "finops_data_lake" and sub.is_dir():
            for ds in sorted(sub.iterdir()):
                ds_sz = folder_bytes(ds)
                print(f"    └─ {ds.name:<38} : {gib(ds_sz):7.3f} GiB")

vhdx_f = Path(r"E:\DockerWSL\docker_disk\docker_data.vhdx")
if vhdx_f.exists():
    print(f"\n  [VHDX FILE] docker_data.vhdx physical size on E:\\ = {gib(vhdx_f.stat().st_size):.2f} GiB")

print("\n======================================================================")
print("=== [3/5] PROJECT DIRECTORY (PLSQL-FINOPS-V2) SIZE BREAKDOWN       ===")
print("======================================================================")
v2_root = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
if v2_root.exists():
    tot_v2 = 0
    for item in sorted(v2_root.iterdir()):
        isz = folder_bytes(item)
        tot_v2 += isz
        if isz >= 10 * 1024 * 1024:  # Show folders >= 10 MB
            print(f"  {item.name:<45} : {gib(isz):7.3f} GiB")
    print(f"  [TOTAL PLSQL-FINOPS-V2 WORKSPACE]             : {gib(tot_v2):7.3f} GiB")

print("\n======================================================================")
print("=== [4/5] DOCKER LINUX VM INTERNAL EXT4 & VOLUME USAGE             ===")
print("======================================================================")
r_df = subprocess.run(["docker", "system", "df"], capture_output=True, text=True)
if r_df.returncode == 0:
    for ln in r_df.stdout.strip().splitlines():
        print(" ", ln)
else:
    print("  [WARN] Docker daemon not responding:", r_df.stderr.strip())

r_ext4 = subprocess.run(
    ["docker", "run", "--rm", "finops/duckdb-locked:v2", "df", "-h", "/"],
    capture_output=True, text=True
)
if r_ext4.returncode == 0:
    print("\n  [Linux Virtual Disk '/' Inside Container]:")
    for ln in r_ext4.stdout.strip().splitlines():
        print("   ", ln)

print("\n======================================================================")
print("=== [5/5] FEASIBILITY & PEAK DISK BUDGET FOR 50M & 100M CAMPAIGNS  ===")
print("======================================================================")
e_free = gib(shutil.disk_usage("E:\\").free) if os.path.exists("E:\\") else 0.0
c_free = gib(shutil.disk_usage("C:\\").free) if os.path.exists("C:\\") else 0.0

reclaimable_lake = (
    folder_bytes(Path(r"E:\DockerWSL\finops_data_lake\tpch_sf1")) +
    folder_bytes(Path(r"E:\DockerWSL\finops_data_lake\scale_1000000")) +
    folder_bytes(Path(r"E:\DockerWSL\finops_data_lake\smoke_100k"))
)
eff_free = e_free + gib(reclaimable_lake)

# Empirical bytes-per-row extrapolated directly from verified 10M run:
# At 10M: InnoDB base (820MB) + idx (~320MB) + dirty_src (~1.25GB) + Raw CSVs (~1.3GB)
# Under Two-Phase Split-Table Seeding (load fact_tx first -> run M1,2,3,5,6,7 -> drop fact_tx -> load dirty_src -> run M4 -> drop & fstrim):
BUDGET_50M_SPLIT  = 18.5  # ~6.5 GiB raw CSVs + ~12.0 GiB max single-engine InnoDB working set
BUDGET_100M_SPLIT = 36.5  # ~13.0 GiB raw CSVs + ~23.5 GiB max single-engine InnoDB working set (M4_BASE 100M)
BUDGET_100M_SIMUL = 62.0  # Simultaneous fact_tx + dirty_src + M4_BASE working set + undo/redo

print(f"  Current C:\\ Free Space                     : {c_free:6.2f} GiB (Safe >= 10 GiB)")
print(f"  Current E:\\ Free Space                     : {e_free:6.2f} GiB")
print(f"  Reclaimable Finished Lake Files (optional) : {gib(reclaimable_lake):6.2f} GiB (tpch_sf1 + scale_1M + smoke_100k)")
print(f"  50M Peak Budget  (2-Phase Split-Table)     : {BUDGET_50M_SPLIT:6.2f} GiB -> Headroom = {e_free - BUDGET_50M_SPLIT:+6.2f} GiB")
print(f"  100M Peak Budget (Simultaneous Load)       : {BUDGET_100M_SIMUL:6.2f} GiB -> Headroom = {e_free - BUDGET_100M_SIMUL:+6.2f} GiB")
print(f"  100M Peak Budget (2-Phase Split-Table)     : {BUDGET_100M_SPLIT:6.2f} GiB -> Headroom = {e_free - BUDGET_100M_SPLIT:+6.2f} GiB")

core500k_ok = (Path(r"E:\DockerWSL\finops_data_lake\core_500k\fact_tx.csv").exists())
print(f"  Core 500K Dataset Intact (for Reps 6..10)  : {core500k_ok}")

if c_free >= 10.0 and e_free >= (BUDGET_100M_SPLIT + 15.0):
    print("\n  [VERDICT: READY FOR BOTH 50M & 100M] E:\\ has sufficient space using 2-Phase Split-Table Seeding + fstrim!")
elif e_free >= (BUDGET_50M_SPLIT + 10.0):
    print("\n  [VERDICT: READY FOR 50M; COMPACT/CLEAN NEEDED BEFORE 100M]")
else:
    print("\n  [VERDICT: DISK CLEANUP REQUIRED BEFORE RUNNING 50M/100M]")
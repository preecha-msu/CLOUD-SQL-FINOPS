import csv, datetime, hashlib, shutil
from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
gce_dir = v2 / "07_experiments_v2/raw_logs/gcp_rev2_controlled_campaigns"
rescue_dir = gce_dir / "rescue_zb_m4"
backup_dir = gce_dir / f"_backup_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"

targets = [
    ("telemetry_rev2_cloud_3rdbms_fullddl_fixedchunk_N2D_ZB_M4CTL.csv",
     ["engine", "scale_rows", "pattern", "chunk_size", "rep"]),
    ("telemetry_rev2_cloud_hw_microprobe_N2D_ZB_M4CTL.csv",
     ["env", "machine_type", "zone", "ssd_gb", "rep"]),
]

copied_any = False
for fname, keys in targets:
    src = rescue_dir / fname
    dst = gce_dir / fname
    if not src.exists():
        print(f"[SKIP] Missing rescued file: {fname}")
        continue
    if not copied_any:
        backup_dir.mkdir(parents=True, exist_ok=True)
        copied_any = True
    if dst.exists():
        shutil.copy2(dst, backup_dir / fname)

    rows_by_key = {}
    fieldnames = []
    for p in ([dst] if dst.exists() else []) + [src]:
        with p.open("r", encoding="utf-8", errors="replace", newline="") as f:
            r = csv.DictReader(f)
            if r.fieldnames:
                for col in r.fieldnames:
                    if col not in fieldnames:
                        fieldnames.append(col)
            for row in r:
                k = tuple(row.get(col, "") for col in keys)
                rows_by_key[k] = row

    with dst.open("w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for row in rows_by_key.values():
            w.writerow(row)
    sha = hashlib.sha256(dst.read_bytes()).hexdigest()
    (dst.with_suffix(".csv.sha256")).write_text(f"{sha}  {dst.name}\n", encoding="utf-8")
    print(f"[MERGED] {fname}: {len(rows_by_key)} unique rows | sha256={sha[:16]}")

print("\n=== ALL REV-2 CSV INVENTORY ===")
for folder in (v2 / "07_experiments_v2/raw_logs_5engines_oss", gce_dir):
    for fp in sorted(folder.glob("telemetry_rev2_*.csv")):
        n = max(0, sum(1 for _ in fp.open("r", encoding="utf-8", errors="replace")) - 1)
        print(f"  {fp.name:<62} rows={n:4d} size={fp.stat().st_size:8,d} B")
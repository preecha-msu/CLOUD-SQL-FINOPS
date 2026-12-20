from pathlib import Path

v2 = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
scripts = v2 / "07_experiments_v2/scripts"

for nm in ("rev_step11_patch_manuscript_and_compile.py", "rev_step13_rebuild_vector_figs_and_package.py"):
    sp = scripts / nm
    lines = sp.read_text("utf-8", errors="replace").splitlines()
    print(f"\n=== {nm} (L091..L{len(lines)}) ===")
    for i in range(90, len(lines)):
        print(f"L{i+1:03d}: {lines[i]}")

pe = scripts / "phaseE_master_synthesis_and_verifier.py"
if pe.exists():
    pelines = pe.read_text("utf-8", errors="replace").splitlines()
    print(f"\n=== phaseE FinOps Tariff Lines (matching 0.4899 / CritFreq / Payback) ===")
    for i, ln in enumerate(pelines, 1):
        if any(k in ln for k in ("0.38536", "0.4899", "0.187", "CritFreq", "Payback", "R_exec", "f_crit")):
            start = max(0, i - 3)
            end = min(len(pelines), i + 4)
            print(f"  [Around L{i:04d}]")
            for k in range(start, end):
                print(f"    L{k+1:04d}: {pelines[k]}")
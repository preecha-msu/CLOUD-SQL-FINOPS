import re
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]

# แก้จุดที่ 1: ลบบล็อก subprocess.run(... reproduce_all ...) ออกจาก rev3_step06 ถาวร
s06 = V2 / "07_experiments_v2/scripts/rev3_step06_final_synthesis_and_audit.py"
t06 = s06.read_text(encoding="utf-8")

# ตัดตั้งแต่บรรทัด repro_scripts = ... จนจบบล็อกก่อน # 5. Inspect latest LaTeX
t06_fixed, n_sub = re.subn(
    r"repro_scripts\s*=\s*list\(V2\.rglob\(\"reproduce_all\.py\"\)\)[\s\S]*?(?=# 5\. Inspect latest LaTeX)",
    "print('  [REPRO GUARD] Skipped nested reproduce_all.py call to prevent recursion.')\n\n",
    t06,
)
s06.write_text(t06_fixed, encoding="utf-8", newline="\n")
print(f"[OK 1/2] Stripped recursive block from rev3_step06 (replacements={n_sub})")
assert "reproduce_all.py\" --verify-only" not in s06.read_text(encoding="utf-8"), "Still contains recursive call!"

# แก้จุดที่ 2: เอา capture_output=True ใน _run_rev3_post_seal ออก เพื่อดู log สดแบบไม่ดูเหมือนค้าง
rep = V2 / "reproduce_all.py"
trep = rep.read_text(encoding="utf-8")
if "def _run_rev3_post_seal():" in trep:
    head, tail = trep.split("def _run_rev3_post_seal():", 1)
    tail_live = tail.replace(
        'capture_output=True, text=True, encoding="utf-8", errors="replace"',
        ""
    ).replace(
        "print(rc.stdout[-2000:])\n            print(rc.stderr[-2000:])",
        "pass"
    )
    rep.write_text(head + "def _run_rev3_post_seal():" + tail_live, encoding="utf-8", newline="\n")
    print("[OK 2/2] Enabled live streaming output for _run_rev3_post_seal in reproduce_all.py")

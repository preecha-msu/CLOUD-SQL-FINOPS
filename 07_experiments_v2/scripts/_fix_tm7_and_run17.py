import ast, re, subprocess, sys
from pathlib import Path

v2  = Path(r"E:\TeachPree\Research_Academic_Services\PLSQL-FINOPS-V2")
pe  = v2 / "07_experiments_v2/scripts/phaseE_master_synthesis_and_verifier.py"
s17 = v2 / "07_experiments_v2/scripts/rev_step17_master_final_synthesis.py"

# 1. Inspect exact lines L0270..L0335 of phaseE to mirror its exact t_m7b / t_m7o lookup
pe_lines = pe.read_text("utf-8").splitlines()
print("=== [INSPECTING phaseE L0272..L0298 FOR EXACT M7_BASE/M7_OPT LOOKUP] ===")
for idx in range(271, min(298, len(pe_lines))):
    print(f"  L{idx+1:04d}: {pe_lines[idx]}")

txt = s17.read_text("utf-8")

# 2. Inject `t_m7b` and `t_m7o` directly into `finops_100m` inside in-memory `pe_prefix` before exec()!
#    In phaseE L0324: `"p_std_base": p_std_base,` -> we inject `"t_m7b": t_m7b, "t_m7o": t_m7o, "p_std_base": p_std_base,`
#    AND immediately run `rev_step11_patch_manuscript_and_compile.py` right after `exec(...)` so main.tex has clean Step-11 anchors!
old_hook = '    pe_ns = {"__file__": str(SYNTH_P), "__name__": "__phaseE_loader__"}\n    exec(compile(pe_prefix, str(SYNTH_P), "exec"), pe_ns)'
new_hook = '''    pe_prefix = pe_prefix.replace('"p_std_base": p_std_base,', '"t_m7b": t_m7b, "t_m7o": t_m7o, "p_std_base": p_std_base,')
    pe_ns = {"__file__": str(SYNTH_P), "__name__": "__phaseE_loader__"}
    exec(compile(pe_prefix, str(SYNTH_P), "exec"), pe_ns)
    # Restore Step-11 clean zero-legacy prose & anchors on main.tex after phaseE prefix writes base templates
    step11_py = V2 / "07_experiments_v2/scripts/rev_step11_patch_manuscript_and_compile.py"
    r11 = subprocess.run([sys.executable, str(step11_py)], cwd=str(V2), capture_output=True, text=True, errors="replace")
    if r11.returncode != 0:
        raise RuntimeError(f"Step 11 anchor restore failed:\\n{r11.stdout}\\n{r11.stderr}")'''

if '"t_m7b": t_m7b, "t_m7o": t_m7o,' not in txt:
    assert old_hook in txt, "Could not locate pe_ns exec hook in rev_step17"
    txt = txt.replace(old_hook, new_hook)

ast.parse(txt, filename=str(s17))
s17.write_text(txt, encoding="utf-8", newline="\n")
print("\n[PATCHED & AST VERIFIED] Injected t_m7b/t_m7o into pe_prefix + Step-11 post-load restore -> Running Step 17...\n")

r = subprocess.run([sys.executable, str(s17)], cwd=str(v2))
sys.exit(r.returncode)
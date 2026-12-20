import ast
from pathlib import Path

p = Path(r"07_experiments_v2/gcp_cloud_payload/finops_unified_warm_benchmark_worker.py")
src = p.read_text("utf-8")
lines = src.splitlines()
tree = ast.parse(src)

print(f"=== [1] WORKER STRUCTURE ({len(lines)} lines) ===")
for n in tree.body:
    if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
        kind = "class" if isinstance(n, ast.ClassDef) else "def"
        args = [a.arg for a in n.args.args] if isinstance(n, ast.FunctionDef) else []
        sig = f"({', '.join(args)})" if kind == "def" else ""
        print(f"  {kind} {n.name}{sig} [L{n.lineno}..L{n.end_lineno}]")
    elif isinstance(n, ast.Assign):
        for t in n.targets:
            if isinstance(t, ast.Name) and t.id.isupper():
                print(f"  CONST {t.id} [L{n.lineno}]")

print("\n=== [2] ALSO CHECK EXISTING CLOUD ORCHESTRATOR SCRIPTS ===")
for sp in sorted(Path("07_experiments_v2").rglob("*phase4*.py")) + sorted(Path("07_experiments_v2").rglob("*fullddl*.py")):
    print(f"  Script: {sp} ({sp.stat().st_size:,d} B)")
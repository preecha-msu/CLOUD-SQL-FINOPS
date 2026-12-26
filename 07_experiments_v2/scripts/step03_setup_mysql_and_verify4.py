import json, os, re, socket, subprocess, time
from pathlib import Path

V2 = Path(__file__).resolve().parents[2]
ENG_DIR = V2 / "_local_engines"
ENG_DIR.mkdir(parents=True, exist_ok=True)

print("=== [1/5] Ensuring Python Drivers (psycopg, pymysql, psutil) ===")
subprocess.run(["python", "-m", "pip", "install", "--quiet", "psycopg[binary]", "pymysql", "psutil"], check=True)
import duckdb, oracledb, psycopg, pymysql, psutil
print("  [OK] Drivers loaded: oracledb, duckdb, psycopg, pymysql, psutil")

print("\n=== [2/5] Resolving & Installing Real MySQL Server via winget ===")
def find_mysqld():
    roots = [Path(r"C:\Program Files\MySQL"), ENG_DIR]
    for r in roots:
        if r.exists():
            hits = sorted(r.rglob("mysqld.exe"), reverse=True)
            if hits:
                return hits[0]
    return None

mysqld_bin = find_mysqld()
if not mysqld_bin:
    ver_out = subprocess.run(["winget", "show", "--id", "Oracle.MySQL", "--versions"], capture_output=True, text=True).stdout
    vers = re.findall(r"^\s*(\d+\.\d+\.\d+)\s*$", ver_out, flags=re.M)
    v84 = [v for v in vers if v.startswith("8.4.")]
    picked = v84[0] if v84 else (vers[0] if vers else None)
    print(f"  Available MySQL versions (top 5): {vers[:5]} -> Selected: {picked}")
    cmd = ["winget", "install", "--id", "Oracle.MySQL", "--exact", "--silent",
           "--accept-package-agreements", "--accept-source-agreements"]
    if picked:
        cmd += ["--version", picked]
    subprocess.run(cmd, check=False)
    mysqld_bin = find_mysqld()

if not mysqld_bin:
    raise RuntimeError("mysqld.exe not found after winget install; check winget output.")
print(f"  [OK] Found mysqld.exe -> {mysqld_bin}")

print("\n=== [3/5] Initializing & Starting Isolated MySQL Instance for V2 ===")
my_data = ENG_DIR / "mysql_v2_data"
my_port = 3307

def port_open(p):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", p)) == 0

if not (my_data / "mysql").exists():
    if my_data.exists():
        import shutil
        shutil.rmtree(my_data)
    my_data.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(mysqld_bin), "--initialize-insecure", f"--datadir={my_data}"], check=True)
    print(f"  [OK] Initialized clean MySQL data dir at {my_data}")

if not port_open(my_port):
    my_ini = ENG_DIR / "my_v2.ini"
    my_ini.write_text(
        "[mysqld]\n"
        f"port={my_port}\n"
        "bind-address=127.0.0.1\n"
        f"datadir={my_data.as_posix()}\n"
        "innodb_buffer_pool_size=2G\n"
        "local_infile=1\n"
        'secure_file_priv=""\n'
        "performance_schema=ON\n"
        "log_bin_trust_function_creators=1\n",
        encoding="utf-8",
    )
    subprocess.Popen(
        [str(mysqld_bin), f"--defaults-file={my_ini}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    for _ in range(30):
        if port_open(my_port):
            break
        time.sleep(1)

print("\n=== [4/5] Live SQL Version Handshake Across All Engines ===")
with psycopg.connect("host=127.0.0.1 port=5432 user=postgres password=FinOps2026_Bench dbname=postgres") as pg:
    print("  [POSTGRESQL] ->", pg.execute("SELECT version()").fetchone()[0].split(",")[0])

with pymysql.connect(host="127.0.0.1", port=my_port, user="root", password="", local_infile=True) as my:
    with my.cursor() as cur:
        cur.execute("SET GLOBAL local_infile = 1;")
        cur.execute("SELECT VERSION();")
        print(f"  [MYSQL:{my_port}] -> MySQL Server {cur.fetchone()[0]}")

print("  [DUCKDB]     -> DuckDB", duckdb.__version__)

lsn = subprocess.run(["lsnrctl", "status"], capture_output=True, text=True).stdout
svcs = sorted(set(re.findall(r'Service "([^"]+)"', lsn)))
print("  [ORACLE 18c] -> Listener Services:", svcs)

print("\n=== [5/5] Inspecting GitHub CASCADE-SQL .tex Targets ===")
rem_tree = subprocess.run(["git", "ls-remote", "https://github.com/preecha-msu/CASCADE-SQL.git", "HEAD"], capture_output=True, text=True)
local_cas = Path(r"E:\TeachPree\Research_Academic_Services\cascade-sql-q1-v5")
if local_cas.exists():
    tex_files = [p.relative_to(local_cas).as_posix() for p in local_cas.rglob("*.tex") if ".git" not in p.parts]
    print("  [CASCADE-SQL .tex files] ->", tex_files[:15])

cfg = {"pg_port": 5432, "mysql_port": my_port, "mysqld_bin": str(mysqld_bin), "oracle_services": svcs}
(V2 / "07_experiments_v2/scripts/v2_engines_config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
print("  [SAVED] v2_engines_config.json")
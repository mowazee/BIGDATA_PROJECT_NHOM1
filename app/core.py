# -*- coding: utf-8 -*-
"""Phần lõi của Bảng điều khiển: cấu hình, chạy lệnh có log trực tiếp, kiểm tra cụm, lịch sử chạy."""
import json
import os
import shutil
import subprocess
import time
import urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # D:\BIGDATA\repo
APP_DIR = os.path.join(ROOT, "app")
RUNS_DIR = os.path.join(APP_DIR, "runs")
HISTORY = os.path.join(RUNS_DIR, "history.jsonl")
DATASET = os.path.join(ROOT, "dataset")
RESULTS = os.path.join(ROOT, "mapreduce_code", "results")
BACKUPS = os.path.join(ROOT, "shared_data", "backups")

# ---- Cấu hình (đọc từ app/config.json nếu có, không viết cứng mật khẩu trong code) ----
DEFAULT_CONFIG = {
    "mysql_host": "localhost", "mysql_port": 3306,
    "mysql_user": "root", "mysql_password": "root", "mysql_db": "ecommerce_db",
    "hdfs_products_dir": "/user/hadoop/hive/warehouse/products",
    "hive_db": "ecommerce_warehouse",
    "docker_bin": r"D:\BIGDATA\Docker\resources\bin",
    "bash": r"C:\Program Files\Git\usr\bin\bash.exe",
}


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    path = os.path.join(APP_DIR, "config.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


CFG = load_config()
PYTHON = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
if not os.path.exists(PYTHON):
    import sys
    PYTHON = sys.executable


def env():
    e = dict(os.environ)
    # docker.exe + công cụ của Git Bash (sh, sed, wc...) để chạy được các script .sh của nhóm
    e["PATH"] = os.pathsep.join([CFG["docker_bin"], os.path.dirname(CFG["bash"]), e.get("PATH", "")])
    e["PYTHONIOENCODING"] = "utf-8"
    e["PYTHONUTF8"] = "1"
    e["PYTHON_COLORS"] = "0"             # log không chứa mã màu ANSI
    e["NO_COLOR"] = "1"
    e["MSYS_NO_PATHCONV"] = "1"          # Git Bash không tự đổi đường dẫn /opt/... thành C:\...
    e["PYTHON"] = PYTHON                 # dùng trong kafka/run_kafka_demo.sh
    e["MYSQL_PWD"] = CFG["mysql_password"]
    return e


def docker():
    exe = os.path.join(CFG["docker_bin"], "docker.exe")
    return exe if os.path.exists(exe) else (shutil.which("docker") or "docker")


def bash(script, *args):
    return [CFG["bash"], script, *args]


def dexec(container, shell_cmd):
    """Lệnh chạy bên trong container (bash -c)."""
    return [docker(), "exec", container, "bash", "-c", shell_cmd]


# ---------------------------------------------------------------------------
# Chạy lệnh và đẩy log ra giao diện theo từng dòng
# ---------------------------------------------------------------------------
NOISE = ("SLF4J", "log4j", "WARN util.NativeCodeLoader", "sasl.SaslDataTransferClient",
         "level=warning msg=", "INFO Configuration.deprecation")


def run_cmd(cmd, on_line, stdin_file=None, extra_env=None):
    """Chạy 1 lệnh, gọi on_line(dòng) cho mỗi dòng output. Trả về mã thoát."""
    e = env()
    if extra_env:
        e.update(extra_env)
    stdin = open(stdin_file, "rb") if stdin_file else subprocess.DEVNULL
    try:
        p = subprocess.Popen(cmd, cwd=ROOT, env=e, stdin=stdin, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError as ex:
        on_line("LỖI: không tìm thấy chương trình {} ({})".format(cmd[0], ex))
        return 127
    for raw in iter(p.stdout.readline, b""):
        line = raw.decode("utf-8", errors="replace").rstrip()
        if line.replace("null", "").strip() == "":      # beeline in các dòng 'null' thừa
            continue
        if not any(n in line for n in NOISE):
            on_line(line)
    p.wait()
    if stdin_file:
        stdin.close()
    return p.returncode


def capture(cmd, timeout=60):
    """Chạy lệnh ngắn, trả về (mã thoát, output)."""
    try:
        r = subprocess.run(cmd, cwd=ROOT, env=env(), capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode, r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
    except Exception as ex:     # timeout, docker chưa bật...
        return 1, str(ex)


# ---------------------------------------------------------------------------
# Lịch sử chạy (minh chứng cho báo cáo)
# ---------------------------------------------------------------------------
def save_run(step, ok, seconds, log_lines, checks=None):
    os.makedirs(RUNS_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(RUNS_DIR, "{}_{}.log".format(ts, step))
    with open(log_path, "w", encoding="utf-8") as f:
        f.write("\n".join(log_lines))
    rec = {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "step": step, "ok": ok,
           "seconds": round(seconds, 1), "checks": checks or {}, "log": os.path.relpath(log_path, ROOT)}
    with open(HISTORY, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read_history():
    if not os.path.exists(HISTORY):
        return []
    with open(HISTORY, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()][::-1]


# ---------------------------------------------------------------------------
# Trạng thái cụm
# ---------------------------------------------------------------------------
SERVICES = ["mysql-db", "namenode", "datanode", "resourcemanager", "nodemanager",
            "hive-metastore-postgresql", "hive-metastore", "hive-server",
            "spark-master", "spark-worker", "hue", "kafka", "zeppelin"]

WEB_UIS = [("Hue (Hive, HDFS)", "http://localhost:8888"), ("YARN", "http://localhost:8088"),
           ("HDFS NameNode", "http://localhost:9870"), ("HiveServer2", "http://localhost:10002"),
           ("Spark Master", "http://localhost:8080"), ("Spark Worker", "http://localhost:8082"),
           ("Zeppelin", "http://localhost:8081")]


def containers():
    code, out = capture([docker(), "ps", "-a", "--format", "{{.Names}}\t{{.State}}\t{{.Status}}"], timeout=20)
    if code != 0:
        return None
    res = {}
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            res[parts[0]] = {"state": parts[1], "status": parts[2]}
    return res


def docker_ready():
    return capture([docker(), "info", "--format", "{{.ServerVersion}}"], timeout=15)[0] == 0


def ensure_docker(on_line, wait_s=240):
    """Mở Docker Desktop nếu engine chưa chạy, chờ tới khi sẵn sàng."""
    if docker_ready():
        on_line("Docker engine đang chạy.")
        return True
    exe = os.path.join(os.path.dirname(os.path.dirname(CFG["docker_bin"])), "Docker Desktop.exe")
    on_line("Docker chưa chạy → mở " + exe)
    try:
        # Nhờ Windows Explorer mở Docker Desktop (như nhấp đúp): Docker không phải tiến trình con của app,
        # nên tắt app / đóng cửa sổ lệnh không làm tắt Docker.
        subprocess.Popen(["explorer.exe", exe])
    except OSError as ex:
        on_line("LỖI: không mở được Docker Desktop: {}".format(ex))
        return False
    t0 = time.time()
    while time.time() - t0 < wait_s:
        time.sleep(5)
        if docker_ready():
            on_line("Docker engine sẵn sàng sau {:.0f} giây.".format(time.time() - t0))
            return True
        on_line("   … đang chờ Docker khởi động ({:.0f}s)".format(time.time() - t0))
    on_line("LỖI: Docker không khởi động sau {} giây.".format(wait_s))
    return False


def http_json(url, timeout=4):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def hdfs_info():
    j = http_json("http://localhost:9870/jmx?qry=Hadoop:service=NameNode,name=FSNamesystemState")
    if not j or not j.get("beans"):
        return None
    b = j["beans"][0]
    return {"total_gb": b["CapacityTotal"] / 1e9, "used_gb": b["CapacityUsed"] / 1e9,
            "free_gb": b["CapacityRemaining"] / 1e9, "files": b["FilesTotal"],
            "live_dn": b["NumLiveDataNodes"]}


def zeppelin_hive_ok():
    """True nếu Zeppelin có interpreter 'hive'; False nếu thiếu; None nếu Zeppelin chưa chạy."""
    j = http_json("http://localhost:8081/api/interpreter/setting")
    if not j:
        return None
    return any(s.get("name") == "hive" for s in j.get("body", []))


def yarn_apps(limit=15):
    j = http_json("http://localhost:8088/ws/v1/cluster/apps?limit=200")
    apps = ((j or {}).get("apps") or {}).get("app") or []
    apps.sort(key=lambda a: a["startedTime"], reverse=True)
    return [{"Tên job": a["name"][:70], "Trạng thái": a["state"], "Kết quả": a["finalStatus"],
             "Bắt đầu": datetime.fromtimestamp(a["startedTime"] / 1000).strftime("%d/%m %H:%M:%S"),
             "Thời gian (s)": round(a["elapsedTime"] / 1000, 1)} for a in apps[:limit]]


# ---------------------------------------------------------------------------
# Đếm số dòng ở từng tầng (kiểm tra chất lượng dữ liệu)
# ---------------------------------------------------------------------------
def count_csv(name):
    path = os.path.join(DATASET, name)
    if not os.path.exists(path):
        return None
    import csv
    with open(path, encoding="utf-8-sig", newline="") as f:
        return max(sum(1 for _ in csv.reader(f)) - 1, 0)


def mysql_conn():
    import mysql.connector
    return mysql.connector.connect(host=CFG["mysql_host"], port=CFG["mysql_port"], user=CFG["mysql_user"],
                                   password=CFG["mysql_password"], database=CFG["mysql_db"],
                                   connection_timeout=5)


def count_mysql():
    try:
        c = mysql_conn()
        cur = c.cursor()
        cur.execute("SELECT COUNT(*) FROM products")
        n = cur.fetchone()[0]
        c.close()
        return n
    except Exception:
        return None


def count_hdfs():
    if (containers() or {}).get("namenode", {}).get("state") != "running":
        return None
    code, out = capture(dexec("namenode", "hdfs dfs -cat {}/part-* 2>/dev/null | wc -l".format(
        CFG["hdfs_products_dir"])), timeout=60)
    try:
        return int(out.strip().splitlines()[-1]) if code == 0 else None
    except (ValueError, IndexError):
        return None


def list_backups():
    if not os.path.isdir(BACKUPS):
        return []
    return sorted(os.listdir(BACKUPS), reverse=True)


def mr_result_time(i):
    p = os.path.join(RESULTS, "MR{}.txt".format(i))
    return datetime.fromtimestamp(os.path.getmtime(p)).strftime("%d/%m %H:%M") if os.path.exists(p) else None


def now():
    return time.time()

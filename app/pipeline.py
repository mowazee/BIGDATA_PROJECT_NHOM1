# -*- coding: utf-8 -*-
"""Định nghĩa các bước của pipeline: mỗi bước là danh sách lệnh + hàm kiểm tra chất lượng dữ liệu sau khi chạy."""
import os

from core import (CFG, PYTHON, ROOT, bash, count_csv, count_hdfs, count_mysql, dexec, docker,
                  mr_result_time)

MR_TASKS = {
    1: "Số sản phẩm theo Sàn & Thương hiệu",
    2: "Giá Min / Max / TB theo Danh mục & Thương hiệu",
    3: "% giảm giá trung bình theo Sàn",
    4: "Số sản phẩm theo Phân khúc giá",
    5: "So sánh giá cùng máy (cùng ROM) giữa các sàn",
    6: "Số lượng & giá TB theo cấu hình RAM-ROM",
    7: "Điểm sao TB (trọng số lượt đánh giá) theo Thương hiệu",
    8: "Top 5 sản phẩm giảm nhiều tiền nhất theo Hãng",
    9: "So sánh giá cùng máy, cùng ROM và cùng màu giữa các sàn",
}


# ---------------------------------------------------------------------------
# Bước 1: Thu thập – cào (hoặc làm sạch lại từ file thô), lọc giá bất thường, nạp MySQL
# ---------------------------------------------------------------------------
def backup_dataset(on_line):
    """Lưu bản sao 3 file CSV hiện có trước khi bước ① ghi đè (dataset/_ban_cu/<thời gian>/)."""
    import shutil
    from datetime import datetime
    src = os.path.join(ROOT, "dataset")
    dst = os.path.join(src, "_ban_cu", datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(dst, exist_ok=True)
    for name in ("products_raw.csv", "products_cleaned.csv", "products_removed_price_outliers.csv"):
        if os.path.exists(os.path.join(src, name)):
            shutil.copy2(os.path.join(src, name), dst)
    on_line("Đã sao lưu dataset hiện tại vào " + os.path.relpath(dst, ROOT))
    return True


def step_collect(mode="crawl", sites=("TGDD", "CellphoneS", "FPTShop"), max_per_site=120, max_clicks=15):
    cmds = [backup_dataset]
    if mode == "crawl":
        cmds.append(("Cào dữ liệu từ " + ", ".join(sites) + " (Selenium)",
                     [PYTHON, "-u", os.path.join("crawl", "scraper_main.py")],
                     {"SITES": ",".join(sites), "MAX_PRODUCTS_PER_SITE": str(max_per_site),
                      "MAX_LOAD_MORE_CLICKS": str(max_clicks)}))
    else:
        cmds.append(("Làm sạch lại từ dataset/products_raw.csv",
                     [PYTHON, "-u", os.path.join("app", "tasks", "reclean.py")], None))
    cmds.append(("Lọc giá bất thường giữa các sàn",
                 [PYTHON, "-u", os.path.join("crawl", "loc_chenh_lech.py"), "--apply"], None))
    cmds.append(("Nạp dữ liệu sạch vào MySQL",
                 [PYTHON, "-u", os.path.join("app", "tasks", "load_mysql.py")], None))
    return cmds


def check_collect():
    raw, clean, my = count_csv("products_raw.csv"), count_csv("products_cleaned.csv"), count_mysql()
    return {"CSV thô": raw, "CSV sạch": clean, "MySQL": my}, (clean is not None and clean > 0 and clean == my)


# ---------------------------------------------------------------------------
# Bước 2: Sqoop MySQL -> HDFS, tạo bảng Hive
# ---------------------------------------------------------------------------
# Thứ tự cột cố định theo thiết kế của nhóm (báo cáo mục 3.3.4): theo bảng chữ cái, khớp bảng Hive
# products_hive (mục 3.3.5), Spark (spark/spark_analysis.py) và mapper.py (COLS_ALPHA).
COLUMNS = ["brand", "category", "clean_name", "discount_pct", "id", "original_price", "ram_gb", "rating",
           "raw_name", "review_count", "sale_price", "source", "storage_gb"]


def check_hadoop_layout():
    """Kiểm tra dòng đầu trên HDFS có đúng thứ tự cột: cột id (thứ 5) là số, cột source (thứ 12) là tên sàn."""
    from core import capture
    code, out = capture(dexec("namenode", "hdfs dfs -cat {}/part-* 2>/dev/null | head -1".format(
        CFG["hdfs_products_dir"])), timeout=60)
    first = out.strip().splitlines()[-1].split(",") if out.strip() else []
    return (len(first) == 13 and first[COLUMNS.index("id")].isdigit()
            and first[COLUMNS.index("source")] in ("TGDD", "CellphoneS", "FPTShop"))


def step_hadoop():
    d = CFG["hdfs_products_dir"]
    # Thư mục đích có HDFS snapshot (do chức năng sao lưu tạo) nên không xóa được bằng --delete-target-dir.
    # -> Sqoop import vào thư mục tạm, rồi thay các file part-* trong thư mục đích (snapshot cũ vẫn giữ nguyên).
    sqoop = ("set -e; T={d}_staging; hdfs dfs -mkdir -p {d}; "
             "sqoop import --connect 'jdbc:mysql://mysql-db:3306/{db}?useUnicode=true&characterEncoding=UTF-8' "
             "--username {u} --password {p} --table products --columns '{cols}' "
             "--target-dir $T --delete-target-dir -m 1; "
             "hdfs dfs -rm -f -skipTrash '{d}/part-*' '{d}/_SUCCESS' > /dev/null 2>&1 || true; "
             "hdfs dfs -mv $T/part-* {d}/ && hdfs dfs -rm -r -f -skipTrash $T > /dev/null "
             "&& echo '--- Thư mục HDFS:' && hdfs dfs -ls {d} "
             "&& echo \"--- Số dòng trên HDFS: $(hdfs dfs -cat {d}/part-* | wc -l)\"").format(
        d=d, db=CFG["mysql_db"], u=CFG["mysql_user"], p=CFG["mysql_password"], cols=",".join(COLUMNS))
    return [
        ("Sqoop import MySQL → HDFS " + d, dexec("namenode", sqoop), None),
        ("Chép script tạo bảng vào hive-server",
         [docker(), "cp", os.path.join(ROOT, "app", "tasks", "hive_tables.sql"), "hive-server:/tmp/hive_tables.sql"], None),
        ("Tạo bảng Hive {}.products_hive".format(CFG["hive_db"]),
         dexec("hive-server", "beeline -u jdbc:hive2://localhost:10000 --silent=true -f /tmp/hive_tables.sql"), None),
    ]


def check_hadoop():
    my, h = count_mysql(), count_hdfs()
    layout = check_hadoop_layout()
    return ({"MySQL": my, "HDFS": h, "Thứ tự cột": "đúng" if layout else "SAI"},
            h is not None and h > 0 and h == my and layout)


# ---------------------------------------------------------------------------
# Bước 3: MapReduce trên YARN
# ---------------------------------------------------------------------------
def step_mapreduce(tasks):
    t = " ".join(str(i) for i in sorted(tasks))
    return [
        ("Cài python3 cho namenode/nodemanager (nếu thiếu)", bash("setup_python3.sh"), None),
        ("Chạy MapReduce trên YARN: MR" + ", MR".join(t.split()),
         dexec("namenode", "bash /mapreduce_code/run_all_mr.sh '{}'".format(t)), None),
    ]


def check_mapreduce(tasks, started):
    res, ok = {}, True
    for i in tasks:
        p = os.path.join(ROOT, "mapreduce_code", "results", "MR{}.txt".format(i))
        fresh = os.path.exists(p) and os.path.getmtime(p) >= started - 1 and os.path.getsize(p) > 0
        res["MR{}".format(i)] = "{} dòng".format(sum(1 for _ in open(p, encoding="utf-8"))) if fresh else "LỖI"
        ok = ok and fresh
    return res, ok


# ---------------------------------------------------------------------------
# Công cụ khác (CRUD, Kafka, sao lưu)
# ---------------------------------------------------------------------------
def tool_crud_mysql():
    return [("CRUD trên MySQL (crud/crud_mysql.sql)",
             [docker(), "exec", "-i", "mysql-db", "mysql", "-u" + CFG["mysql_user"], "-p" + CFG["mysql_password"],
              "-t", "--default-character-set=utf8mb4"], None, os.path.join(ROOT, "crud", "crud_mysql.sql"))]


def tool_crud_hive():
    return [("Chép crud_hive.sql vào hive-server",
             [docker(), "cp", os.path.join(ROOT, "crud", "crud_hive.sql"), "hive-server:/tmp/crud_hive.sql"], None),
            ("CRUD trên Hive (crud/crud_hive.sql)",
             dexec("hive-server", "beeline -u jdbc:hive2://localhost:10000 -f /tmp/crud_hive.sql"), None)]


def tool_kafka():
    return [("Demo Kafka: Producer → topic → Consumer → HDFS → Hive", bash("kafka/run_kafka_demo.sh"), None)]


def tool_spark(tasks="MR1,MR2,MR3,MR4,MR6,MR7"):
    return [("Spark: chạy PySpark trên spark-master + spark-worker, đối chiếu với MapReduce",
             bash("spark/run_spark.sh", tasks), None)]


def tool_zeppelin():
    return [("Cấu hình Zeppelin: interpreter hive + notebook Ecommerce_Hive_Analysis",
             bash("zeppelin/setup_zeppelin.sh"), None)]


def tool_backup():
    return [("Sao lưu MySQL + HDFS (kèm HDFS snapshot)", bash("backup_restore/backup.sh"), None)]


def tool_restore(backup_id, snapshot=False):
    args = [backup_id] + (["--snapshot"] if snapshot else [])
    return [("Phục hồi từ bản " + backup_id, bash("backup_restore/restore.sh", *args), None)]


def tool_cluster(action):
    from core import ensure_docker
    if action == "up":
        return [ensure_docker,
                ("docker compose up -d", [docker(), "compose", "up", "-d"], None),
                ("Cài python3 cho namenode/nodemanager (nếu thiếu)", bash("setup_python3.sh"), None)]
    return [("docker compose " + action, [docker(), "compose", action], None)]


__all__ = ["MR_TASKS", "mr_result_time"]

# -*- coding: utf-8 -*-
"""Nạp dataset/products_cleaned.csv (đã lọc giá bất thường) vào MySQL ecommerce_db.products.
Giữ nguyên cột id của file CSV để MySQL, HDFS, Hive và kết quả MapReduce cùng một mã sản phẩm."""
import csv
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "crawl"))
from core import CFG  # noqa: E402
import db_cleaner  # noqa: E402

CSV_PATH = os.path.join(ROOT, "dataset", "products_cleaned.csv")


def main():
    with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    header, rows = rows[0], rows[1:]
    print("Đọc {}: {} dòng, {} cột".format(os.path.relpath(CSV_PATH, ROOT), len(rows), len(header)))
    bad = [r for r in rows if len(r) != 13]
    if bad:
        print("LỖI: {} dòng không đủ 13 cột, dừng lại.".format(len(bad)))
        sys.exit(1)

    # Sqoop xuất HDFS dạng text phân tách bằng dấu phẩy (không có dấu ngoặc kép), nên dấu phẩy trong tên
    # sản phẩm sẽ làm lệch cột ở Hive/MapReduce -> thay bằng khoảng trắng trước khi nạp.
    fixed = 0
    for r in rows:
        for i, v in enumerate(r):
            if "," in v:
                r[i] = v.replace(",", " ")
                fixed += 1
    if fixed:
        print("Đã thay dấu phẩy trong {} ô dữ liệu (tránh lệch cột khi Sqoop xuất CSV)".format(fixed))

    conn = db_cleaner.init_db()           # tạo database + bảng nếu chưa có (đúng schema của nhóm)
    cur = conn.cursor()
    cur.execute("USE {}".format(CFG["mysql_db"]))
    cur.execute("TRUNCATE TABLE products")
    cur.executemany("INSERT INTO products VALUES (" + ",".join(["%s"] * 13) + ")", rows)
    conn.commit()
    cur.execute("SELECT COUNT(*) FROM products")
    n = cur.fetchone()[0]
    cur.execute("SELECT source, COUNT(*) FROM products GROUP BY source ORDER BY source")
    for src, c in cur.fetchall():
        print("   {:<12} {:>5} sản phẩm".format(src, c))
    conn.close()
    print("Đã nạp {} dòng vào MySQL {}.products".format(n, CFG["mysql_db"]))
    if n != len(rows):
        print("LỖI: số dòng MySQL ({}) khác CSV ({})".format(n, len(rows)))
        sys.exit(1)


if __name__ == "__main__":
    main()

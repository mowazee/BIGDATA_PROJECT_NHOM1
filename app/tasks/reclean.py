# -*- coding: utf-8 -*-
"""Làm sạch lại từ dataset/products_raw.csv mà KHÔNG cào lại (dùng đúng hàm process_and_save của nhóm).
Hữu ích khi sửa luật làm sạch, hoặc khi trang web bán hàng tạm thời chặn crawler."""
import csv
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "crawl"))
from scraper_main import process_and_save  # noqa: E402

RAW = os.path.join(ROOT, "dataset", "products_raw.csv")

with open(RAW, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.reader(f))[1:]
print("Đọc {} bản ghi thô từ dataset/products_raw.csv".format(len(rows)))
process_and_save([tuple(r) for r in rows if len(r) == 10])

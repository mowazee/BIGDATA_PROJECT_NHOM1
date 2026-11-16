# -*- coding: utf-8 -*-
"""Đọc kết quả MapReduce (mapreduce_code/results/MRx.txt) thành bảng pandas để vẽ biểu đồ."""
import os
import re

import pandas as pd

from core import RESULTS


def _lines(i):
    p = os.path.join(RESULTS, "MR{}.txt".format(i))
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [l.rstrip("\n").split("\t", 1) for l in f if "\t" in l]


def _num(s):
    s = str(s).replace(".", "").replace("d", "").replace("%", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def _fields(v):
    """'So_Luong:335 | Min:13.490.000' -> {'So_Luong': '335', 'Min': '13.490.000'}"""
    out = {}
    for part in v.split("|"):
        if ":" in part:
            k, val = part.split(":", 1)
            out[k.strip()] = val.strip()
    return out


def mr1():
    rows = []
    for k, v in _lines(1):
        src, brand = k.split("_", 1)
        rows.append({"Sàn": src, "Hãng": brand, "Số SP": int(v)})
    return pd.DataFrame(rows)


def mr2():
    rows = []
    for k, v in _lines(2):
        f = _fields(v)
        cat, brand = k.split("_", 1)
        rows.append({"Danh mục": cat, "Hãng": brand, "Số SP": int(f["So_Luong"]),
                     "Giá thấp nhất": _num(f["Min"]), "Giá cao nhất": _num(f["Max"]), "Giá TB": _num(f["TB"])})
    return pd.DataFrame(rows)


def mr3():
    rows = []
    for k, v in _lines(3):
        f = _fields(v)
        m = re.match(r"(\d+)\s*\(([\d.]+)%\)", f.get("Dang_Giam_Gia", ""))
        rows.append({"Sàn": k, "Số SP": int(f["So_SP"]), "Đang giảm giá": int(m.group(1)) if m else None,
                     "% SP đang giảm": float(m.group(2)) if m else None,
                     "Giảm TB (%)": float(f["Giam_TB"].rstrip("%")),
                     "Giảm TB SP có giảm (%)": float(f["Giam_TB_SP_Co_Giam"].rstrip("%"))})
    return pd.DataFrame(rows)


def mr4():
    rows = [{"Phân khúc": re.sub(r"^\d+_", "", k).replace("_", " "), "Số SP": int(v)} for k, v in _lines(4)]
    return pd.DataFrame(rows)


def _compare(i):
    rows = []
    for k, v in _lines(i):
        parts = k.split("|")
        f = _fields(v)
        prices = v.split("|")[-1]
        for item in prices.split(","):
            if "=" in item:
                src, price = item.split("=", 1)
                rows.append({"Mẫu máy": " ".join(parts[1:]).strip(), "Hãng": parts[0], "Sàn": src.strip(),
                             "Giá": _num(price), "Chênh lệch": _num(f.get("Chenh_Lech", 0))})
    return pd.DataFrame(rows)


def mr5():
    return _compare(5)


def mr9():
    return _compare(9)


def mr6():
    rows = []
    for k, v in _lines(6):
        f = _fields(v)
        ram, rom = k.split("_", 1)
        rows.append({"Cấu hình": "{} / {}".format(ram, rom), "RAM (GB)": int(ram.replace("GB", "")),
                     "ROM (GB)": int(rom.replace("GB", "")), "Số SP": int(f["So_Luong"]), "Giá TB": _num(f["Gia_TB"])})
    return pd.DataFrame(rows).sort_values(["RAM (GB)", "ROM (GB)"]) if rows else pd.DataFrame()


def mr7():
    rows = []
    for k, v in _lines(7):
        f = _fields(v)
        rows.append({"Hãng": k, "Số SP": int(f["So_SP"]), "Sao TB": float(f["Sao_TB"]),
                     "Sao TB (trọng số)": float(f["Sao_TB_Trong_So"]), "Tổng lượt đánh giá": int(f["Tong_Luot_DG"])})
    return pd.DataFrame(rows)


def mr8():
    rows = []
    for k, v in _lines(8):
        parts = [p.strip() for p in v.split("|")]
        rows.append({"Hãng": k, "Hạng": parts[0], "Số tiền giảm": _num(parts[1].split(":", 1)[1]),
                     "Sản phẩm": parts[2] if len(parts) > 2 else ""})
    return pd.DataFrame(rows)


def raw(i):
    return "\n".join("\t".join(x) for x in _lines(i))

# -*- coding: utf-8 -*-
"""Tách kết quả Spark từ log, lưu spark/results/SPARK_MRx.txt và đối chiếu từng dòng với MapReduce.
Thời gian MapReduce lấy từ YARN REST API (job Ecommerce_MRx gần nhất).
  python spark/compare.py spark/results/spark_log.txt
Thoát với mã 1 nếu có bài cho kết quả khác MapReduce."""
import csv
import io
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "spark", "results")
MR_RES = os.path.join(ROOT, "mapreduce_code", "results")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def parse_log(path):
    blocks, timing, cur = {}, {}, None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if line.startswith("###BEGIN "):
                cur = line.split()[1]
                blocks[cur] = []
            elif line.startswith("###END "):
                cur = None
            elif line.startswith("###TIMING "):
                for kv in line[len("###TIMING "):].split(";"):
                    if "=" in kv:
                        k, v = kv.split("=")
                        timing[k] = float(v)
            elif cur:
                blocks[cur].append(line)
    return blocks, timing


def yarn_times():
    """{MRx: giây} từ lần chạy gần nhất của job Ecommerce_MRx trên YARN."""
    try:
        with urllib.request.urlopen("http://localhost:8088/ws/v1/cluster/apps?limit=500", timeout=5) as r:
            apps = ((json.loads(r.read().decode("utf-8")).get("apps") or {}).get("app")) or []
    except Exception:
        return {}
    best = {}
    for a in apps:
        name = a.get("name", "")
        if name.startswith("Ecommerce_MR") and a.get("finalStatus") == "SUCCEEDED":
            task = name.replace("Ecommerce_", "")
            if task not in best or a["startedTime"] > best[task]["startedTime"]:
                best[task] = a
    return {k: v["elapsedTime"] / 1000.0 for k, v in best.items()}


def main():
    log = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RES, "spark_log.txt")
    blocks, timing = parse_log(log)
    if not blocks:
        print("LỖI: không tìm thấy kết quả Spark trong log", log)
        sys.exit(1)
    os.makedirs(RES, exist_ok=True)
    mr_t = yarn_times()
    rows, all_ok = [], True
    print("{:<5} {:>9} {:>10} {:>12} {:>12}  {}".format("Bài", "Số dòng", "Khớp MR?", "MapReduce(s)", "Spark(s)", "Ghi chú"))
    for task in sorted(blocks):
        lines = blocks[task]
        with open(os.path.join(RES, "SPARK_{}.txt".format(task)), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        mr_path = os.path.join(MR_RES, "{}.txt".format(task))
        note = ""
        if os.path.exists(mr_path):
            with open(mr_path, encoding="utf-8") as f:
                mr_lines = [l.rstrip("\r\n") for l in f if l.strip()]
            same = sorted(mr_lines) == sorted(lines)
            if not same:
                only_mr = sorted(set(mr_lines) - set(lines))[:3]
                only_sp = sorted(set(lines) - set(mr_lines))[:3]
                note = "MR có: {} | Spark có: {}".format(only_mr, only_sp)
        else:
            same, note = None, "chưa có kết quả MapReduce"
        all_ok = all_ok and same is not False
        mr_s, sp_s = mr_t.get(task), timing.get(task)
        rows.append({"bai": task, "so_dong": len(lines), "khop_mapreduce": {True: "Có", False: "KHÔNG", None: "–"}[same],
                     "mapreduce_giay": "" if mr_s is None else round(mr_s, 1),
                     "spark_giay": "" if sp_s is None else round(sp_s, 2),
                     "nhanh_hon_lan": round(mr_s / sp_s, 1) if mr_s and sp_s else ""})
        print("{:<5} {:>9} {:>10} {:>12} {:>12}  {}".format(
            task, len(lines), rows[-1]["khop_mapreduce"], rows[-1]["mapreduce_giay"], rows[-1]["spark_giay"], note))
    with open(os.path.join(RES, "so_sanh_mapreduce_spark.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    tot_mr = sum(mr_t.get(t, 0) for t in blocks)
    if "TOTAL" in timing and tot_mr:
        print("Tổng: MapReduce {:.0f}s ({} job YARN riêng) · Spark {:.0f}s (1 ứng dụng, gồm khởi động + đọc HDFS)".format(
            tot_mr, len(blocks), timing["TOTAL"]))
        rows.append({"bai": "TONG", "so_dong": sum(r["so_dong"] for r in rows), "khop_mapreduce": "",
                     "mapreduce_giay": round(tot_mr, 1), "spark_giay": round(timing["TOTAL"], 1),
                     "nhanh_hon_lan": round(tot_mr / timing["TOTAL"], 1)})
        with open(os.path.join(RES, "so_sanh_mapreduce_spark.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    print("Đã lưu spark/results/SPARK_MRx.txt và spark/results/so_sanh_mapreduce_spark.csv")
    print("KẾT LUẬN: " + ("kết quả Spark KHỚP 100% với MapReduce" if all_ok else "CÓ BÀI KHÔNG KHỚP – xem ghi chú"))
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()

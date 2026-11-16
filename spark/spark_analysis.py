# -*- coding: utf-8 -*-
"""
PHÂN TÍCH DỮ LIỆU BẰNG APACHE SPARK (PySpark) – so sánh với MapReduce
=====================================================================
Đọc CÙNG dữ liệu mà Sqoop đã import lên HDFS (/user/hadoop/hive/warehouse/products), làm lại 6 bài toán
tổng hợp của MapReduce bằng Spark DataFrame + Spark SQL, rồi:
  - ghi kết quả lên HDFS: /user/root/spark_output/SPARK_MRx  (KHÔNG ghi đè dữ liệu / kết quả MapReduce)
  - in kết quả ra màn hình (giữa các dòng ###BEGIN/###END) để máy Windows lưu vào spark/results/
  - đo thời gian từng bài

Kết quả được định dạng GIỐNG HỆT reducer.py để đối chiếu từng dòng với mapreduce_code/results/MRx.txt.
Phần tổng hợp (đếm, tổng, min, max) chạy phân tán trên Spark executor; driver chỉ định dạng vài chục dòng kết quả.

Chạy (trong container spark-master, xem spark/run_spark.sh):
  spark-submit --master spark://spark-master:7077 spark_analysis.py
Tương thích Python 3.7 (image bde2020/spark-master:3.0.0-hadoop3.2).
"""
import sys
import time

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (DoubleType, IntegerType, LongType, StringType, StructField, StructType)

HDFS = "hdfs://namenode:9000"
INPUT = HDFS + "/user/hadoop/hive/warehouse/products"
OUTPUT = HDFS + "/user/root/spark_output"
SOURCES = ["TGDD", "CellphoneS", "FPTShop"]

# Thứ tự cột của file Sqoop: theo bảng chữ cái, cố định bằng --columns (báo cáo mục 3.3.4), giống bảng Hive
SCHEMA = StructType([
    StructField("brand", StringType()), StructField("category", StringType()),
    StructField("clean_name", StringType()), StructField("discount_pct", DoubleType()),
    StructField("id", IntegerType()), StructField("original_price", DoubleType()),
    StructField("ram_gb", DoubleType()), StructField("rating", DoubleType()),
    StructField("raw_name", StringType()), StructField("review_count", DoubleType()),
    StructField("sale_price", DoubleType()), StructField("source", StringType()),
    StructField("storage_gb", DoubleType()),
])

TASKS = {
    "MR1": "Số sản phẩm theo Sàn & Thương hiệu",
    "MR2": "Giá Min / Max / TB theo Danh mục & Thương hiệu",
    "MR3": "% giảm giá trung bình theo Sàn",
    "MR4": "Số sản phẩm theo Phân khúc giá",
    "MR6": "Số lượng & giá TB theo cấu hình RAM-ROM",
    "MR7": "Điểm sao TB (trọng số lượt đánh giá) theo Thương hiệu",
}


# ---------- định dạng giống reducer.py ----------
def fmt_money(v):
    return "{:,}".format(int(v)).replace(",", ".")


def load(spark):
    """Đọc file text CSV của Sqoop, áp dụng đúng bộ lọc của mapper.py (đúng 13 cột, sàn hợp lệ, giá > 0)."""
    df = (spark.read.schema(SCHEMA).option("mode", "DROPMALFORMED").csv(INPUT)
          .where(F.col("source").isin(SOURCES))
          .where(F.col("sale_price") > 0)
          .dropna(subset=["ram_gb", "storage_gb", "original_price", "sale_price", "discount_pct", "rating",
                          "review_count"]))
    # mapper.py ép kiểu int(float(...)) cho các cột số nguyên
    for c in ("ram_gb", "storage_gb", "original_price", "sale_price", "review_count"):
        df = df.withColumn(c, F.col(c).cast(LongType()))
    return df


def mr1(df):
    rows = (df.groupBy("source", "brand").count()
            .select(F.concat_ws("_", "source", "brand").alias("k"), "count").collect())
    return [(r["k"], str(r["count"])) for r in rows]


def mr2(df):
    rows = (df.groupBy("category", "brand")
            .agg(F.count("*").alias("n"), F.min("sale_price").alias("mn"), F.max("sale_price").alias("mx"),
                 F.sum("sale_price").alias("s"))
            .collect())
    return [("{}_{}".format(r["category"], r["brand"]),
             "So_Luong:{} | Min:{} | Max:{} | TB:{}".format(r["n"], fmt_money(r["mn"]), fmt_money(r["mx"]),
                                                            fmt_money(r["s"] / r["n"]))) for r in rows]


def mr3(df):
    rows = (df.groupBy("source")
            .agg(F.count("*").alias("n"),
                 F.sum(F.when(F.col("discount_pct") > 0, 1).otherwise(0)).alias("nd"),
                 F.sum("discount_pct").alias("s"),
                 F.sum(F.when(F.col("discount_pct") > 0, F.col("discount_pct")).otherwise(0.0)).alias("sd"))
            .collect())
    out = []
    for r in rows:
        n, nd = r["n"], r["nd"]
        out.append((r["source"], "So_SP:{} | Dang_Giam_Gia:{} ({}%) | Giam_TB:{}% | Giam_TB_SP_Co_Giam:{}%".format(
            n, nd, round(100.0 * nd / n, 1), round(r["s"] / n, 2), round(r["sd"] / nd, 2) if nd else 0)))
    return out


def mr4(df, spark):
    # Viết bằng Spark SQL (minh họa truy vấn SQL trên Spark)
    df.createOrReplaceTempView("products")
    rows = spark.sql("""
        SELECT CASE WHEN sale_price < 7000000  THEN '1_Gia_Re_(<7Tr)'
                    WHEN sale_price <= 15000000 THEN '2_Tam_Trung_(7-15Tr)'
                    WHEN sale_price <= 25000000 THEN '3_Can_Cao_Cap_(15-25Tr)'
                    ELSE '4_Cao_Cap_(>25Tr)' END AS phan_khuc,
               COUNT(*) AS so_luong
        FROM products GROUP BY 1
    """).collect()
    return [(r["phan_khuc"], str(r["so_luong"])) for r in rows]


def mr6(df):
    rows = (df.where((F.col("ram_gb") > 0) & (F.col("storage_gb") > 0))
            .groupBy("ram_gb", "storage_gb")
            .agg(F.count("*").alias("n"), F.sum("sale_price").alias("s")).collect())
    return [("{}GB_{}GB".format(r["ram_gb"], r["storage_gb"]),
             "So_Luong:{} | Gia_TB:{}".format(r["n"], fmt_money(r["s"] / r["n"]))) for r in rows]


def mr7(df):
    rated = F.col("rating") > 0
    rows = (df.groupBy("brand")
            .agg(F.count("*").alias("n"),
                 F.sum(F.when(rated, 1).otherwise(0)).alias("nr"),
                 F.sum(F.when(rated, F.col("rating")).otherwise(0.0)).alias("sr"),
                 F.sum(F.when(rated, F.col("review_count")).otherwise(0)).alias("tot"),
                 F.sum(F.when(rated, F.col("rating") * F.col("review_count")).otherwise(0.0)).alias("srn"))
            .collect())
    out = []
    for r in rows:
        if r["nr"]:
            simple = r["sr"] / r["nr"]
            weighted = (r["srn"] / r["tot"]) if r["tot"] else simple
        else:
            simple = weighted = 0
        out.append((r["brand"], "So_SP:{} | SP_Co_Danh_Gia:{} | Sao_TB:{} | Sao_TB_Trong_So:{} | Tong_Luot_DG:{}".format(
            r["n"], r["nr"], round(simple, 2), round(weighted, 2), r["tot"])))
    return out


def main():
    if sys.version_info[0] < 3:
        sys.exit("LỖI: cần Python 3 (đặt PYSPARK_PYTHON=python3); Python 2 làm tròn số khác reducer.py")
    wanted = sys.argv[1].split(",") if len(sys.argv) > 1 else list(TASKS)
    spark = (SparkSession.builder.appName("Ecommerce_Spark_Analysis")
             .config("spark.sql.shuffle.partitions", "4")      # dữ liệu nhỏ: 4 partition là đủ
             .getOrCreate())
    spark.sparkContext.setLogLevel("WARN")

    t0 = time.time()
    df = load(spark).cache()
    total = df.count()                                       # action đầu tiên: đọc HDFS + cache
    print("Đọc {} dòng hợp lệ từ {} trong {:.2f} giây".format(total, INPUT, time.time() - t0))
    print("Spark {} · Python {} · master {} · {} partition đầu vào".format(
        spark.version, sys.version.split()[0], spark.sparkContext.master, df.rdd.getNumPartitions()))

    funcs = {"MR1": mr1, "MR2": mr2, "MR3": mr3, "MR4": lambda d: mr4(d, spark), "MR6": mr6, "MR7": mr7}
    timings = []
    for task in wanted:
        if task not in funcs:
            print("Bỏ qua {}: không có trong Spark".format(task))
            continue
        t = time.time()
        rows = sorted(funcs[task](df), key=lambda kv: kv[0].encode("utf-8"))   # sắp theo byte như Hadoop
        secs = time.time() - t
        timings.append((task, secs, len(rows)))
        # Lưu kết quả lên HDFS (thư mục riêng của Spark)
        (spark.createDataFrame(rows, ["k", "v"]).coalesce(1)
         .select(F.concat_ws("\t", "k", "v")).write.mode("overwrite").text(OUTPUT + "/SPARK_" + task))
        print("###BEGIN {}".format(task))
        for k, v in rows:
            print("{}\t{}".format(k, v))
        print("###END {}".format(task))
        print("{} – {}: {} dòng, {:.2f} giây".format(task, TASKS[task], len(rows), secs))

    print("###TIMING " + ";".join("{}={:.3f}".format(t, s) for t, s, _ in timings)
          + ";TOTAL={:.3f}".format(time.time() - t0))
    print("Tổng thời gian (kể cả đọc dữ liệu): {:.2f} giây".format(time.time() - t0))
    spark.stop()


if __name__ == "__main__":
    main()

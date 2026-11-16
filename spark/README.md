# Apache Spark – Phân tích dữ liệu và so sánh với MapReduce (công cụ ngoài chương trình)

Spark làm lại **6 bài toán tổng hợp** của MapReduce trên **cùng dữ liệu** Sqoop đã import lên HDFS. Sau đó:
1. **đối chiếu từng dòng** kết quả Spark với kết quả MapReduce, để chứng minh hai cách xử lý cho kết quả giống nhau;
2. **so sánh thời gian chạy** của hai cách.

```
MySQL ──Sqoop──► HDFS /user/hadoop/hive/warehouse/products
                        │
          ┌─────────────┴──────────────┐
          ▼                            ▼
   MapReduce trên YARN           Spark (spark-master + spark-worker)
   mapreduce_code/results/       HDFS /user/root/spark_output/SPARK_MRx
   MRx.txt                       spark/results/SPARK_MRx.txt
          └──────────► so sánh ◄───────┘
                spark/results/so_sanh_mapreduce_spark.csv
```

## Thành phần

| Thành phần | Phiên bản | Vai trò |
|---|---|---|
| `spark-master` | Spark 3.0.0 (Hadoop 3.2), image `bde2020/spark-master:3.0.0-hadoop3.2` | Quản lý cụm và chạy driver. UI: http://localhost:8080 |
| `spark-worker` | cùng phiên bản, image `bde2020/spark-worker:3.0.0-hadoop3.2` | Chạy executor: 2 core, 2 GB RAM. UI: http://localhost:8082 |
| PySpark | Python 3.7 | Ngôn ngữ viết job |

## Các bài toán

| Bài | Nội dung | Cách viết trên Spark |
|---|---|---|
| MR1 | Số sản phẩm theo Sàn & Thương hiệu | DataFrame `groupBy().count()` |
| MR2 | Giá Min / Max / TB theo Danh mục & Hãng | `groupBy().agg(min, max, sum, count)` |
| MR3 | % giảm giá trung bình theo Sàn | `agg` có điều kiện (`when`) |
| MR4 | Số sản phẩm theo Phân khúc giá | **Spark SQL** (`CASE WHEN … GROUP BY`) |
| MR6 | Số lượng & giá TB theo cấu hình RAM-ROM | `where` + `groupBy().agg()` |
| MR7 | Điểm sao TB có trọng số theo Hãng | `agg` có trọng số |

MR5, MR8 và MR9 (so khớp tên máy bằng regex, Top-N theo nhóm) không làm lại bằng Spark. Phần trình diễn chỉ tập trung vào các phép tổng hợp, là nơi so sánh hai engine rõ nhất.

## Cách chạy

**Cách 1 – trên app:** tab 🧰 **Công cụ khác** → **⚡ Apache Spark** → bấm **Chạy Spark và so sánh**.

**Cách 2 – bằng Git Bash, tại thư mục project:**
```bash
bash spark/run_spark.sh               # 6 bài
bash spark/run_spark.sh MR1,MR4       # chỉ chạy vài bài
```

Script làm 4 bước:
1. Bật `spark-worker` nếu chưa chạy. Chỉ bật riêng service này, không khởi động lại service khác.
2. Chép `spark_analysis.py` vào `spark-master`.
3. Chạy `spark-submit --master spark://spark-master:7077`.
4. `compare.py` lưu kết quả và đối chiếu với `mapreduce_code/results/MRx.txt`.

## Kết quả lưu ở đâu

| File | Nội dung |
|---|---|
| `spark/results/SPARK_MRx.txt` | Kết quả Spark, cùng định dạng `key<TAB>value` như MapReduce |
| `spark/results/so_sanh_mapreduce_spark.csv` | Bảng so sánh: số dòng, khớp hay không, thời gian, số lần nhanh hơn |
| `spark/results/spark_log.txt` | Log lần chạy gần nhất |
| HDFS `/user/root/spark_output/SPARK_MRx` | Kết quả Spark trên HDFS |

## Đọc bảng so sánh thời gian cho đúng

- **MapReduce:** thời gian lấy từ YARN. Mỗi bài là **một job riêng**, và mỗi job phải khởi động container ApplicationMaster, mapper, reducer, rồi ghi kết quả trung gian xuống đĩa.
- **Spark (từng bài):** tính **sau khi** dữ liệu đã được đọc từ HDFS và `cache()` trong RAM. Các bài sau dùng lại dữ liệu trong bộ nhớ, không đọc lại HDFS.
- **Spark (tổng):** đã gồm cả khởi động ứng dụng (xin executor) và đọc HDFS. Đây là con số công bằng để so với tổng của MapReduce.

Spark nhanh hơn chủ yếu nhờ ba điều:
1. **Xử lý trong bộ nhớ:** cache dữ liệu, không ghi kết quả trung gian xuống đĩa giữa các bước.
2. **Một ứng dụng chạy nhiều bài:** chỉ xin tài nguyên một lần.
3. **Tối ưu truy vấn:** bộ tối ưu Catalyst lập kế hoạch thực thi cho DataFrame và Spark SQL.

Với dữ liệu nhỏ (khoảng 1.144 dòng), phần lớn thời gian của cả hai bên là **chi phí khởi động**, chứ không phải thời gian tính toán.

## Ghi chú kỹ thuật

- **Bắt buộc Python 3.** Image bde2020 có cả Python 2.7 và 3.7, và PySpark mặc định dùng **Python 2**. Khi đó `round(0, 2)` trả về `0.0` thay vì `0`, làm bài MR7 lệch so với MapReduce. Phép đối chiếu đã phát hiện ra lỗi này. `run_spark.sh` đặt `PYSPARK_PYTHON=python3` cho cả driver lẫn executor, và `spark_analysis.py` dừng ngay nếu bị chạy bằng Python 2.
- **Định dạng kết quả giống `reducer.py`:** cùng kiểu số, cùng làm tròn, sắp xếp theo byte như Hadoop. Nhờ vậy có thể so sánh từng dòng.
- **`spark.driver.host=spark-master`:** executor trên `spark-worker` cần địa chỉ này để kết nối ngược về driver.
- **Không ảnh hưởng chức năng khác:** Spark chỉ **đọc** dữ liệu Sqoop và ghi vào thư mục riêng. Không sửa dữ liệu MySQL, HDFS, Hive hay kết quả MapReduce.

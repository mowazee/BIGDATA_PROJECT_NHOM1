#!/bin/bash
# Chạy job PySpark trên cụm Spark (spark-master + spark-worker), rồi đối chiếu kết quả với MapReduce.
#   Cách chạy (Git Bash, tại thư mục project, cụm đang chạy):  bash spark/run_spark.sh
#   Chỉ chạy vài bài:                                          bash spark/run_spark.sh MR1,MR4
# Không ghi đè dữ liệu hay kết quả MapReduce: Spark ghi vào HDFS /user/root/spark_output và spark/results/.
set -e
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."
PY=${PYTHON:-python}
TASKS=${1:-MR1,MR2,MR3,MR4,MR6,MR7}
mkdir -p spark/results

echo "=== [1/4] Bật Spark Worker (nếu chưa chạy) ==="
docker compose up -d --no-deps spark-worker 2>&1 | grep -v obsolete || true
for i in $(seq 1 30); do
  n=$(curl -s http://localhost:8080/json/ | grep -c '"state" : "ALIVE"' || true)
  [ "$n" -ge 1 ] && break; sleep 2
done
echo "    -> Worker ALIVE: $n"

echo "=== [2/4] Chép spark_analysis.py vào spark-master ==="
docker cp spark/spark_analysis.py spark-master:/tmp/spark_analysis.py

echo "=== [3/4] spark-submit lên spark://spark-master:7077 ==="
# Image bde2020 có cả Python 2.7 và 3.7, mặc định PySpark dùng Python 2 -> bắt buộc dùng python3
# cho cả driver (spark-master) lẫn executor (spark-worker).
docker exec -e PYSPARK_PYTHON=python3 -e PYSPARK_DRIVER_PYTHON=python3 spark-master /spark/bin/spark-submit \
  --master spark://spark-master:7077 \
  --conf spark.driver.host=spark-master \
  --conf spark.pyspark.python=python3 --conf spark.pyspark.driver.python=python3 \
  --executor-memory 1g --total-executor-cores 2 \
  --conf spark.ui.showConsoleProgress=false \
  /tmp/spark_analysis.py "$TASKS" 2>&1 \
  | grep -vE "^[0-9/]+ [0-9:]+ (INFO|WARN) |NativeCodeLoader|log4j" | tee spark/results/spark_log.txt

echo "=== [4/4] Lưu kết quả và đối chiếu với MapReduce ==="
"$PY" spark/compare.py spark/results/spark_log.txt

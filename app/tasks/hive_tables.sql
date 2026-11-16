-- Tạo kho dữ liệu Hive trỏ vào thư mục HDFS mà Sqoop vừa import (bảng EXTERNAL: xóa bảng không xóa dữ liệu).
-- Thứ tự cột theo bảng chữ cái, đúng với tham số --columns của Sqoop (báo cáo mục 3.3.4 – 3.3.5).
CREATE DATABASE IF NOT EXISTS ecommerce_warehouse;
USE ecommerce_warehouse;
DROP TABLE IF EXISTS products_hive;
CREATE EXTERNAL TABLE products_hive (
  brand STRING, category STRING, clean_name STRING, discount_pct DOUBLE, id INT,
  original_price DOUBLE, ram_gb INT, rating DOUBLE, raw_name STRING,
  review_count INT, sale_price DOUBLE, source STRING, storage_gb INT)
ROW FORMAT DELIMITED FIELDS TERMINATED BY ','
STORED AS TEXTFILE LOCATION '/user/hadoop/hive/warehouse/products';
SELECT source, COUNT(*) AS so_sp, CAST(AVG(sale_price) AS BIGINT) AS gia_tb
FROM products_hive GROUP BY source;

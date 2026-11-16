# Bảng điều khiển Big Data (Streamlit) – Nhóm 1

Ứng dụng web điều khiển toàn bộ pipeline của đồ án bằng nút bấm, xem log trực tiếp, kiểm tra dữ liệu giữa các tầng và vẽ biểu đồ kết quả MapReduce.

```
Website (TGDD, CellphoneS, FPT Shop)
   │  ① Thu thập: Selenium crawl → làm sạch → lọc giá bất thường → nạp MySQL
   ▼
MySQL ecommerce_db.products
   │  ② Đưa lên Hadoop: Sqoop import → HDFS → bảng Hive products_hive
   ▼
HDFS /user/hadoop/hive/warehouse/products
   │  ③ Phân tích: 9 bài MapReduce (Hadoop Streaming, Python) trên YARN
   ▼
mapreduce_code/results/MR1..MR9.txt  →  biểu đồ trong app
```

## Cách chạy

1. Nhấp đúp **`chay_dashboard.bat`** ở thư mục `D:\BIGDATA\repo`. Trình duyệt sẽ mở http://localhost:8501.
   Có thể chạy bằng lệnh: `.venv\Scripts\streamlit run app\app.py`
2. Nếu thanh bên báo Docker chưa chạy, bấm **▶ Bật cụm**. App tự mở Docker Desktop, chạy `docker compose up -d` và cài python3 cho Hadoop. Lần đầu mất khoảng 1–2 phút.
3. Ở tab **🚀 Pipeline**, bấm từng bước ① ② ③ hoặc **⚡ Chạy toàn bộ pipeline**.

## Các tab

| Tab | Chức năng |
|---|---|
| 🚀 Pipeline | Sơ đồ số dòng ở từng tầng (viền xanh = khớp, đỏ = lệch). Ba bước ① ② ③, log chạy trực tiếp, danh sách job YARN gần đây |
| 📊 Kết quả MapReduce | Biểu đồ tương tác cho MR1–MR9, xem được dữ liệu gốc của từng bài |
| 🗃️ Dữ liệu & Truy vấn | Lọc và tải dữ liệu sạch. Ô gõ SQL chạy thẳng trên MySQL hoặc HiveQL trên Hive |
| 🧰 Công cụ khác | CRUD MySQL, CRUD Hive, demo Kafka, **Spark so sánh với MapReduce** (xem `spark/README.md`), cấu hình Zeppelin, sao lưu và phục hồi MySQL + HDFS |
| 🕘 Lịch sử chạy | Mọi lần chạy: thời gian, kết quả, kết quả kiểm tra dữ liệu, log đầy đủ (dùng làm minh chứng trong báo cáo) |

## Bước ① – hai chế độ

- **Cào mới từ website**: mở Chrome và cào các sàn đã chọn.
  - Chế độ đầy đủ khoảng 120 sản phẩm/sàn, mất 30–60 phút.
  - **Chạy thử nhanh** chỉ lấy 10 sản phẩm/sàn để kiểm tra crawler.
- **Làm sạch lại từ file thô đã cào**: dùng `dataset/products_raw.csv` có sẵn, không cần mạng. Dùng khi sửa luật làm sạch, hoặc khi website tạm chặn crawler.

Trước khi ghi đè, bước ① tự sao lưu 3 file CSV hiện có vào `dataset/_ban_cu/<thời gian>/`.

## Kiểm tra chất lượng dữ liệu (tự động sau mỗi bước)

| Bước | Điều kiện để báo thành công |
|---|---|
| ① | Số dòng CSV sạch = số dòng MySQL |
| ② | Số dòng MySQL = số dòng trên HDFS, và thứ tự cột trên HDFS đúng thiết kế của nhóm (theo chữ cái: `brand, category, clean_name, …`) |
| ③ | Mọi bài MR đã chọn đều có file kết quả mới và không rỗng |

## Cấu trúc thư mục

```
app/
├── app.py              # Giao diện Streamlit
├── core.py             # Chạy lệnh + log trực tiếp, trạng thái cụm, đếm dòng, lịch sử chạy
├── pipeline.py         # Định nghĩa các bước ① ② ③ và công cụ (CRUD, Kafka, sao lưu)
├── results.py          # Đọc MR1..MR9.txt thành bảng để vẽ biểu đồ
├── tasks/
│   ├── load_mysql.py   # Nạp products_cleaned.csv vào MySQL (giữ nguyên id)
│   ├── reclean.py      # Làm sạch lại từ products_raw.csv, không cào
│   └── hive_tables.sql # Tạo database và bảng Hive products_hive
└── runs/               # Lịch sử và log từng lần chạy (tự sinh)
```

## Cấu hình

Mặc định dùng MySQL `root/root`, Docker ở `D:\BIGDATA\Docker`, Git Bash ở `C:\Program Files\Git`.
Muốn đổi thì tạo file `app/config.json` và chỉ ghi các khóa cần đổi, ví dụ:

```json
{ "mysql_password": "matkhaumoi", "docker_bin": "C:\\Program Files\\Docker\\Docker\\resources\\bin" }
```

## Ghi chú kỹ thuật

- **Sqoop import vào thư mục tạm rồi thay file.** Chức năng sao lưu bật HDFS snapshot trên thư mục `products`, nên Sqoop không xóa được thư mục này bằng `--delete-target-dir`. Cách import qua thư mục tạm giữ nguyên các snapshot cũ.
- **Sqoop được chỉ định `--columns` rõ ràng, theo thứ tự chữ cái** (đúng báo cáo mục 3.3.4). Thứ tự cột của Sqoop có thể thay đổi giữa các lần import, nên phải cố định để bảng Hive `products_hive` và Spark luôn đọc đúng cột. `mapper.py` tự nhận dạng được cả hai thứ tự.
- **Dấu phẩy trong dữ liệu được thay bằng khoảng trắng khi nạp MySQL.** Sqoop xuất file CSV không có dấu ngoặc kép, nên dấu phẩy trong tên sản phẩm sẽ làm lệch cột.
- **App chỉ mở ở `localhost`.** Máy khác trong mạng không truy cập được, vì app chạy lệnh trên máy này.

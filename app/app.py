# -*- coding: utf-8 -*-
"""
BẢNG ĐIỀU KHIỂN BIG DATA – NHÓM 1
Thu thập (crawl + làm sạch + MySQL) -> Hadoop (Sqoop -> HDFS -> Hive) -> MapReduce trên YARN -> Biểu đồ

Chạy:  .venv\\Scripts\\streamlit run app\\app.py      (hoặc nhấp đúp chay_dashboard.bat)
"""
import io
import os
import subprocess
import sys
import time

import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402
import pipeline as pl  # noqa: E402
import results as R  # noqa: E402

st.set_page_config(page_title="Big Data Nhóm 1 – Bảng điều khiển", page_icon="🐘", layout="wide")

st.markdown("""
<style>
.block-container {padding-top: 1.6rem;}
.flow {display:flex; gap:.5rem; align-items:stretch; flex-wrap:wrap; margin:.2rem 0 1rem 0;}
.node {flex:1; min-width:150px; border-radius:12px; padding:.7rem .9rem; border:1px solid rgba(128,128,128,.25);
       background:rgba(128,128,128,.06);}
.node .t {font-size:.78rem; opacity:.7; text-transform:uppercase; letter-spacing:.04em;}
.node .v {font-size:1.45rem; font-weight:700; margin-top:.1rem;}
.node .s {font-size:.78rem; opacity:.75;}
.node.ok {border-color:#22c55e; background:rgba(34,197,94,.08);}
.node.bad {border-color:#ef4444; background:rgba(239,68,68,.08);}
.arrow {align-self:center; font-size:1.3rem; opacity:.5;}
.pill {display:inline-block; padding:.05rem .5rem; border-radius:99px; font-size:.75rem; font-weight:600;}
.pill.ok {background:rgba(34,197,94,.18); color:#16a34a;} .pill.bad {background:rgba(239,68,68,.18); color:#dc2626;}
.pill.idle {background:rgba(128,128,128,.18);}
</style>
""", unsafe_allow_html=True)

COLORS = {"TGDD": "#f5b800", "CellphoneS": "#d70018", "FPTShop": "#2563eb"}


def vnd(x):
    return "{:,.0f} đ".format(x).replace(",", ".") if pd.notna(x) else "–"


# ===========================================================================
# Chạy một bước pipeline, log hiện trực tiếp
# ===========================================================================
def run_step(step_name, cmds, check=None, label=None):
    """cmds: [(mô tả, lệnh, env bổ sung[, file stdin])]. Trả về True nếu thành công."""
    started = core.now()
    lines = []
    ok = True
    with st.status(label or step_name, expanded=True) as status:
        box = st.empty()

        def on_line(line):
            lines.append(line)
            box.code("\n".join(lines[-300:]), language="log")

        for item in cmds:
            if callable(item):                  # bước Python (vd: bật Docker Desktop)
                if not item(on_line):
                    ok = False
                    break
                continue
            title, cmd, extra = item[0], item[1], item[2]
            stdin_file = item[3] if len(item) > 3 else None
            on_line("▶ " + title)
            code = core.run_cmd(cmd, on_line, stdin_file=stdin_file, extra_env=extra)
            if code != 0:
                on_line("✖ Lỗi (mã thoát {}) ở bước: {}".format(code, title))
                ok = False
                break
            on_line("✔ Xong: " + title)

        checks = {}
        if ok and check:
            checks, good = check(started) if check.__code__.co_argcount else check()
            on_line("Kiểm tra dữ liệu: " + ", ".join("{}={}".format(k, v) for k, v in checks.items()))
            if not good:
                on_line("✖ Kiểm tra chất lượng dữ liệu KHÔNG đạt (số dòng giữa các tầng lệch nhau)")
                ok = False
        secs = core.now() - started
        core.save_run(step_name, ok, secs, lines, checks)
        status.update(label="{} {} – {:.0f} giây".format("✅" if ok else "❌", label or step_name, secs),
                      state="complete" if ok else "error", expanded=not ok)
    return ok


def last_run(step):
    for r in core.read_history():
        if r["step"] == step:
            return r
    return None


# ===========================================================================
# Thanh bên: trạng thái cụm
# ===========================================================================
@st.cache_data(ttl=10, show_spinner=False)
def cluster_snapshot():
    return core.containers(), core.hdfs_info(), core.zeppelin_hive_ok()


with st.sidebar:
    st.markdown("## 🐘 Cụm Hadoop")
    cts, hdfs, zep_ok = cluster_snapshot()
    if cts is None:
        st.error("Docker chưa chạy. Hãy mở **Docker Desktop** rồi bấm Làm mới.")
    else:
        up = sum(1 for s in core.SERVICES if cts.get(s, {}).get("state") == "running")
        st.progress(up / len(core.SERVICES), text="{}/{} dịch vụ đang chạy".format(up, len(core.SERVICES)))
        with st.expander("Chi tiết dịch vụ", expanded=up < len(core.SERVICES)):
            for s in core.SERVICES:
                info = cts.get(s)
                icon = "🟢" if info and info["state"] == "running" else "🔴"
                st.markdown("{} `{}` <span style='opacity:.6;font-size:.8rem'>{}</span>".format(
                    icon, s, info["status"] if info else "chưa tạo"), unsafe_allow_html=True)
    if zep_ok is False:
        st.warning("Zeppelin thiếu interpreter **hive** (notebook sẽ báo *Interpreter hive not found*). "
                   "Vào tab 🧰 Công cụ khác → **Cấu hình Zeppelin**.")
    if hdfs:
        st.metric("HDFS trống", "{:.1f} GB".format(hdfs["free_gb"]),
                  "{} DataNode · {} file".format(hdfs["live_dn"], hdfs["files"]), delta_color="off")
    c1, c2 = st.columns(2)
    if c1.button("▶ Bật cụm", width="stretch"):
        run_step("cluster_up", pl.tool_cluster("up"), label="Khởi động cụm")
        st.cache_data.clear()
    if c2.button("⏹ Tắt cụm", width="stretch"):
        run_step("cluster_stop", pl.tool_cluster("stop"), label="Tắt cụm")
        st.cache_data.clear()
    if st.button("🔄 Làm mới trạng thái", width="stretch"):
        st.cache_data.clear()
        st.rerun()
    st.markdown("### 🌐 Giao diện web")
    for name, url in core.WEB_UIS:
        st.markdown("- [{}]({})".format(name, url))

# ===========================================================================
st.title("Thị trường điện thoại – Pipeline Big Data")
st.caption("Nhóm 1 · TGDD · CellphoneS · FPT Shop  →  MySQL  →  Sqoop  →  HDFS / Hive  →  MapReduce (YARN)")

tab_run, tab_res, tab_data, tab_tools, tab_hist = st.tabs(
    ["🚀 Pipeline", "📊 Kết quả MapReduce", "🗃️ Dữ liệu & Truy vấn", "🧰 Công cụ khác", "🕘 Lịch sử chạy"])

# ===========================================================================
# TAB 1: PIPELINE
# ===========================================================================
with tab_run:
    @st.cache_data(ttl=120, show_spinner="Đang đếm số dòng ở từng tầng…")
    def layer_counts():
        return (core.count_csv("products_raw.csv"), core.count_csv("products_cleaned.csv"),
                core.count_mysql(), core.count_hdfs(),
                sum(1 for i in pl.MR_TASKS if core.mr_result_time(i)))

    raw_n, clean_n, my_n, hdfs_n, mr_n = layer_counts()

    def node(title, value, sub, good=None):
        cls = "" if good is None else ("ok" if good else "bad")
        v = "–" if value is None else ("{:,}".format(value).replace(",", ".") if isinstance(value, int) else value)
        return "<div class='node {}'><div class='t'>{}</div><div class='v'>{}</div><div class='s'>{}</div></div>".format(
            cls, title, v, sub)

    st.markdown("<div class='flow'>" + "<div class='arrow'>➜</div>".join([
        node("① CSV thô", raw_n, "dataset/products_raw.csv"),
        node("① CSV sạch", clean_n, "sau làm sạch + lọc giá", clean_n is not None),
        node("① MySQL", my_n, "ecommerce_db.products", my_n is not None and my_n == clean_n),
        node("② HDFS / Hive", hdfs_n, "Sqoop import", hdfs_n is not None and hdfs_n == my_n),
        node("③ MapReduce", "{}/9".format(mr_n), "kết quả MR1–MR9", mr_n == 9),
    ]) + "</div>", unsafe_allow_html=True)
    st.caption("Viền xanh = số dòng khớp với tầng trước · viền đỏ = lệch, cần chạy lại bước đó.")

    def step_header(n, title, step):
        r = last_run(step)
        pill = ("<span class='pill {}'>{} · {}</span>".format("ok" if r["ok"] else "bad",
                                                              "Thành công" if r["ok"] else "Lỗi", r["time"])
                if r else "<span class='pill idle'>Chưa chạy</span>")
        st.markdown("#### {} {} &nbsp; {}".format(n, title, pill), unsafe_allow_html=True)

    col1, col2, col3 = st.columns(3, gap="medium")
    with col1, st.container(border=True):
        step_header("①", "Thu thập dữ liệu", "collect")
        st.caption("Cào → làm sạch → lọc giá bất thường → nạp MySQL")
        mode = st.radio("Nguồn", ["Cào mới từ website", "Làm sạch lại từ file thô đã cào"], key="mode", index=1,
                        help="'Làm sạch lại' dùng dataset/products_raw.csv có sẵn, không mở trình duyệt.")
        if mode == "Cào mới từ website":
            sites = st.multiselect("Sàn", ["TGDD", "CellphoneS", "FPTShop"], ["TGDD", "CellphoneS", "FPTShop"])
            quick = st.toggle("Chạy thử nhanh (10 SP/sàn, ~3–4 phút)", value=False)
            max_p, max_c = (10, 2) if quick else (120, 15)
            st.caption("Chế độ đầy đủ: ~{} SP/sàn, có thể mất 30–60 phút. Chrome sẽ tự mở.".format(max_p)
                       if not quick else "Chỉ để kiểm tra; ít dữ liệu nên MapReduce sẽ có ít kết quả.")
        btn1 = st.button("Chạy bước ①", type="primary", width="stretch", key="b1")
    with col2, st.container(border=True):
        step_header("②", "Đưa lên Hadoop", "hadoop")
        st.caption("Sqoop import MySQL → HDFS, tạo bảng Hive `products_hive`")
        st.code("sqoop import --table products\n  --target-dir " + core.CFG["hdfs_products_dir"], language="bash")
        btn2 = st.button("Chạy bước ②", type="primary", width="stretch", key="b2")
    with col3, st.container(border=True):
        step_header("③", "Phân tích MapReduce", "mapreduce")
        st.caption("Hadoop Streaming (Python) trên YARN")
        tasks = st.multiselect("Bài toán", list(pl.MR_TASKS), list(pl.MR_TASKS),
                               format_func=lambda i: "MR{} – {}".format(i, pl.MR_TASKS[i]))
        btn3 = st.button("Chạy bước ③", type="primary", width="stretch", key="b3", disabled=not tasks)

    run_all = st.button("⚡ Chạy toàn bộ pipeline ① → ② → ③", width="stretch")
    st.caption("Lưu ý: đừng đóng tab hoặc bấm nút khác khi đang chạy. Bước nào lỗi, pipeline dừng tại đó.")

    def do1():
        if mode == "Cào mới từ website":
            if not sites:
                st.warning("Chọn ít nhất 1 sàn.")
                return False
            cmds = pl.step_collect("crawl", sites, max_p, max_c)
        else:
            cmds = pl.step_collect("reclean")
        return run_step("collect", cmds, pl.check_collect, "① Thu thập dữ liệu")

    def do2():
        return run_step("hadoop", pl.step_hadoop(), pl.check_hadoop, "② Đưa lên Hadoop (Sqoop → HDFS → Hive)")

    def do3():
        return run_step("mapreduce", pl.step_mapreduce(tasks), lambda s: pl.check_mapreduce(tasks, s),
                        "③ MapReduce trên YARN")

    done = False
    if btn1:
        done = do1() or True
    if btn2:
        done = do2() or True
    if btn3:
        done = do3() or True
    if run_all:
        done = (do1() and do2() and do3()) or True
    if done:
        st.cache_data.clear()
        st.button("🔄 Cập nhật số liệu và biểu đồ", on_click=lambda: None)

    with st.expander("📈 Job gần đây trên YARN", expanded=False):
        apps = core.yarn_apps()
        if apps:
            st.dataframe(pd.DataFrame(apps), hide_index=True, width="stretch")
        else:
            st.info("Chưa kết nối được YARN (http://localhost:8088).")

# ===========================================================================
# TAB 2: KẾT QUẢ MAPREDUCE
# ===========================================================================
with tab_res:
    df1 = R.mr1()
    if df1.empty:
        st.info("Chưa có kết quả MapReduce. Hãy chạy bước ③.")
    else:
        df3, df4, df7, df2 = R.mr3(), R.mr4(), R.mr7(), R.mr2()
        k = st.columns(4)
        k[0].metric("Tổng sản phẩm", "{:,}".format(int(df1["Số SP"].sum())).replace(",", "."))
        k[1].metric("Số thương hiệu", df1["Hãng"].nunique())
        if not df2.empty:
            avg = (df2["Giá TB"] * df2["Số SP"]).sum() / df2["Số SP"].sum()
            k[2].metric("Giá bán TB", "{:.1f} triệu".format(avg / 1e6))
        if not df3.empty:
            k[3].metric("SP đang giảm giá", "{:.0f}%".format(df3["Đang giảm giá"].sum() / df3["Số SP"].sum() * 100))
        st.caption("Cập nhật kết quả lúc: " + (core.mr_result_time(1) or "–"))

        st.subheader("MR1 · Số sản phẩm theo Sàn & Thương hiệu")
        fig = px.bar(df1, x="Hãng", y="Số SP", color="Sàn", color_discrete_map=COLORS, barmode="stack")
        fig.update_xaxes(categoryorder="total descending")
        st.plotly_chart(fig, width="stretch")

        a, b = st.columns(2)
        with a:
            st.subheader("MR3 · Mức giảm giá theo Sàn")
            m = df3.melt(id_vars="Sàn", value_vars=["Giảm TB (%)", "Giảm TB SP có giảm (%)", "% SP đang giảm"])
            st.plotly_chart(px.bar(m, x="variable", y="value", color="Sàn", barmode="group",
                                   color_discrete_map=COLORS, labels={"variable": "", "value": "%"}),
                            width="stretch")
        with b:
            st.subheader("MR4 · Phân khúc giá")
            st.plotly_chart(px.pie(df4, names="Phân khúc", values="Số SP", hole=.5), width="stretch")

        st.subheader("MR2 · Khoảng giá theo Thương hiệu")
        d2 = df2.sort_values("Giá TB")
        fig = px.scatter(d2, x="Giá TB", y="Hãng", size="Số SP",
                         error_x=d2["Giá cao nhất"] - d2["Giá TB"], error_x_minus=d2["Giá TB"] - d2["Giá thấp nhất"])
        fig.update_layout(height=480, xaxis_tickformat=",.0f")
        st.plotly_chart(fig, width="stretch")

        a, b = st.columns(2)
        with a:
            st.subheader("MR6 · Cấu hình RAM / ROM")
            d6 = R.mr6()
            st.plotly_chart(px.scatter(d6, x="ROM (GB)", y="RAM (GB)", size="Số SP", color="Giá TB",
                                       hover_name="Cấu hình", log_x=True, color_continuous_scale="Viridis"),
                            width="stretch")
        with b:
            st.subheader("MR7 · Đánh giá theo Thương hiệu")
            st.plotly_chart(px.scatter(df7, x="Tổng lượt đánh giá", y="Sao TB (trọng số)", size="Số SP",
                                       text="Hãng", log_x=True).update_traces(textposition="top center"),
                            width="stretch")

        st.subheader("MR8 · Top sản phẩm giảm nhiều tiền nhất")
        d8 = R.mr8()
        brand = st.selectbox("Hãng", sorted(d8["Hãng"].unique()), key="mr8b")
        st.dataframe(d8[d8["Hãng"] == brand].assign(**{"Số tiền giảm": lambda d: d["Số tiền giảm"].map(vnd)}),
                     hide_index=True, width="stretch")

        st.subheader("MR5 / MR9 · So sánh giá cùng một máy giữa các sàn")
        which = st.radio("Mức so sánh", ["MR5 – cùng ROM", "MR9 – cùng ROM và cùng màu"], horizontal=True)
        dc = R.mr5() if which.startswith("MR5") else R.mr9()
        top = (dc.drop_duplicates("Mẫu máy").sort_values("Chênh lệch", ascending=False))
        n = st.slider("Số mẫu máy chênh lệch lớn nhất", 5, 40, 15)
        sel = dc[dc["Mẫu máy"].isin(top["Mẫu máy"].head(n))]
        fig = px.bar(sel, y="Mẫu máy", x="Giá", color="Sàn", barmode="group", orientation="h",
                     color_discrete_map=COLORS, hover_data=["Chênh lệch"])
        fig.update_layout(height=max(400, n * 34), yaxis={"categoryorder": "array",
                                                          "categoryarray": list(top["Mẫu máy"].head(n))[::-1]},
                          xaxis_tickformat=",.0f")
        st.plotly_chart(fig, width="stretch")

        with st.expander("Xem dữ liệu gốc của từng bài"):
            i = st.selectbox("Bài", list(pl.MR_TASKS), format_func=lambda i: "MR{} – {}".format(i, pl.MR_TASKS[i]))
            st.code(R.raw(i) or "(trống)", language="text")

# ===========================================================================
# TAB 3: DỮ LIỆU & TRUY VẤN
# ===========================================================================
EXAMPLES = {
    "MySQL": "SELECT source, brand, COUNT(*) AS so_sp, ROUND(AVG(sale_price)) AS gia_tb\n"
             "FROM products GROUP BY source, brand ORDER BY so_sp DESC LIMIT 20;",
    "Hive": "SELECT brand, COUNT(*) AS so_sp, CAST(AVG(sale_price) AS BIGINT) AS gia_tb\n"
            "FROM ecommerce_warehouse.products_hive GROUP BY brand ORDER BY so_sp DESC",
}

with tab_data:
    st.subheader("Dữ liệu sạch (dataset/products_cleaned.csv)")
    p = os.path.join(core.DATASET, "products_cleaned.csv")
    if os.path.exists(p):
        df = pd.read_csv(p, encoding="utf-8-sig")
        f1, f2, f3 = st.columns([1, 1, 2])
        src = f1.multiselect("Sàn", sorted(df["source"].unique()))
        br = f2.multiselect("Hãng", sorted(df["brand"].unique()))
        q = f3.text_input("Tìm theo tên", placeholder="vd: iphone 17 pro")
        v = df
        if src:
            v = v[v["source"].isin(src)]
        if br:
            v = v[v["brand"].isin(br)]
        if q:
            v = v[v["clean_name"].str.contains(q, case=False, na=False)]
        st.caption("{} / {} dòng".format(len(v), len(df)))
        st.dataframe(v, hide_index=True, width="stretch", height=320,
                     column_config={"sale_price": st.column_config.NumberColumn("sale_price", format="%d đ"),
                                    "original_price": st.column_config.NumberColumn("original_price", format="%d đ")})
        st.download_button("⬇ Tải CSV đang lọc", v.to_csv(index=False).encode("utf-8-sig"),
                           "products_filtered.csv", "text/csv")

    st.divider()
    st.subheader("Truy vấn trực tiếp MySQL / Hive")
    engine = st.radio("Hệ thống", ["MySQL", "Hive"], horizontal=True, key="engine")
    sql = st.text_area("Câu lệnh", EXAMPLES[engine], height=110, key="sql_" + engine)
    if engine == "Hive":
        st.caption("Hive chạy truy vấn bằng MapReduce trên YARN nên mất 15–40 giây.")
    if st.button("Chạy truy vấn", type="primary"):
        t0 = time.time()
        try:
            if engine == "MySQL":
                conn = core.mysql_conn()
                cur = conn.cursor()
                cur.execute(sql)
                if cur.description:
                    out = pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description])
                else:
                    conn.commit()
                    out = pd.DataFrame([{"Số dòng bị ảnh hưởng": cur.rowcount}])
                conn.close()
            else:
                with st.spinner("Hive đang chạy…"):
                    code, txt = core.capture(core.dexec(
                        "hive-server", "beeline -u jdbc:hive2://localhost:10000 --silent=true "
                                       "--outputformat=csv2 --showHeader=true -e \"{}\" 2>/dev/null".format(
                                           sql.replace('"', '\\"'))), timeout=300)
                if code != 0 or not txt.strip():
                    raise RuntimeError(txt or "Hive không trả kết quả")
                import re
                txt = "\n".join(re.sub(r"^\d+: jdbc:hive2://\S+>\s*", "", l.strip()) for l in txt.splitlines()
                                if re.sub(r"^\d+: jdbc:hive2://\S+>\s*", "", l.strip()))
                out = pd.read_csv(io.StringIO(txt))
            st.success("{} dòng · {:.1f} giây".format(len(out), time.time() - t0))
            st.dataframe(out, hide_index=True, width="stretch")
        except Exception as ex:
            st.error("Lỗi: {}".format(ex))

# ===========================================================================
# TAB 4: CÔNG CỤ KHÁC
# ===========================================================================
with tab_tools:
    st.caption("Các chức năng còn lại của đồ án. Log được lưu lại trong tab Lịch sử chạy.")
    a, b = st.columns(2, gap="medium")
    with a, st.container(border=True):
        st.markdown("#### ✏️ CRUD")
        st.caption("Thêm / đọc / sửa / xóa trên sản phẩm thử id=99999, dữ liệu thật không đổi.")
        c1, c2 = st.columns(2)
        if c1.button("CRUD MySQL", width="stretch"):
            run_step("crud_mysql", pl.tool_crud_mysql(), label="CRUD MySQL")
        if c2.button("CRUD Hive", width="stretch"):
            run_step("crud_hive", pl.tool_crud_hive(), label="CRUD Hive")
    with b, st.container(border=True):
        st.markdown("#### 📡 Kafka streaming")
        st.caption("Producer → topic products_stream (3 partition) → Consumer → HDFS → Hive")
        if st.button("Chạy demo Kafka", width="stretch"):
            run_step("kafka", pl.tool_kafka(), label="Demo Kafka")
    with st.container(border=True):
        st.markdown("#### ⚡ Apache Spark – so sánh với MapReduce")
        st.caption("PySpark (DataFrame + Spark SQL) đọc cùng dữ liệu Sqoop trên HDFS, làm lại MR1, MR2, MR3, MR4, "
                   "MR6, MR7 trên spark-master + spark-worker, rồi đối chiếu từng dòng với kết quả MapReduce. "
                   "Spark chỉ ghi vào HDFS /user/root/spark_output và spark/results/, không đụng dữ liệu cũ. ~1 phút.")
        if st.button("Chạy Spark và so sánh"):
            run_step("spark", pl.tool_spark(), label="Spark vs MapReduce")
        cmp_path = os.path.join(core.ROOT, "spark", "results", "so_sanh_mapreduce_spark.csv")
        if os.path.exists(cmp_path):
            cmp = pd.read_csv(cmp_path, encoding="utf-8-sig")
            per = cmp[cmp["bai"] != "TONG"]
            tot = cmp[cmp["bai"] == "TONG"]
            cc = st.columns(3)
            cc[0].metric("Bài khớp MapReduce", "{}/{}".format((per["khop_mapreduce"] == "Có").sum(), len(per)))
            if not tot.empty:
                cc[1].metric("Tổng MapReduce", "{:.0f} giây".format(tot["mapreduce_giay"].iloc[0]),
                             "{} job YARN".format(len(per)), delta_color="off")
                cc[2].metric("Tổng Spark", "{:.0f} giây".format(tot["spark_giay"].iloc[0]),
                             "nhanh hơn {}×".format(tot["nhanh_hon_lan"].iloc[0]))
            m = per.melt(id_vars="bai", value_vars=["mapreduce_giay", "spark_giay"], var_name="Engine",
                         value_name="Giây").replace({"mapreduce_giay": "MapReduce", "spark_giay": "Spark"})
            st.plotly_chart(px.bar(m, x="bai", y="Giây", color="Engine", barmode="group",
                                   labels={"bai": "Bài toán"}), width="stretch")
            st.dataframe(per.rename(columns={"bai": "Bài", "so_dong": "Số dòng", "khop_mapreduce": "Khớp MapReduce",
                                             "mapreduce_giay": "MapReduce (s)", "spark_giay": "Spark (s)",
                                             "nhanh_hon_lan": "Nhanh hơn (lần)"}),
                         hide_index=True, width="stretch")
            st.caption("Thời gian MapReduce lấy từ YARN (gồm khởi động container cho mỗi job). Thời gian Spark mỗi "
                       "bài tính sau khi dữ liệu đã được đọc và cache trong bộ nhớ; tổng Spark đã gồm khởi động.")
    with st.container(border=True):
        st.markdown("#### 📓 Zeppelin (notebook Hive có biểu đồ)")
        st.caption("Tạo interpreter `hive` (JDBC → hive-server:10000) và notebook Ecommerce_Hive_Analysis, rồi chạy "
                   "từng đoạn. Cần chạy lại mỗi khi container zeppelin bị tạo mới. Mất khoảng 5–15 phút.")
        if st.button("Cấu hình Zeppelin"):
            run_step("zeppelin", pl.tool_zeppelin(), label="Cấu hình Zeppelin")
            st.cache_data.clear()
        st.markdown("[Mở Zeppelin ↗](http://localhost:8081)")
    with st.container(border=True):
        st.markdown("#### 💾 Sao lưu & phục hồi (MySQL + HDFS)")
        c1, c2, c3 = st.columns([1, 2, 1])
        if c1.button("Sao lưu ngay", width="stretch"):
            run_step("backup", pl.tool_backup(), label="Sao lưu")
        backups = core.list_backups()
        bid = c2.selectbox("Bản sao lưu", backups, label_visibility="collapsed") if backups else None
        snap = c2.checkbox("Phục hồi HDFS từ snapshot")
        confirm = c3.checkbox("Tôi hiểu dữ liệu hiện tại sẽ bị ghi đè")
        if c3.button("Phục hồi", width="stretch", disabled=not (bid and confirm)):
            run_step("restore", pl.tool_restore(bid, snap), label="Phục hồi " + bid)

# ===========================================================================
# TAB 5: LỊCH SỬ
# ===========================================================================
with tab_hist:
    hist = core.read_history()
    if not hist:
        st.info("Chưa có lần chạy nào.")
    else:
        h = pd.DataFrame([{"Thời gian": r["time"], "Bước": r["step"], "Kết quả": "✅" if r["ok"] else "❌",
                           "Giây": r["seconds"],
                           "Kiểm tra": ", ".join("{}={}".format(k, v) for k, v in r["checks"].items()),
                           "Log": r["log"]} for r in hist])
        st.dataframe(h, hide_index=True, width="stretch")
        pick = st.selectbox("Xem log", h["Log"])
        path = os.path.join(core.ROOT, pick)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                txt = f.read()
            st.code(txt[-20000:], language="log")
            st.download_button("⬇ Tải log", txt.encode("utf-8"), os.path.basename(path))

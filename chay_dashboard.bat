@echo off
REM Mở Bảng điều khiển Big Data (Streamlit) tại http://localhost:8501
cd /d "%~dp0"
start "" http://localhost:8501
".venv\Scripts\streamlit.exe" run app\app.py

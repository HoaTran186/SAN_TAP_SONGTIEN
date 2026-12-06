@echo off
chcp 65001 > nul
title HỆ THỐNG ANPR SÔNG TIỀN - TĂNG TỐC GPU (GTX 1650 Ti)
echo =======================================================
echo    HỆ THỐNG BẮT BIỂN SỐ XE RA VÀO - SÂN TẬP SÔNG TIỀN
echo    Tăng tốc phần cứng: NVIDIA GPU (CUDA)
echo    Quy trình: YOLO -^> Tracking -^> Hướng -^> OCR -^> Logic -^> DB
echo    Địa chỉ Web Dashboard: http://localhost:8000
echo =======================================================
cd /d "%~dp0"
python -m uvicorn src.web.app:app --host 0.0.0.0 --port 8000
pause

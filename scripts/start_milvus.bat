@echo off
chcp 65001 >nul
cd /d "%~dp0.."

REM ============================================================
REM 启动本地 Milvus Lite 向量数据库（纯 Python 版，无需 Docker）
REM 监听地址：127.0.0.1:19530
REM 数据目录：data\milvus
REM 关闭窗口即停止；数据会持久化在 data\milvus 下
REM ============================================================

if not exist "data\milvus" mkdir "data\milvus"

echo [SmartVoyage] 正在启动 Milvus Lite ...
echo [SmartVoyage] 地址: http://127.0.0.1:19530
echo [SmartVoyage] 数据目录: %cd%\data\milvus
echo.

".venv\Scripts\python.exe" -m milvus_lite server --data-dir "data\milvus" --host 127.0.0.1 --port 19530

pause
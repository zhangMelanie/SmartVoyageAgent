"""
需求：一键启动 SmartVoyage 本地开发所需的全部服务

启动顺序（后启动的服务依赖前面的服务）：
    1. Milvus Lite 向量数据库      :19530
    2. MCP 工具服务
         - 票务 MCP                  :8001
         - 天气 MCP                  :8002
         - 行程 MCP（含 Milvus RAG） :8003
    3. A2A 子代理
         - 天气代理                  :5005
         - 票务代理                  :5006
         - 行程代理                  :5007
    4. FastAPI 主服务（网页 + 对话） :8080

使用方式（项目根目录下）：
    .venv\\Scripts\\python.exe run_all.py

按 Ctrl+C 停止本次启动的所有服务；已在运行的服务会被跳过。
各服务日志写入 logs/<服务名>.log。
"""

import os
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
VENV_PYTHON = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
PYTHON = VENV_PYTHON if os.path.exists(VENV_PYTHON) else sys.executable
LOGS_DIR = os.path.join(ROOT, "logs")
os.makedirs(LOGS_DIR, exist_ok=True)

# (显示名称, 端口, 启动参数)
SERVICES = [
    ("milvus", 19530, [PYTHON, "-m", "milvus_lite", "server",
                       "--data-dir", os.path.join(ROOT, "data", "milvus"),
                       "--host", "127.0.0.1", "--port", "19530"]),
    ("mcp-ticket", 8001, [PYTHON, "-m", "mcp_server.mcp_ticket_server"]),
    ("mcp-weather", 8002, [PYTHON, "-m", "mcp_server.mcp_weather_server"]),
    ("mcp-trip", 8003, [PYTHON, "-m", "mcp_server.mcp_trip_server"]),
    ("a2a-weather", 5005, [PYTHON, "-m", "a2a_server.weather_server"]),
    ("a2a-ticket", 5006, [PYTHON, "-m", "a2a_server.ticket_server"]),
    ("a2a-trip", 5007, [PYTHON, "-m", "a2a_server.trip_server"]),
    ("api-server", 8080, [PYTHON, "api_server.py"]),
]

# 每组服务启动后等待的端口（用于确认依赖已就绪）
STAGES = [
    [0],            # Milvus
    [1, 2, 3],      # MCP 工具服务
    [4, 5, 6],      # A2A 子代理
    [7],            # FastAPI 主服务
]


def port_open(port: int, host: str = "127.0.0.1") -> bool:
    """检测端口是否已被监听。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def wait_port(name: str, port: int, timeout: float = 60.0) -> bool:
    """等待端口就绪。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open(port):
            print(f"  [OK] {name} 已就绪 (:{port})")
            return True
        time.sleep(0.5)
    print(f"  [WARN] {name} 在 {timeout:.0f}s 内未监听 :{port}，请查看 logs/{name}.log")
    return False


def main() -> int:
    print("=" * 62)
    print(" SmartVoyage 本地服务启动器")
    print(f" Python: {PYTHON}")
    print("=" * 62)

    processes = []   # (name, Popen, log_file)
    try:
        for stage in STAGES:
            for idx in stage:
                name, port, cmd = SERVICES[idx]
                if port_open(port):
                    print(f"[跳过] {name} 已在 :{port} 运行")
                    continue

                log_path = os.path.join(LOGS_DIR, f"{name}.log")
                log_file = open(log_path, "ab", buffering=0)
                print(f"[启动] {name} -> :{port}  (日志: logs/{name}.log)")
                proc = subprocess.Popen(
                    cmd,
                    cwd=ROOT,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    env={**os.environ, "PYTHONIOENCODING": "utf-8",
                         "PYTHONUNBUFFERED": "1"},
                )
                processes.append((name, proc, log_file))

            # 等待本阶段服务就绪
            for idx in stage:
                name, port, _ = SERVICES[idx]
                if not port_open(port):
                    wait_port(name, port)

        print("\n" + "=" * 62)
        print(" 全部服务已启动")
        print(" 网页入口: http://127.0.0.1:8080")
        print(" 按 Ctrl+C 停止本次启动的服务")
        print("=" * 62)

        while True:
            time.sleep(1)
            for name, proc, _ in processes:
                code = proc.poll()
                if code is not None:
                    print(f"[退出] {name} 已退出，返回码 {code}，请查看 logs/{name}.log")
                    # 其余服务继续运行，方便排查单个服务问题
                    processes = [p for p in processes if p[1] is not proc]

    except KeyboardInterrupt:
        print("\n正在停止服务...")
    finally:
        for name, proc, log_file in processes:
            if proc.poll() is None:
                proc.terminate()
        for name, proc, log_file in processes:
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
            log_file.close()
        print("已停止。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
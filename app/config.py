"""
需求：管理SmartVoyage项目的配置信息，包括大模型、数据库、日志等配置
思路步骤：
1. 定义项目根目录路径
2. 设置环境变量（生产/测试/开发/预生产）
3. 创建Config类管理所有配置项
4. 配置大模型参数（API地址、密钥、模型名称）
5. 配置数据库参数（主机、用户名、密码、数据库名）
6. 配置日志文件路径
7. 配置票务查询接口地址
8. 配置意图映射字典
9. 实现根据环境获取不同数据库配置的方法
"""

import os
import threading

from dotenv import load_dotenv

# 项目根目录（app/config.py 的上一级，即 SmartVoyage/）
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 本地密钥放在项目根目录 .env（已被 .gitignore 忽略）
# load_dotenv 默认不覆盖已存在的系统环境变量
load_dotenv(os.path.join(project_root, ".env"), override=False)

# 生产环境
# env = "prod"
# 测试环境
env = "test"
# 开发环境
# env = "dev"
# 预生产环境
# env = "pre_prod"



#定义配置文件
class Config:

    def __init__(self):
        # 大模型配置（地址和模型可按需在 .env 覆盖）
        self.base_url = os.getenv("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
        self.api_key = os.getenv("DASHSCOPE_API_KEY", "")
        self.model_name = os.getenv("LLM_MODEL", "qwen-plus")

        # 数据库配置（真实口令只放在 .env）
        self.host = os.getenv("MYSQL_HOST", "localhost")
        self.port = int(os.getenv("MYSQL_PORT", "3306"))
        self.user = os.getenv("MYSQL_USER", "root")
        self.password = os.getenv("MYSQL_PASSWORD", "")
        self.database = os.getenv("MYSQL_DATABASE", "travel_rag")

        # 数据库连接池配置
        self.db_pool_name = 'smartvoyage_pool'  # 连接池名称，进程内唯一
        self.db_pool_size = 5                   # 池中预创建的连接数量
        self.db_pool_timeout = 30               # 池耗尽时等待空闲连接的最长秒数

        # 日志配置
        self.log_file = os.path.join(project_root, 'logs', 'app.log')

        # # 票务查询的12306接口地址
        # self.url_123 = ""

        # 路由：意图和对应的Agent的对应关系
        self.intent = {
            "weather": "WeatherQueryAssistant",
            "flight": "TicketAssistant",
            "train": "TicketAssistant",
            "concert": "TicketAssistant",
            "order": "TicketAssistant",
            "car_rental": "TripAssistant",
            "tour_group": "TripAssistant",
            "insurance": "TripAssistant",
            "trip_order": "TripAssistant",
        }

        self.temperature = 0.1

        # 天气数据源配置
        # 默认："database"，手动启动爬虫
        # 可选值："database"（从数据库获取） / "api"（直接从和风API获取）
        self.weather_source = "api"

        # 和风天气 API 配置（Key 与专用 API Host 都从 .env 读取）
        self.weather_api_key = os.getenv("QWEATHER_API_KEY", "")
        self.weather_base_url = os.getenv("QWEATHER_BASE_URL", "")
        self.weather_api_host = os.getenv("QWEATHER_API_HOST", "")
        self.weather_timezone = "Asia/Shanghai"

        # 天气监控城市列表（城市名 -> 城市代码）
        self.weather_city_codes = {
            "北京": "101010100",
            "成都": "101270101"
        }

        # 天气定时更新调度时间（北京时间）
        self.weather_schedule_time = "01:00"

        # ==================== Milvus 向量数据库配置 ====================
        # 本地开发环境使用 Milvus Lite（纯 Python 实现，Windows 无需 Docker）
        # 启动命令（项目根目录下）：
        #     .venv\Scripts\python.exe -m milvus_lite server --data-dir data\milvus --host 127.0.0.1 --port 19530
        # 数据持久化目录：data/milvus/
        # 后续若切换为 Docker 版 Milvus Standalone，只需保证 host/port 一致即可，业务代码不用改
        self.milvus_host = "localhost"
        self.milvus_port = 19530
        self.milvus_uri = f"http://{self.milvus_host}:{self.milvus_port}"
        self.milvus_data_dir = os.path.join(project_root, "data", "milvus")
        self.tour_group_collection = "tour_groups"

        # Qwen Embedding API 配置（复用 DASHSCOPE_API_KEY）
        self.embedding_url = "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings"
        self.embedding_model = "text-embedding-v3"
        self.embedding_dim = 1024

        # ==================== 旅游团检索配置 ====================
        # 可选：vector（纯向量）/ bm25 / hybrid（向量+BM25，RRF 融合）/ hybrid_rerank（再加精排）
        # 默认值来自 scripts/evaluation/rag_eval.py 的评测结论，见 docs/ROADMAP.md
        self.tour_retrieval_mode = "hybrid"
        self.tour_retrieval_candidates = 20  # 混合检索召回数，也是 rerank 的候选数
        # DashScope 文本精排（复用 DASHSCOPE_API_KEY）
        self.rerank_url = "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank"
        self.rerank_model = "gte-rerank-v2"

        # ==================== 数据源与订单配置 ====================
        # 数据源：mock（MySQL 模拟数据） / real（预留真实 Adapter）
        # 也可用环境变量 DATA_SOURCE 覆盖，切换时 Agent / MCP 层不需要改代码
        self.data_source = os.getenv("DATA_SOURCE", "mock").strip().lower()

        # 订单状态机
        self.order_timeout_minutes = 15          # 未支付订单超时时间（分钟）
        self.order_expiry_interval_seconds = 30  # 后台扫描超时订单的间隔（秒）


# ==================== 数据库连接池 ====================
# 全局单例连接池（懒加载），供各业务模块共享。
# 使用方式：
#     from app.config import get_connection
#     conn = get_connection()
#     try:
#         cursor = conn.cursor(dictionary=True)
#         ...
#         conn.commit()
#     finally:
#         cursor.close()
#         conn.close()   # 归还到连接池，而非真正关闭
_pool = None
_pool_lock = threading.Lock()


def get_pool():
    """获取全局唯一的 MySQL 连接池（懒加载，进程内单例）。"""
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:  # 双重检查锁，防止并发重复创建
                from mysql.connector import pooling
                conf = Config()
                _pool = pooling.MySQLConnectionPool(
                    pool_name=conf.db_pool_name,
                    pool_size=conf.db_pool_size,
                    pool_reset_session=True,  # 归还连接时重置会话，避免脏状态残留
                    host=conf.host,
                    port=conf.port,
                    user=conf.user,
                    password=conf.password,
                    database=conf.database,
                    charset="utf8mb4",
                )
    return _pool


def get_connection():
    """从连接池借用一个连接，用完必须调用 conn.close() 归还。"""
    return get_pool().get_connection()


def get_connection_with_retry(timeout: float = None):
    """借连接；池耗尽时短暂等待并重试。

    并发下单时线程数可能远大于 ``db_pool_size``，直接 get_connection()
    会在池耗尽时抛 PoolError。这里做有界重试，超时后再向上抛。
    """
    import time

    from mysql.connector.errors import PoolError

    deadline = time.time() + (timeout if timeout is not None else Config().db_pool_timeout)
    while True:
        try:
            return get_connection()
        except PoolError:
            if time.time() >= deadline:
                raise
            time.sleep(0.05)


# ==================== Milvus 连接 ====================
def get_milvus_connection(alias: str = "default"):
    """
    获取 Milvus 连接（进程内复用，避免每次查询重复建连）。

    默认连接 app/config.py 中配置的本地 Milvus Lite gRPC 服务
    （127.0.0.1:19530）。后续切换为 Milvus Standalone 时无需改业务代码。
    """
    from pymilvus import connections

    if not connections.has_connection(alias):
        conf = Config()
        connections.connect(alias=alias, host=conf.milvus_host, port=conf.milvus_port)
    return alias


if __name__ == '__main__':
    print(Config().log_file)
    # print(Config().get_mysql_config(env))
    # ('localhost', 'root', 'root', 'travel_rag')
    # ('localhost', 'root2', 'root2', 'travel_rag')
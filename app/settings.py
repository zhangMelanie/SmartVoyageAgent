"""SmartVoyage 全局配置（只负责读取环境变量，不创建连接）。

配置分两层：
- ``app/settings.py``：纯配置（LLM / MySQL / Milvus / 服务地址 / 安全参数）；
- ``infra/db.py``：MySQL 连接池与 Milvus 连接等基础设施。

所有可变项都可通过 ``.env`` 或系统环境变量覆盖，真实密钥不入库。
"""

import os

from dotenv import load_dotenv

# 项目根目录（app/settings.py 的上一级，即 SmartVoyage/）
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 本地密钥放在项目根目录 .env（已被 .gitignore 忽略）
# load_dotenv 默认不覆盖已存在的系统环境变量
load_dotenv(os.path.join(project_root, ".env"), override=False)

# 兼容旧代码：环境标识（当前未参与路由，保留给脚本使用）
env = os.getenv("APP_ENV", "dev")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


class Config:
    """进程级配置。每次实例化都会重新读取环境变量，便于测试覆盖。"""

    def __init__(self):
        # ==================== 运行环境 ====================
        self.app_env = os.getenv("APP_ENV", "dev").strip().lower()
        self.app_host = os.getenv("APP_HOST", "127.0.0.1")
        self.app_port = _env_int("APP_PORT", 8080)
        self.bind_host = os.getenv("BIND_HOST", "127.0.0.1")

        # ==================== 大模型配置 ====================
        self.base_url = os.getenv("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
        self.api_key = os.getenv("DASHSCOPE_API_KEY", "")
        self.model_name = os.getenv("LLM_MODEL", "qwen-plus")
        self.temperature = float(os.getenv("LLM_TEMPERATURE", "0.1"))

        # ==================== MySQL ====================
        self.host = os.getenv("MYSQL_HOST", "localhost")
        self.port = _env_int("MYSQL_PORT", 3306)
        self.user = os.getenv("MYSQL_USER", "root")
        self.password = os.getenv("MYSQL_PASSWORD", "")
        self.database = os.getenv("MYSQL_DATABASE", "travel_rag")
        self.db_pool_name = "smartvoyage_pool"   # 连接池名称，进程内唯一
        self.db_pool_size = _env_int("DB_POOL_SIZE", 5)
        self.db_pool_timeout = _env_int("DB_POOL_TIMEOUT", 30)

        # ==================== 日志 ====================
        self.log_file = os.path.join(project_root, "logs", "app.log")
        self.log_level = os.getenv("LOG_LEVEL", "INFO").upper()
        self.log_json = _env_bool("LOG_JSON", True)
        self.log_max_bytes = _env_int("LOG_MAX_BYTES", 10 * 1024 * 1024)
        self.log_backup_count = _env_int("LOG_BACKUP_COUNT", 5)

        # ==================== 路由：意图 → Agent ====================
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
            "travel_info": "TripAssistant",
        }

        # ==================== A2A 子代理地址 ====================
        self.weather_agent_url = os.getenv("A2A_WEATHER_URL", "http://localhost:5005")
        self.ticket_agent_url = os.getenv("A2A_TICKET_URL", "http://localhost:5006")
        self.trip_agent_url = os.getenv("A2A_TRIP_URL", "http://localhost:5007")

        # ==================== 天气数据源 ====================
        self.weather_source = os.getenv("WEATHER_SOURCE", "api")
        self.weather_api_key = os.getenv("QWEATHER_API_KEY", "")
        self.weather_base_url = os.getenv("QWEATHER_BASE_URL", "")
        self.weather_api_host = os.getenv("QWEATHER_API_HOST", "")
        self.weather_timezone = "Asia/Shanghai"
        self.weather_city_codes = {"北京": "101010100", "成都": "101270101"}
        self.weather_schedule_time = "01:00"

        # ==================== Milvus ====================
        self.milvus_host = os.getenv("MILVUS_HOST", "localhost")
        self.milvus_port = _env_int("MILVUS_PORT", 19530)
        self.milvus_uri = f"http://{self.milvus_host}:{self.milvus_port}"
        self.milvus_data_dir = os.path.join(project_root, "data", "milvus")
        self.tour_group_collection = os.getenv("MILVUS_COLLECTION", "tour_groups")

        # Qwen Embedding（复用 DASHSCOPE_API_KEY）
        self.embedding_url = os.getenv(
            "EMBEDDING_URL",
            "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings",
        )
        self.embedding_model = os.getenv("EMBEDDING_MODEL", "text-embedding-v3")
        self.embedding_dim = _env_int("EMBEDDING_DIM", 1024)

        # ==================== 旅游团检索 ====================
        # vector / bm25 / hybrid（默认）/ hybrid_rerank
        self.tour_retrieval_mode = os.getenv("TOUR_RETRIEVAL_MODE", "hybrid_rerank")
        self.tour_retrieval_candidates = _env_int("TOUR_RETRIEVAL_CANDIDATES", 20)
        self.rerank_url = os.getenv(
            "RERANK_URL",
            "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank",
        )
        self.rerank_model = os.getenv("RERANK_MODEL", "gte-rerank-v2")

        # ==================== 数据源与订单 ====================
        self.data_source = os.getenv("DATA_SOURCE", "mock").strip().lower()
        self.order_timeout_minutes = _env_int("ORDER_TIMEOUT_MINUTES", 15)
        self.order_expiry_interval_seconds = _env_int("ORDER_EXPIRY_INTERVAL_SECONDS", 30)
        self.order_max_quantity = _env_int("ORDER_MAX_QUANTITY", 50)
        self.expiry_worker_enabled = not _env_bool("DISABLE_ORDER_EXPIRY_WORKER", False)

        # ==================== 真实外部 API（免 key） ====================
        self.exchange_api_url = os.getenv("EXCHANGE_API_URL", "https://api.frankfurter.app")
        self.holiday_api_url = os.getenv("HOLIDAY_API_URL", "https://date.nager.at/api/v3")
        self.external_api_timeout = _env_int("EXTERNAL_API_TIMEOUT", 8)

        # ==================== 会话 / 记忆 ====================
        self.short_term_limit = _env_int("SHORT_TERM_LIMIT", 20)
        self.max_cached_sessions = _env_int("MAX_CACHED_SESSIONS", 200)

        # ==================== API 安全与限流 ====================
        # 留空表示关闭 API Key 校验（本地演示默认）；公网部署建议设置
        self.api_access_key = os.getenv("SMARTVOYAGE_API_KEY", "").strip()
        self.rate_limit_per_minute = _env_int("RATE_LIMIT_PER_MINUTE", 60)
        self.max_message_length = _env_int("MAX_MESSAGE_LENGTH", 2000)
        self.cors_origins = [
            item.strip() for item in os.getenv("CORS_ORIGINS", "").split(",") if item.strip()
        ]

        # ==================== 可观测性 ====================
        self.trace_log_file = os.path.join(project_root, "logs", "traces.jsonl")
        self.trace_max_bytes = _env_int("TRACE_MAX_BYTES", 10 * 1024 * 1024)
        self.trace_backup_count = _env_int("TRACE_BACKUP_COUNT", 5)
        self.trace_redact_pii = _env_bool("TRACE_REDACT_PII", True)
        self.trace_input_max_len = _env_int("TRACE_INPUT_MAX_LEN", 200)
        self.trace_record_input = _env_bool("TRACE_RECORD_INPUT", True)

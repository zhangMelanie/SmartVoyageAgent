"""兼容层：配置与连接已拆分到 ``app/settings.py`` 与 ``infra/db.py``。

保留本文件是为了让历史脚本 / 旧文档里的 ``from app.config import ...``
继续可用；新代码请直接从新模块导入。
"""

from app.settings import Config, env, project_root  # noqa: F401
from infra.db import (  # noqa: F401
    get_connection,
    get_connection_with_retry,
    get_milvus_connection,
    get_pool,
    reset_pool,
)

__all__ = [
    "Config",
    "env",
    "project_root",
    "get_pool",
    "reset_pool",
    "get_connection",
    "get_connection_with_retry",
    "get_milvus_connection",
]

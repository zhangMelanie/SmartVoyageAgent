"""基础设施连接：MySQL 连接池与 Milvus 连接。

配置来自 ``app/settings.py``；业务模块统一从本模块获取连接，
避免在配置类里混入连接创建逻辑。
"""

import threading

from app.settings import Config

# ==================== MySQL 连接池 ====================
# 全局单例连接池（懒加载），供各业务模块共享。
# 使用方式：
#     from infra.db import get_connection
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


def reset_pool():
    """丢弃进程内连接池（测试或配置热切换时使用）。"""
    global _pool
    with _pool_lock:
        _pool = None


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
    """获取 Milvus 连接（进程内复用，避免每次查询重复建连）。"""
    from pymilvus import connections

    if not connections.has_connection(alias):
        conf = Config()
        connections.connect(alias=alias, host=conf.milvus_host, port=conf.milvus_port)
    return alias

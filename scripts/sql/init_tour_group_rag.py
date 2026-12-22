"""
需求：初始化旅游团 RAG 系统
思路：
1. 旅游团数据统一维护在 ``domain/rag/tour_catalog.py``（评测、BM25 也复用同一份）
2. 使用 Qwen 的 Embedding API 将每团「城市 + 团名 + 行程亮点」生成向量
3. 在本地 Milvus 中创建 Collection 并插入数据
4. 初始化完成后用几条自然语言查询做自检

注意：修改旅游团数据后需重新执行本脚本，Milvus 中的向量才会同步。

用法：
    .venv\\Scripts\\python.exe -m scripts.sql.init_tour_group_rag
"""

import json
import os
import sys

from pymilvus import Collection, CollectionSchema, FieldSchema, DataType, utility

# 将项目根目录加入 Python 路径，以便导入配置
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from app.settings import Config
from infra.db import get_milvus_connection
from domain.rag.retrieval import get_embedding
from domain.rag.tour_catalog import TOUR_GROUPS, tour_embedding_text

conf = Config()

# ==================== Milvus 初始化 ====================
MILVUS_HOST = conf.milvus_host
MILVUS_PORT = conf.milvus_port
COLLECTION_NAME = conf.tour_group_collection
DIMENSION = conf.embedding_dim  # text-embedding-v3 输出维度


def create_tour_group_collection():
    """
    在 Milvus 中创建旅游团 Collection

    字段设计：
    - id: 主键（自增）
    - tour_id: 团号（字符串，如 YN001）
    - tour_name: 团名
    - city: 城市
    - days: 天数
    - price: 价格
    - total_seats: 总座位
    - remaining_seats: 剩余座位
    - agency: 旅行社
    - rating: 评分
    - departure_dates: 出发日期列表（JSON 字符串）
    - highlights: 行程亮点（用于生成向量）
    - embedding: 向量（1024 维）
    """
    # 连接 Milvus（复用 app/config.py 中配置的地址）
    get_milvus_connection()
    print(f"已连接 Milvus: {MILVUS_HOST}:{MILVUS_PORT}")

    # 如果已存在则删除
    if utility.has_collection(COLLECTION_NAME):
        print(f"集合 {COLLECTION_NAME} 已存在，删除重建")
        utility.drop_collection(COLLECTION_NAME)

    # 定义字段
    fields = [
        FieldSchema(name="id", dtype=DataType.INT64, is_primary=True, auto_id=True),
        FieldSchema(name="tour_id", dtype=DataType.VARCHAR, max_length=20),
        FieldSchema(name="tour_name", dtype=DataType.VARCHAR, max_length=200),
        FieldSchema(name="city", dtype=DataType.VARCHAR, max_length=50),
        FieldSchema(name="days", dtype=DataType.INT64),
        FieldSchema(name="price", dtype=DataType.FLOAT),
        FieldSchema(name="total_seats", dtype=DataType.INT64),
        FieldSchema(name="remaining_seats", dtype=DataType.INT64),
        FieldSchema(name="agency", dtype=DataType.VARCHAR, max_length=100),
        FieldSchema(name="rating", dtype=DataType.FLOAT),
        FieldSchema(name="departure_dates", dtype=DataType.VARCHAR, max_length=200),
        FieldSchema(name="highlights", dtype=DataType.VARCHAR, max_length=1000),
        FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=DIMENSION),
    ]

    schema = CollectionSchema(fields, description="旅游团信息表（RAG 向量检索）")
    collection = Collection(COLLECTION_NAME, schema)
    print(f"集合 {COLLECTION_NAME} 创建成功")

    # 创建向量索引
    index_params = {
        "index_type": "IVF_FLAT",
        "metric_type": "COSINE",
        "params": {"nlist": 64}
    }
    collection.create_index(field_name="embedding", index_params=index_params)
    print("向量索引创建成功 (IVF_FLAT, COSINE)")

    return collection


def insert_tour_groups(collection):
    """
    将旅游团数据生成向量后插入 Milvus
    """
    print(f"\n开始为 {len(TOUR_GROUPS)} 个旅游团生成向量...")
    rows = []
    for i, group in enumerate(TOUR_GROUPS):
        if (i + 1) % 5 == 0:
            print(f"  已处理 {i + 1}/{len(TOUR_GROUPS)} 个团...")

        rows.append({
            "tour_id": group["tour_id"],
            "tour_name": group["tour_name"],
            "city": group["city"],
            "days": group["days"],
            "price": group["price"],
            "total_seats": group["total_seats"],
            "remaining_seats": group["remaining_seats"],
            "agency": group["agency"],
            "rating": group["rating"],
            "departure_dates": json.dumps(group["departure_dates"], ensure_ascii=False),
            "highlights": group["highlights"],
            "embedding": get_embedding(tour_embedding_text(group)),
        })

    # 批量插入
    collection.insert(rows)
    collection.flush()  # 刷盘
    print(f"成功插入 {len(TOUR_GROUPS)} 个旅游团数据")


def test_search(collection):
    """
    测试语义搜索：用自然语言查询旅游团
    """
    test_queries = [
        "我想去一个有雪山的地方，最好能看日出",
        "适合亲子游的短途旅行",
        "美食之旅，想吃火锅和特色小吃",
        "海边度假，潜水看珊瑚",
        "文化古迹，想看兵马俑和古城墙",
    ]

    print("\n=== 语义搜索测试 ===")
    for query in test_queries:
        print(f"\n查询: {query}")
        collection.load()
        results = collection.search(
            data=[get_embedding(query)],
            anns_field="embedding",
            param={"metric_type": "COSINE", "params": {"nprobe": 10}},
            limit=2,
            output_fields=["tour_id", "tour_name", "city", "days", "price", "rating", "agency", "highlights"]
        )

        for hits in results:
            for hit in hits:
                print(f"  [{hit.entity.get('tour_id')}] {hit.entity.get('tour_name')} "
                      f"- {hit.entity.get('city')} {hit.entity.get('days')}天 "
                      f"{hit.entity.get('price')}元 评分{hit.entity.get('rating')} "
                      f"距离: {hit.distance:.4f}")


if __name__ == '__main__':
    collection = create_tour_group_collection()
    insert_tour_groups(collection)
    test_search(collection)
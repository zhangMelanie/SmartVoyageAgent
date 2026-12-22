"""
旅游团检索层
============
把「向量检索 / BM25 / 混合检索 / rerank」收敛到一个模块，供三处复用：

1. ``agents/mcp_trip.py``：线上 ``query_tour_group`` 工具
2. ``scripts/sql/init_tour_group_rag.py``：初始化时生成向量
3. ``scripts/evaluation/rag_eval.py``：离线评测，对比不同检索策略

设计取舍：
- 向量检索仍走 Milvus（IVF_FLAT + COSINE），保持与历史实现一致；
- BM25 用纯 Python 实现，避免为一个 61 条语料引入 jieba / rank_bm25；
  中文按「单字 + 二元组」切分，对短查询足够稳定；
- 混合检索用 RRF（Reciprocal Rank Fusion）融合两路排名，不需要分数归一化；
- rerank 调用 DashScope ``gte-rerank-v2``，失败时降级返回混合检索结果。
"""

import json
import logging
import math
import re
from collections import Counter, defaultdict

import requests
from pymilvus import Collection

from app.settings import Config
from infra.db import get_milvus_connection
from infra.observability import trace_span
from domain.rag.tour_catalog import TOUR_GROUPS, tour_embedding_text, tour_rerank_text

logger = logging.getLogger(__name__)
conf = Config()

# 返回给调用方的字段（与 MCP 工具原有字段兼容，并补上亮点/余位/出发日期）
PUBLIC_FIELDS = (
    "tour_id", "tour_name", "city", "days", "price",
    "total_seats", "remaining_seats", "agency", "rating",
    "departure_dates", "highlights",
)

SUPPORTED_MODES = ("vector", "bm25", "hybrid", "hybrid_rerank")


# ==================== 结构化过滤 ====================

def _matches_filters(group: dict, city: str = None, max_price: float = None,
                     min_days: int = None, max_days: int = None) -> bool:
    """BM25 / 本地语料使用的结构化过滤（与 Milvus 表达式语义一致）。"""
    if city and group.get("city") != city:
        return False
    if max_price is not None and float(group.get("price", 0)) > float(max_price):
        return False
    if min_days is not None and int(group.get("days", 0)) < int(min_days):
        return False
    if max_days is not None and int(group.get("days", 0)) > int(max_days):
        return False
    return True


def _build_filter_expr(city: str = None, max_price: float = None,
                       min_days: int = None, max_days: int = None) -> str:
    """拼接 Milvus 布尔表达式；字符串用 json.dumps 转义，数值强转校验。"""
    parts = []
    if city:
        parts.append(f"city == {json.dumps(city, ensure_ascii=False)}")
    if max_price is not None:
        parts.append(f"price <= {float(max_price):.2f}")
    if min_days is not None:
        parts.append(f"days >= {int(min_days)}")
    if max_days is not None:
        parts.append(f"days <= {int(max_days)}")
    return " and ".join(parts) or None


# ==================== Embedding ====================

def get_embedding(text: str, timeout: int = 30) -> list:
    """调用 DashScope Embedding API，返回 1024 维向量。"""
    if not conf.api_key:
        raise RuntimeError("DASHSCOPE_API_KEY 未设置，无法调用 Embedding API")

    headers = {
        "Authorization": f"Bearer {conf.api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": conf.embedding_model,
        "input": [text],
        "dimensions": conf.embedding_dim,
    }
    with trace_span("rag.embedding", component="rag", kind="api",
                    attributes={"model": conf.embedding_model,
                                "text_len": len(text)}) as span:
        response = requests.post(conf.embedding_url, headers=headers, json=payload, timeout=timeout)
        span.set_attribute("http_status", response.status_code)
        if response.status_code != 200:
            span.set_error(f"HTTP {response.status_code}")
            raise RuntimeError(f"Embedding API 返回 {response.status_code}: {response.text[:300]}")
        embedding = response.json()["data"][0]["embedding"]
        span.set_attribute("vector_dim", len(embedding))
        return embedding


# ==================== 向量检索 ====================

def _row_from_group(group: dict, score: float = None, score_name: str = "similarity") -> dict:
    """把语料字典裁剪成对外结构，并附带检索分数。"""
    row = {key: group.get(key) for key in PUBLIC_FIELDS}
    # Milvus 里 departure_dates 是 JSON 字符串，BM25 里是 list，统一成 list
    if isinstance(row.get("departure_dates"), str):
        try:
            row["departure_dates"] = json.loads(row["departure_dates"])
        except (TypeError, ValueError):
            pass
    if score is not None:
        row[score_name] = round(float(score), 4)
    return row


def search_vector_by_embedding(embedding: list, city: str = None, limit: int = 20,
                               max_price: float = None, min_days: int = None,
                               max_days: int = None) -> list:
    """用给定向量在 Milvus 中检索，返回按相似度降序的旅游团列表。"""
    with trace_span("rag.vector_search", component="rag", kind="db",
                    attributes={"city": city, "limit": limit,
                                "max_price": max_price, "min_days": min_days,
                                "max_days": max_days}) as span:
        get_milvus_connection()
        collection = Collection(conf.tour_group_collection)
        collection.load()

        # city 来自 LLM 抽取，用 json.dumps 转义，避免引号破坏过滤表达式
        expr = _build_filter_expr(city, max_price, min_days, max_days)
        results = collection.search(
            data=[embedding],
            anns_field="embedding",
            param={"metric_type": "COSINE", "params": {"nprobe": 10}},
            limit=limit,
            output_fields=list(PUBLIC_FIELDS),
            expr=expr,
        )

        rows = []
        for hits in results:
            for hit in hits:
                group = {key: hit.entity.get(key) for key in PUBLIC_FIELDS}
                rows.append(_row_from_group(group, hit.distance, "similarity"))
        span.set_attribute("hits", len(rows))
        return rows


def search_vector(query_text: str, city: str = None, limit: int = 20) -> list:
    """向量检索（查询文本 → Embedding → Milvus）。"""
    return search_vector_by_embedding(get_embedding(query_text), city=city, limit=limit)


# ==================== BM25 ====================

_ASCII_RE = re.compile(r"[a-z0-9]+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")


def tokenize(text: str) -> list:
    """中英文混合分词：英文/数字保留整词，中文按单字 + 二元组切分。"""
    text = (text or "").lower()
    tokens = _ASCII_RE.findall(text)
    for segment in _CJK_RE.findall(text):
        tokens.extend(segment)
        tokens.extend(segment[i:i + 2] for i in range(len(segment) - 1))
    return tokens


class BM25Index:
    """纯 Python BM25（k1=1.5, b=0.75），针对小规模中文语料。"""

    def __init__(self, groups: list = None, k1: float = 1.5, b: float = 0.75):
        self.groups = groups if groups is not None else TOUR_GROUPS
        self.k1 = k1
        self.b = b
        self.tfs = [Counter(tokenize(tour_embedding_text(g))) for g in self.groups]
        self.doc_lens = [sum(tf.values()) for tf in self.tfs]
        self.avgdl = (sum(self.doc_lens) / len(self.doc_lens)) if self.doc_lens else 0.0

        df = Counter()
        for tf in self.tfs:
            df.update(tf.keys())
        n = len(self.groups)
        self.idf = {
            term: math.log(1 + (n - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def _score(self, index: int, query_tokens: list) -> float:
        tf = self.tfs[index]
        doc_len = self.doc_lens[index] or 1
        score = 0.0
        for term in query_tokens:
            freq = tf.get(term, 0)
            if not freq:
                continue
            denom = freq + self.k1 * (1 - self.b + self.b * doc_len / (self.avgdl or 1))
            score += self.idf.get(term, 0.0) * freq * (self.k1 + 1) / denom
        return score

    def search(self, query: str, city: str = None, limit: int = 20,
               max_price: float = None, min_days: int = None,
               max_days: int = None) -> list:
        """BM25 检索；结构化过滤在打分前完成，与向量检索的过滤语义一致。"""
        query_tokens = tokenize(query)
        if not query_tokens:
            return []

        with trace_span("rag.bm25", component="rag", kind="search",
                        attributes={"query_len": len(query), "city": city,
                                    "limit": limit, "max_price": max_price,
                                    "min_days": min_days, "max_days": max_days}) as span:
            scored = []
            for index, group in enumerate(self.groups):
                if not _matches_filters(group, city, max_price, min_days, max_days):
                    continue
                score = self._score(index, query_tokens)
                if score > 0:
                    scored.append((score, index))

            scored.sort(key=lambda item: (-item[0], item[1]))
            span.set_attribute("hits", len(scored[:limit]))
            return [
                _row_from_group(self.groups[index], score, "score")
                for score, index in scored[:limit]
            ]


_bm25_index = None


def get_bm25_index() -> BM25Index:
    """进程内复用 BM25 索引（语料只有 61 条，构建成本很低）。"""
    global _bm25_index
    if _bm25_index is None:
        _bm25_index = BM25Index()
    return _bm25_index


def _group_by_id() -> dict:
    return {group["tour_id"]: group for group in TOUR_GROUPS}


# ==================== 混合检索 & rerank ====================

def _rrf_fuse(rankings: list, limit: int, k: int = 60) -> list:
    """RRF 融合多路排名；rankings 为 [(结果列表, 权重), ...]。"""
    fused = defaultdict(float)
    for ranking, weight in rankings:
        for rank, row in enumerate(ranking, start=1):
            fused[row["tour_id"]] += weight / (k + rank)

    ordered = sorted(fused.items(), key=lambda item: (-item[1], item[0]))
    groups = _group_by_id()
    return [
        _row_from_group(groups[tour_id], score, "score")
        for tour_id, score in ordered[:limit]
        if tour_id in groups
    ]


def rerank_documents(query: str, documents: list, top_n: int = None, timeout: int = 30) -> list:
    """调用 DashScope gte-rerank-v2，返回 [(原下标, 相关性分数), ...]（已降序）。"""
    if not conf.api_key:
        raise RuntimeError("DASHSCOPE_API_KEY 未设置，无法调用 rerank API")
    if not documents:
        return []

    payload = {
        "model": conf.rerank_model,
        "input": {"query": query, "documents": documents},
        "parameters": {"return_documents": False, "top_n": top_n or len(documents)},
    }
    with trace_span("rag.rerank", component="rag", kind="api",
                    attributes={"model": conf.rerank_model,
                                "documents": len(documents)}) as span:
        response = requests.post(
            conf.rerank_url,
            headers={"Authorization": f"Bearer {conf.api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        span.set_attribute("http_status", response.status_code)
        if response.status_code != 200:
            span.set_error(f"HTTP {response.status_code}")
            raise RuntimeError(f"rerank API 返回 {response.status_code}: {response.text[:300]}")

        results = response.json()["output"]["results"]
        return sorted(
            ((item["index"], float(item["relevance_score"])) for item in results),
            key=lambda item: -item[1],
        )


def search_hybrid(
    query_text: str,
    city: str = None,
    limit: int = 20,
    candidate_limit: int = 20,
    embedding: list = None,
    max_price: float = None,
    min_days: int = None,
    max_days: int = None,
) -> list:
    """向量 + BM25 的 RRF 混合检索。

    向量库不可用时降级为 BM25，保证工具不会因为 Milvus 抖动整体失败。
    """
    try:
        vector_rows = search_vector_by_embedding(
            embedding or get_embedding(query_text), city=city, limit=candidate_limit,
            max_price=max_price, min_days=min_days, max_days=max_days,
        )
    except Exception as exc:  # noqa: BLE001 - 降级路径需要兜底
        logger.warning("向量检索失败，降级为 BM25：%s", exc)
        return get_bm25_index().search(
            query_text, city=city, limit=limit,
            max_price=max_price, min_days=min_days, max_days=max_days,
        )

    bm25_rows = get_bm25_index().search(
        query_text, city=city, limit=candidate_limit,
        max_price=max_price, min_days=min_days, max_days=max_days,
    )
    if not vector_rows:
        return bm25_rows[:limit]
    if not bm25_rows:
        return vector_rows[:limit]
    return _rrf_fuse([(vector_rows, 1.0), (bm25_rows, 1.0)], limit=limit)


def search_hybrid_rerank(
    query_text: str,
    city: str = None,
    limit: int = 5,
    candidate_limit: int = 20,
    embedding: list = None,
    max_price: float = None,
    min_days: int = None,
    max_days: int = None,
) -> list:
    """混合检索召回 candidates，再用 gte-rerank-v2 精排。"""
    candidates = search_hybrid(
        query_text, city=city, limit=candidate_limit,
        candidate_limit=candidate_limit, embedding=embedding,
        max_price=max_price, min_days=min_days, max_days=max_days,
    )
    if len(candidates) <= 1:
        return candidates[:limit]

    groups = _group_by_id()
    # 只对仍存在于语料中的候选做精排，保证 rerank 下标与候选一一对应
    candidates = [row for row in candidates if row["tour_id"] in groups]
    documents = [tour_rerank_text(groups[row["tour_id"]]) for row in candidates]
    try:
        ranked = rerank_documents(query_text, documents, top_n=len(documents))
    except Exception as exc:  # noqa: BLE001 - rerank 失败不影响可用性
        logger.warning("rerank 失败，返回混合检索结果：%s", exc)
        return candidates[:limit]

    rows = []
    for index, score in ranked[:limit]:
        row = dict(candidates[index])
        row["rerank_score"] = round(score, 4)
        rows.append(row)
    return rows


def search_tour_groups(
    query_text: str,
    city: str = None,
    limit: int = 5,
    mode: str = None,
    candidate_limit: int = 20,
    embedding: list = None,
    max_price: float = None,
    min_days: int = None,
    max_days: int = None,
) -> list:
    """统一入口：按配置选择检索策略，支持城市 / 预算 / 天数过滤。"""
    mode = (mode or conf.tour_retrieval_mode).lower()
    if mode not in SUPPORTED_MODES:
        raise ValueError(f"不支持的检索模式：{mode}，可选 {SUPPORTED_MODES}")
    if limit <= 0:
        return []

    if mode == "vector":
        return search_vector_by_embedding(
            embedding or get_embedding(query_text), city=city, limit=limit,
            max_price=max_price, min_days=min_days, max_days=max_days,
        )
    if mode == "bm25":
        return get_bm25_index().search(
            query_text, city=city, limit=limit,
            max_price=max_price, min_days=min_days, max_days=max_days,
        )
    if mode == "hybrid":
        return search_hybrid(
            query_text, city=city, limit=limit,
            candidate_limit=candidate_limit, embedding=embedding,
            max_price=max_price, min_days=min_days, max_days=max_days,
        )
    return search_hybrid_rerank(
        query_text, city=city, limit=limit,
        candidate_limit=candidate_limit, embedding=embedding,
        max_price=max_price, min_days=min_days, max_days=max_days,
    )
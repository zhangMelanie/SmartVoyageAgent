"""
旅游团 RAG 离线评测
===================
对比四种检索策略：

- ``vector``         纯向量检索（Milvus + text-embedding-v3）
- ``bm25``           纯关键词检索（本地 BM25）
- ``hybrid``         向量 + BM25，RRF 融合
- ``hybrid_rerank``  混合召回后接 gte-rerank-v2 精排

指标：
- Recall@5：前 5 条里命中的相关团数 / 相关团总数（单标注时等于命中率）
- MRR@10：第一个相关结果排名的倒数均值
- NDCG@5：二值相关性下的归一化折损累计增益

评测集共 48 条，其中 6 条带城市过滤。ground truth 的 ``tour_id``
来自 ``rag/tour_catalog.py``，修改语料后需要同步检查评测集。

用法::

    .venv\\Scripts\\python.exe evaluation\\rag_eval.py
    .venv\\Scripts\\python.exe evaluation\\rag_eval.py --modes vector,hybrid
    .venv\\Scripts\\python.exe evaluation\\rag_eval.py --no-cache --limit 5

前置：Milvus Lite 已启动，``DASHSCOPE_API_KEY`` 已设置。
"""

import argparse
import hashlib
import json
import math
import os
import sys
import time
from datetime import datetime

# 项目根目录加入 sys.path，支持直接 `python evaluation/rag_eval.py`
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from config import Config  # noqa: E402
from observability import bind_trace_id, new_trace_id  # noqa: E402
from rag.retrieval import (  # noqa: E402
    get_bm25_index,
    get_embedding,
    search_hybrid,
    search_hybrid_rerank,
    search_vector_by_embedding,
)

conf = Config()
CACHE_DIR = os.path.join(ROOT, "evaluation", ".cache")
RESULTS_DIR = os.path.join(ROOT, "evaluation", "results")

ALL_MODES = ("vector", "bm25", "hybrid", "hybrid_rerank")


# ==================== 评测集 ====================
# 每个团 2 条查询：一条偏关键词，一条偏自然语言描述；
# 最后 6 条带 city 过滤，验证过滤条件不会被检索层丢掉。
EVAL_SET = [
    # 云南
    {"query": "想去云南玩六天，最好机票和酒店都包了", "expected": ["YN001"]},
    {"query": "想逛丽江古城和洱海，不想被带去购物店", "expected": ["YN001"]},
    {"query": "想徒步峡谷，看看雪山日出", "expected": ["YN002"]},
    {"query": "想体验藏族寺庙和高原湖泊，五天左右", "expected": ["YN002"]},
    {"query": "想带孩子看大象和热带植物", "expected": ["YN003"]},
    {"query": "想参加泼水节，住有特色的酒店", "expected": ["YN003"]},
    {"query": "去昆明周边看石林和湖，三天", "expected": ["YN004"]},
    {"query": "冬天想去昆明喂海鸥", "expected": ["YN004"]},

    # 四川
    {"query": "想去四川看彩色的水池和瀑布", "expected": ["SC001"]},
    {"query": "想体验藏族羌族风情，从成都出发五天", "expected": ["SC001"]},
    {"query": "想走一条高原摄影线路，拍神山和海子", "expected": ["SC002"]},
    {"query": "想拍雪山倒影和五色海", "expected": ["SC002"]},
    {"query": "想去成都吃火锅串串，逛老街", "expected": ["SC003"]},
    {"query": "想看大熊猫，顺便去都江堰", "expected": ["SC003"]},
    {"query": "想爬金顶看云海，两天", "expected": ["SC004"]},
    {"query": "想看大佛，住山上等日出", "expected": ["SC004"]},

    # 北京
    {"query": "第一次去北京，想看故宫和长城", "expected": ["BJ001"]},
    {"query": "想逛皇家园林和天坛", "expected": ["BJ001"]},
    {"query": "想带孩子玩过山车，最好不用排队", "expected": ["BJ002"]},
    {"query": "想玩主题乐园，顺便看看故宫", "expected": ["BJ002"]},
    {"query": "想体验老北京生活，骑车逛巷子", "expected": ["BJ003"]},
    {"query": "想住四合院，晚上听戏", "expected": ["BJ003"]},

    # 上海
    {"query": "想带孩子看城堡和烟花", "expected": ["SH001"]},
    {"query": "想住乐园酒店，晚上看外滩", "expected": ["SH001"]},
    {"query": "想一次去三个江南城市看园林", "expected": ["SH002"]},
    {"query": "想看西湖和江南古镇", "expected": ["SH002"]},

    # 海南
    {"query": "想在海边潜水，住五星酒店", "expected": ["HN001"]},
    {"query": "冬天想去热带海岛晒太阳", "expected": ["HN001"]},
    {"query": "想环岛玩四天，吃海南鸡", "expected": ["HN002"]},
    {"query": "想逛骑楼老街和椰林", "expected": ["HN002"]},

    # 西藏
    {"query": "想去西藏看宫殿和圣湖", "expected": ["XZ001"]},
    {"query": "担心高反，想住供氧酒店", "expected": ["XZ001"]},
    {"query": "想挑战世界最高峰的大本营", "expected": ["XZ002"]},
    {"query": "想去绒布寺看珠峰日出", "expected": ["XZ002"]},

    # 桂林
    {"query": "想坐竹筏漂在江上，看梯田", "expected": ["GL001"]},
    {"query": "想骑车逛田园，住江边", "expected": ["GL001"]},
    {"query": "想坐船看山水，三天短途", "expected": ["GL002"]},
    {"query": "想看溶洞和城市夜景", "expected": ["GL002"]},

    # 西安
    {"query": "想看兵马俑，吃当地小吃", "expected": ["XA001"]},
    {"query": "想逛古城墙和博物馆", "expected": ["XA001"]},
    {"query": "想挑战长空栈道", "expected": ["XA002"]},
    {"query": "想爬华山，住古城", "expected": ["XA002"]},

    # 城市过滤 + 预算/天数约束：考验 BM25 之外的语义与精排能力
    {"query": "北京四天，预算三千五，想玩主题乐园", "city": "北京", "expected": ["BJ002"]},
    {"query": "带老人去北京，行程轻松点，不想爬山", "city": "北京", "expected": ["BJ003"]},
    {"query": "成都周边三天，预算一千左右", "city": "成都", "expected": ["SC003"]},
    {"query": "西安想爬山，挑战一下", "city": "西安", "expected": ["XA002"]},
    {"query": "桂林想坐船看山水，三天", "city": "桂林", "expected": ["GL002"]},
    {"query": "上海想玩五天，预算三千", "city": "上海", "expected": ["SH002"]},
    {"query": "三亚五天，预算五千以内", "city": "三亚", "expected": ["HN001"]},
    {"query": "西安历史文化古迹", "city": "西安", "expected": ["XA001", "XA002"]},
]


# ==================== Embedding 缓存 ====================

class CachedEmbedder:
    """把查询向量缓存到本地 JSON，避免重复调用 Embedding API。"""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.path = os.path.join(CACHE_DIR, f"embeddings_{conf.embedding_model}.json")
        self.cache = {}
        self.calls = 0
        if enabled:
            os.makedirs(CACHE_DIR, exist_ok=True)
            if os.path.exists(self.path):
                with open(self.path, "r", encoding="utf-8") as fh:
                    self.cache = json.load(fh)

    @staticmethod
    def _key(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def embed(self, text: str) -> list:
        key = self._key(text)
        if self.cache.get(key):
            return self.cache[key]

        vector = get_embedding(text)
        self.calls += 1
        if self.enabled:
            self.cache[key] = vector
            self._save()
        return vector

    def _save(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(self.cache, fh)


# ==================== 指标 ====================

def recall_at_k(ranked: list, relevant: set, k: int = 5) -> float:
    if not relevant:
        return 0.0
    return len(set(ranked[:k]) & relevant) / len(relevant)


def mrr_at_k(ranked: list, relevant: set, k: int = 10) -> float:
    for rank, tour_id in enumerate(ranked[:k], start=1):
        if tour_id in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(ranked: list, relevant: set, k: int = 5) -> float:
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, tour_id in enumerate(ranked[:k], start=1)
        if tour_id in relevant
    )
    ideal_hits = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return dcg / idcg if idcg else 0.0


# ==================== 单策略执行 ====================

def run_one(mode: str, item: dict, embedding: list, limit: int, candidate_limit: int) -> dict:
    """执行一条查询，返回排名与耗时（毫秒，不含 Embedding）。"""
    query = item["query"]
    city = item.get("city")

    started = time.perf_counter()
    if mode == "vector":
        rows = search_vector_by_embedding(embedding, city=city, limit=limit)
    elif mode == "bm25":
        rows = get_bm25_index().search(query, city=city, limit=limit)
    elif mode == "hybrid":
        rows = search_hybrid(
            query, city=city, limit=limit,
            candidate_limit=candidate_limit, embedding=embedding,
        )
    elif mode == "hybrid_rerank":
        rows = search_hybrid_rerank(
            query, city=city, limit=limit,
            candidate_limit=candidate_limit, embedding=embedding,
        )
    else:
        raise ValueError(f"未知策略：{mode}")
    elapsed_ms = (time.perf_counter() - started) * 1000

    return {
        "query": query,
        "city": city,
        "expected": item["expected"],
        "ranked": [row["tour_id"] for row in rows],
        "elapsed_ms": round(elapsed_ms, 1),
    }


def evaluate(mode: str, items: list, embeddings: dict, limit: int, candidate_limit: int) -> dict:
    records = []
    for item in items:
        records.append(run_one(mode, item, embeddings.get(item["query"]), limit, candidate_limit))

    total = len(records)
    summary = {
        "mode": mode,
        "queries": total,
        "recall@5": round(sum(recall_at_k(r["ranked"], set(r["expected"]), 5) for r in records) / total, 4),
        "mrr@10": round(sum(mrr_at_k(r["ranked"], set(r["expected"]), 10) for r in records) / total, 4),
        "ndcg@5": round(sum(ndcg_at_k(r["ranked"], set(r["expected"]), 5) for r in records) / total, 4),
        "avg_latency_ms": round(sum(r["elapsed_ms"] for r in records) / total, 1),
    }
    failures = [
        {
            "query": r["query"],
            "city": r["city"],
            "expected": r["expected"],
            "top5": r["ranked"][:5],
        }
        for r in records
        if not (set(r["ranked"][:5]) & set(r["expected"]))
    ]
    return {"summary": summary, "failures": failures, "records": records}


# ==================== 报告 ====================

def print_report(results: dict, limit: int):
    print("\n" + "=" * 74)
    print(" SmartVoyage 旅游团 RAG 评测")
    print(f" 查询数：{len(EVAL_SET)}    指标截断：Recall@{limit} / NDCG@{limit} / MRR@10")
    print("=" * 74)

    header = f"| {'策略':<14} | {'Recall@5':>9} | {'MRR@10':>8} | {'NDCG@5':>8} | {'平均耗时(ms)':>12} |"
    print(header)
    print("|" + "-" * 16 + "|" + "-" * 11 + "|" + "-" * 10 + "|" + "-" * 10 + "|" + "-" * 14 + "|")
    for mode in results:
        s = results[mode]["summary"]
        print(f"| {mode:<14} | {s['recall@5']:>9.4f} | {s['mrr@10']:>8.4f} | "
              f"{s['ndcg@5']:>8.4f} | {s['avg_latency_ms']:>12.1f} |")

    for mode, data in results.items():
        failures = data["failures"]
        print(f"\n[{mode}] 未命中 {len(failures)} 条")
        for item in failures[:10]:
            city = f" city={item['city']}" if item["city"] else ""
            print(f"  - {item['query']}{city}")
            print(f"    期望 {item['expected']}，实际 Top5 {item['top5']}")


def save_report(results: dict) -> str:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(RESULTS_DIR, f"rag_eval_{stamp}.json")
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "embedding_model": conf.embedding_model,
        "rerank_model": conf.rerank_model,
        "eval_size": len(EVAL_SET),
        "results": results,
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    return path


# ==================== 主流程 ====================

def main() -> int:
    parser = argparse.ArgumentParser(description="旅游团 RAG 检索评测")
    parser.add_argument("--modes", default=",".join(ALL_MODES),
                        help="逗号分隔：vector,bm25,hybrid,hybrid_rerank")
    parser.add_argument("--limit", type=int, default=5, help="返回条数，默认 5")
    parser.add_argument("--candidate-limit", type=int, default=20,
                        help="混合检索召回数 / rerank 候选数，默认 20")
    parser.add_argument("--no-cache", action="store_true", help="跳过 Embedding 本地缓存")
    args = parser.parse_args()

    modes = [mode.strip() for mode in args.modes.split(",") if mode.strip()]
    unknown = [mode for mode in modes if mode not in ALL_MODES]
    if unknown:
        parser.error(f"未知策略：{unknown}，可选 {ALL_MODES}")

    trace_id = bind_trace_id(new_trace_id())
    print(f"评测 trace_id: {trace_id}")

    embeddings = {}
    if any(mode != "bm25" for mode in modes):
        print(f"正在准备 {len(EVAL_SET)} 条查询的向量（缓存：{'关闭' if args.no_cache else '开启'}）...")
        embedder = CachedEmbedder(enabled=not args.no_cache)
        for index, item in enumerate(EVAL_SET, start=1):
            embeddings[item["query"]] = embedder.embed(item["query"])
            if index % 10 == 0 or index == len(EVAL_SET):
                print(f"  {index}/{len(EVAL_SET)}")
        print(f"本次实际调用 Embedding API：{embedder.calls} 次")

    results = {}
    for mode in modes:
        print(f"\n正在评测：{mode}")
        results[mode] = evaluate(
            mode, EVAL_SET, embeddings,
            limit=args.limit, candidate_limit=args.candidate_limit,
        )

    print_report(results, args.limit)
    path = save_report(results)
    print(f"\n详细结果已写入：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
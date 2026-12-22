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

评测集分 dev（50 条，含原有基线查询）与 test（38 条，独立改写、
难负例与预算/天数过滤约束）两部分，共 88 条。ground truth 的 ``tour_id``
来自 ``domain/rag/tour_catalog.py``，修改语料后需要同步检查评测集。

评测集条目字段：
- ``query``：查询文本
- ``expected``：相关团号列表
- ``split``：dev / test（旧条目缺省为 dev）
- ``city`` / ``max_price`` / ``min_days`` / ``max_days``：结构化过滤条件
- ``avoid``：难负例（不希望出现在 Top5 的干扰团号），用于计算 avoid_rate

用法（项目根目录）::

    .venv\\Scripts\\python.exe -m scripts.evaluation.rag_eval
    .venv\\Scripts\\python.exe -m scripts.evaluation.rag_eval --modes vector,hybrid
    .venv\\Scripts\\python.exe -m scripts.evaluation.rag_eval --no-cache --limit 5

前置：Milvus Lite 已启动，``DASHSCOPE_API_KEY`` 已设置。
"""

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime

# 项目根目录加入 sys.path，支持 `python -m scripts.evaluation.rag_eval`
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

from app.settings import Config  # noqa: E402
from domain.rag.metrics import mrr_at_k, ndcg_at_k, recall_at_k  # noqa: E402
from domain.rag.tour_catalog import TOUR_GROUPS  # noqa: E402
from infra.observability import bind_trace_id, new_trace_id  # noqa: E402
from domain.rag.retrieval import (  # noqa: E402
    get_bm25_index,
    get_embedding,
    search_hybrid,
    search_hybrid_rerank,
    search_vector_by_embedding,
)

conf = Config()
CACHE_DIR = os.path.join(BASE_DIR, ".cache")
RESULTS_DIR = os.path.join(BASE_DIR, "results")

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
    {"query": "北京四天，预算三千五，想玩主题乐园", "city": "北京",
     "max_price": 3500, "max_days": 4, "expected": ["BJ002"]},
    {"query": "带老人去北京，行程轻松点，不想爬山", "city": "北京", "expected": ["BJ003"]},
    {"query": "成都周边三天，预算一千左右", "city": "成都",
     "max_price": 1200, "max_days": 3, "expected": ["SC003"]},
    {"query": "西安想爬山，挑战一下", "city": "西安", "expected": ["XA002"]},
    {"query": "桂林想坐船看山水，三天", "city": "桂林", "max_days": 3, "expected": ["GL002"]},
    {"query": "上海想玩五天，预算三千", "city": "上海",
     "max_price": 3000, "max_days": 5, "expected": ["SH002"]},
    {"query": "三亚五天，预算五千以内", "city": "三亚",
     "max_price": 5000, "max_days": 5, "expected": ["HN001"]},
    {"query": "西安历史文化古迹", "city": "西安", "expected": ["XA001", "XA002"]},

    # ==================== 测试集（独立改写，不参与调参） ====================
    # 覆盖新增城市与线路；带 avoid 的条目为难负例（希望干扰项不进 Top5）
    {"query": "想带孩子去游乐园，但不想去迪士尼", "split": "test",
     "expected": ["BJ002"], "avoid": ["SH001"], "type": "hard_negative"},
    {"query": "想冬天看冰雕和雪雕，晚上逛中央大街", "split": "test",
     "expected": ["HRB001"]},
    {"query": "想坐游轮看三峡，带父母不想爬山", "split": "test",
     "expected": ["CQ002"]},
    {"query": "想看北魏石窟和悬空寺，不去甘肃", "split": "test",
     "expected": ["DT001"], "avoid": ["DH001"], "type": "hard_negative"},
    {"query": "想看瀑布，但不想去黄果树", "split": "test",
     "expected": ["PY001"], "avoid": ["GZ001"], "type": "hard_negative"},
    {"query": "想在草原骑马住蒙古包", "split": "test",
     "expected": ["NMG001"], "avoid": ["XJ003"], "type": "hard_negative"},
    {"query": "想泡温泉，顺便看雾凇漂流", "split": "test",
     "expected": ["CBS001"], "avoid": ["HRB002"], "type": "hard_negative"},
    {"query": "想体验苗族长桌宴和千户苗寨", "split": "test",
     "expected": ["GZ002"]},
    {"query": "想在海岛看火山岩和五彩滩", "split": "test",
     "expected": ["BH001"], "avoid": ["HN001"], "type": "hard_negative"},
    {"query": "想逛清明上河园，看少林功夫", "split": "test",
     "expected": ["KF001"]},
    {"query": "想在海边看欧式建筑，喝原浆啤酒", "split": "test",
     "expected": ["QD001"]},
    {"query": "想走河西走廊，看七彩丹霞和嘉峪关", "split": "test",
     "expected": ["DH002"]},
    {"query": "想去天空之镜拍照，环青海湖骑行", "split": "test",
     "expected": ["QH001"]},
    {"query": "想穿汉服逛古城，看龙门石窟", "split": "test",
     "expected": ["LY001"]},
    {"query": "想逛平遥古城和乔家大院，看壶口瀑布", "split": "test",
     "expected": ["PY001"]},
    {"query": "想带孩子看恐龙，顺便逛苏州园林", "split": "test",
     "expected": ["SZ002"]},
    {"query": "想赏樱花，逛武汉大学和黄鹤楼", "split": "test",
     "expected": ["WH001"]},
    {"query": "想吃小龙虾，周末去橘子洲", "split": "test",
     "expected": ["CS001"]},
    {"query": "想体验簪花围，逛泉州西街", "split": "test",
     "expected": ["QZ001"]},
    {"query": "想去看兵马俑，顺便爬华山", "split": "test",
     "expected": ["XA002"], "avoid": ["XA001"], "type": "hard_negative"},
    {"query": "想去婺源看油菜花，体验陶艺", "split": "test",
     "expected": ["WY001"]},
    {"query": "想从青岛去蓬莱阁看海", "split": "test", "city": "青岛",
     "expected": ["QD002"]},
    {"query": "想去西双版纳过泼水节", "split": "test",
     "expected": ["YN003"]},
    {"query": "想去长白山看天池，住温泉酒店", "split": "test",
     "expected": ["CBS001"]},

    # 结构化约束：城市 + 预算 + 天数
    {"query": "杭州四天，预算两千五，想去西湖和千岛湖", "split": "test",
     "city": "杭州", "max_price": 2500, "max_days": 4, "expected": ["HZ001"], "type": "filter"},
    {"query": "厦门三天，预算两千以内，想看海吃小吃", "split": "test",
     "city": "厦门", "max_price": 2000, "max_days": 3, "expected": ["XM001"], "type": "filter"},
    {"query": "张家界四天，预算两千五，想看玻璃栈道", "split": "test",
     "city": "张家界", "max_price": 2500, "max_days": 4, "expected": ["ZJJ001"], "type": "filter"},
    {"query": "哈尔滨三天，预算两千五，想看冰雕", "split": "test",
     "city": "哈尔滨", "max_price": 2500, "max_days": 3, "expected": ["HRB001"], "type": "filter"},
    {"query": "敦煌四天，预算四千，想看莫高窟", "split": "test",
     "city": "敦煌", "max_price": 4000, "max_days": 4, "expected": ["DH001"], "type": "filter"},
    {"query": "成都出发，五天，预算三千，想去九寨沟", "split": "test",
     "city": "成都", "max_price": 3000, "max_days": 5, "expected": ["SC001"], "type": "filter"},
    {"query": "昆明三天，预算一千五，想看石林", "split": "test",
     "city": "昆明", "max_price": 1500, "max_days": 3, "expected": ["YN004"], "type": "filter"},
    {"query": "黄山四天，预算两千五，想看云海和宏村", "split": "test",
     "city": "黄山", "max_price": 2500, "max_days": 4, "expected": ["HS001"], "type": "filter"},
    {"query": "南京三天，预算一千五，想去夫子庙", "split": "test",
     "city": "南京", "max_price": 1600, "max_days": 3, "expected": ["NJ001"], "type": "filter"},
    {"query": "青岛三天，预算一千八，想喝啤酒看海", "split": "test",
     "city": "青岛", "max_price": 1800, "max_days": 3, "expected": ["QD001"], "type": "filter"},
    {"query": "大理四天，预算两千，想环洱海", "split": "test",
     "city": "大理", "max_price": 2000, "max_days": 4, "expected": ["DL001"], "type": "filter"},
    {"query": "桂林四天，预算两千，想看梯田", "split": "test",
     "city": "桂林", "max_price": 2000, "max_days": 4, "expected": ["GL001"], "type": "filter"},
    {"query": "西安四天，预算两千，想挑战长空栈道", "split": "test",
     "city": "西安", "max_price": 2000, "max_days": 4, "expected": ["XA002"], "type": "filter"},
    {"query": "北京两天，预算一千，想体验胡同", "split": "test",
     "city": "北京", "max_price": 1000, "max_days": 2, "expected": ["BJ003"], "type": "filter"},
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


# ==================== 单策略执行 ====================

def run_one(mode: str, item: dict, embedding: list, limit: int, candidate_limit: int) -> dict:
    """执行一条查询，返回排名与耗时（毫秒，不含 Embedding）。"""
    query = item["query"]
    filters = {
        "city": item.get("city"),
        "max_price": item.get("max_price"),
        "min_days": item.get("min_days"),
        "max_days": item.get("max_days"),
    }

    started = time.perf_counter()
    if mode == "vector":
        rows = search_vector_by_embedding(embedding, limit=limit, **filters)
    elif mode == "bm25":
        rows = get_bm25_index().search(query, limit=limit, **filters)
    elif mode == "hybrid":
        rows = search_hybrid(
            query, limit=limit, candidate_limit=candidate_limit,
            embedding=embedding, **filters,
        )
    elif mode == "hybrid_rerank":
        rows = search_hybrid_rerank(
            query, limit=limit, candidate_limit=candidate_limit,
            embedding=embedding, **filters,
        )
    else:
        raise ValueError(f"未知策略：{mode}")
    elapsed_ms = (time.perf_counter() - started) * 1000

    return {
        "query": query,
        "split": item.get("split", "dev"),
        "type": item.get("type", "paraphrase"),
        "city": filters["city"],
        "expected": item["expected"],
        "avoid": item.get("avoid", []),
        "ranked": [row["tour_id"] for row in rows],
        "elapsed_ms": round(elapsed_ms, 1),
    }


def _summarize(mode: str, records: list) -> dict:
    total = len(records)
    if not total:
        return {"mode": mode, "queries": 0}
    avoid_records = [r for r in records if r.get("avoid")]
    return {
        "mode": mode,
        "queries": total,
        "recall@5": round(sum(recall_at_k(r["ranked"], set(r["expected"]), 5) for r in records) / total, 4),
        "mrr@10": round(sum(mrr_at_k(r["ranked"], set(r["expected"]), 10) for r in records) / total, 4),
        "ndcg@5": round(sum(ndcg_at_k(r["ranked"], set(r["expected"]), 5) for r in records) / total, 4),
        "avg_latency_ms": round(sum(r["elapsed_ms"] for r in records) / total, 1),
        "avoid_rate": (
            round(sum(1 for r in avoid_records
                      if not (set(r["ranked"][:5]) & set(r["avoid"]))) / len(avoid_records), 4)
            if avoid_records else None
        ),
    }


def _failures(records: list) -> list:
    return [
        {
            "query": r["query"],
            "split": r.get("split", "dev"),
            "type": r.get("type"),
            "city": r["city"],
            "expected": r["expected"],
            "avoid": r.get("avoid") or [],
            "top5": r["ranked"][:5],
        }
        for r in records
        if not (set(r["ranked"][:5]) & set(r["expected"]))
    ]


def evaluate(mode: str, items: list, embeddings: dict, limit: int, candidate_limit: int) -> dict:
    records = []
    for item in items:
        records.append(run_one(mode, item, embeddings.get(item["query"]), limit, candidate_limit))

    splits = {}
    for split in ("dev", "test"):
        split_records = [r for r in records if r.get("split", "dev") == split]
        if split_records:
            splits[split] = {
                "summary": _summarize(mode, split_records),
                "failures": _failures(split_records),
            }
    return {
        "summary": _summarize(mode, records),
        "failures": _failures(records),
        "splits": splits,
        "records": records,
    }


# ==================== 报告 ====================

def print_report(results: dict, limit: int, eval_size: int = None):
    print("\n" + "=" * 74)
    print(" SmartVoyage 旅游团 RAG 评测")
    print(f" 查询数：{eval_size if eval_size is not None else len(EVAL_SET)}    指标截断：Recall@{limit} / NDCG@{limit} / MRR@10")
    print("=" * 74)

    header = f"| {'策略':<14} | {'Recall@5':>9} | {'MRR@10':>8} | {'NDCG@5':>8} | {'平均耗时(ms)':>12} | {'Avoid↓':>7} |"
    print(header)
    print("|" + "-" * 16 + "|" + "-" * 11 + "|" + "-" * 10 + "|" + "-" * 10 + "|" + "-" * 14 + "|" + "-" * 9 + "|")
    for mode in results:
        s = results[mode]["summary"]
        avoid = "  -  " if s.get("avoid_rate") is None else f"{s['avoid_rate']:.4f}"
        print(f"| {mode:<14} | {s['recall@5']:>9.4f} | {s['mrr@10']:>8.4f} | "
              f"{s['ndcg@5']:>8.4f} | {s['avg_latency_ms']:>12.1f} | {avoid:>7} |")

    print("\n分数据集指标（dev 为原有 50 条；test 为独立改写 / 难负例 / 过滤约束）：")
    for mode, data in results.items():
        for split, split_data in data.get("splits", {}).items():
            s = split_data["summary"]
            avoid = "  -  " if s.get("avoid_rate") is None else f"{s['avoid_rate']:.4f}"
            print(f"  {mode:<14} {split:<4} n={s['queries']:<3} "
                  f"Recall@5={s['recall@5']:.4f} MRR@10={s['mrr@10']:.4f} "
                  f"NDCG@5={s['ndcg@5']:.4f} avoid_rate={avoid}")

    for mode, data in results.items():
        failures = data["failures"]
        print(f"\n[{mode}] 未命中 {len(failures)} 条")
        for item in failures[:12]:
            city = f" city={item['city']}" if item["city"] else ""
            avoid = f" avoid={item['avoid']}" if item.get("avoid") else ""
            print(f"  - [{item.get('split', 'dev')}] {item['query']}{city}{avoid}")
            print(f"    期望 {item['expected']}，实际 Top5 {item['top5']}")


def save_report(results: dict, eval_size: int = None) -> str:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(RESULTS_DIR, f"rag_eval_{stamp}.json")
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "embedding_model": conf.embedding_model,
        "rerank_model": conf.rerank_model,
        "corpus_size": len(TOUR_GROUPS),
        "eval_size": eval_size if eval_size is not None else len(EVAL_SET),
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
    parser.add_argument("--split", default="all", choices=["all", "dev", "test"],
                        help="只评测指定数据集（默认 all）")
    args = parser.parse_args()

    modes = [mode.strip() for mode in args.modes.split(",") if mode.strip()]
    unknown = [mode for mode in modes if mode not in ALL_MODES]
    if unknown:
        parser.error(f"未知策略：{unknown}，可选 {ALL_MODES}")

    items = [item for item in EVAL_SET
             if args.split == "all" or item.get("split", "dev") == args.split]
    if not items:
        parser.error(f"数据集 {args.split} 为空")

    trace_id = bind_trace_id(new_trace_id())
    print(f"评测 trace_id: {trace_id}  语料 {len(TOUR_GROUPS)} 条  查询 {len(items)} 条")

    embeddings = {}
    if any(mode != "bm25" for mode in modes):
        print(f"正在准备 {len(items)} 条查询的向量（缓存：{'关闭' if args.no_cache else '开启'}）...")
        embedder = CachedEmbedder(enabled=not args.no_cache)
        for index, item in enumerate(items, start=1):
            embeddings[item["query"]] = embedder.embed(item["query"])
            if index % 10 == 0 or index == len(items):
                print(f"  {index}/{len(items)}")
        print(f"本次实际调用 Embedding API：{embedder.calls} 次")

    results = {}
    for mode in modes:
        print(f"\n正在评测：{mode}")
        results[mode] = evaluate(
            mode, items, embeddings,
            limit=args.limit, candidate_limit=args.candidate_limit,
        )

    print_report(results, args.limit, eval_size=len(items))
    path = save_report(results, eval_size=len(items))
    print(f"\n详细结果已写入：{path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
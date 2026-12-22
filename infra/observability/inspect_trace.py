"""命令行还原一条调用链。

用法：
    .venv\\Scripts\\python.exe -m observability.inspect_trace
    .venv\\Scripts\\python.exe -m observability.inspect_trace <trace_id>
"""

import argparse
import json
import os
from collections import defaultdict

from app.settings import project_root

DEFAULT_FILE = os.path.join(project_root, "logs", "traces.jsonl")


def load_spans(path: str) -> list:
    if not os.path.exists(path):
        return []
    spans = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("event") == "span":
                spans.append(record)
    return spans


def list_traces(spans: list, limit: int = 10):
    grouped = defaultdict(list)
    for span in spans:
        grouped[span["trace_id"]].append(span)

    rows = []
    for trace_id, items in grouped.items():
        starts = [item["start_time"] for item in items]
        ends = [item["end_time"] for item in items]
        rows.append({
            "trace_id": trace_id,
            "spans": len(items),
            "start": min(starts),
            "end": max(ends),
        })
    rows.sort(key=lambda row: row["start"], reverse=True)
    rows = rows[:limit]

    print(f"最近 {len(rows)} 条 trace（日志：{DEFAULT_FILE}）：\n")
    for row in rows:
        print(f"  {row['trace_id']}  spans={row['spans']:<3}  start={row['start']}")
    print("\n查看详情：python -m infra.observability.inspect_trace <trace_id>")


def _duration(spans: list) -> float:
    if not spans:
        return 0.0
    return round(max(span["duration_ms"] for span in spans), 2)


def print_trace(trace_id: str, spans: list):
    if not spans:
        print(f"未找到 trace_id={trace_id} 的 span。")
        return

    by_id = {span["span_id"]: span for span in spans}
    children = defaultdict(list)
    roots = []
    for span in spans:
        parent = span.get("parent_span_id")
        if parent and parent in by_id:
            children[parent].append(span)
        else:
            roots.append(span)

    for items in children.values():
        items.sort(key=lambda item: item["start_time"])
    roots.sort(key=lambda item: item["start_time"])

    total = _duration(spans)
    print("=" * 78)
    print(f" trace_id: {trace_id}")
    print(f" spans: {len(spans)}    wall_time: {total} ms")
    print("=" * 78)

    def render(span, prefix="", is_last=True):
        connector = "└─ " if is_last else "├─ "
        attrs = []
        if span.get("attributes", {}).get("prompt_tokens") is not None:
            attrs.append(f"prompt={span['attributes']['prompt_tokens']}")
        if span.get("attributes", {}).get("completion_tokens") is not None:
            attrs.append(f"completion={span['attributes']['completion_tokens']}")
        if span["status"] != "ok":
            attrs.append(f"status={span['status']}")
        suffix = ("  " + " ".join(attrs)) if attrs else ""
        print(f"{prefix}{connector}{span['operation']} "
              f"[{span['component']}] {span['duration_ms']}ms{suffix}")

        next_prefix = prefix + ("   " if is_last else "│  ")
        kids = children.get(span["span_id"], [])
        for index, child in enumerate(kids):
            render(child, next_prefix, index == len(kids) - 1)

    for index, root in enumerate(roots):
        render(root, "", index == len(roots) - 1)

    slowest = sorted(spans, key=lambda span: span["duration_ms"], reverse=True)[:5]
    print("\n最慢的 5 个 span：")
    for span in slowest:
        print(f"  {span['duration_ms']:>9.2f}ms  {span['component']:<18} {span['operation']}")

    components = defaultdict(float)
    for span in spans:
        child_time = sum(child["duration_ms"]
                         for child in children.get(span["span_id"], []))
        components[span["component"]] += max(span["duration_ms"] - child_time, 0)
    print("\n按组件自身耗时（扣除子 span）：")
    for component, duration in sorted(components.items(), key=lambda item: -item[1]):
        print(f"  {component:<20} {duration:>9.2f}ms")


def main() -> int:
    parser = argparse.ArgumentParser(description="查看 SmartVoyage 调用链")
    parser.add_argument("trace_id", nargs="?", help="trace_id；不传则列出最近的 trace")
    parser.add_argument("--file", default=DEFAULT_FILE, help="traces.jsonl 路径")
    args = parser.parse_args()

    spans = load_spans(args.file)
    if not spans:
        print(f"日志为空或不存在：{args.file}")
        return 1

    if not args.trace_id:
        list_traces(spans)
        return 0

    matched = [span for span in spans if span.get("trace_id") == args.trace_id]
    print_trace(args.trace_id, matched)
    return 0 if matched else 1


if __name__ == "__main__":
    raise SystemExit(main())
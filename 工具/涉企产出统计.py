#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""涉企线索产出跟踪：按周/按期统计涉企占比，用于观察涉企信源优化效果。

用法：
    python3 工具/涉企产出统计.py                    # 按自然周统计全部历史
    python3 工具/涉企产出统计.py --boundary 2026-12-09   # 额外给出分界日前后的对比
    python3 工具/涉企产出统计.py --recent 8          # 只看最近 N 期报告

只读，不改数据。服务器 Python 3.6 兼容（不用 fromisoformat）。
"""
import os
import sys
import json
import argparse
from collections import Counter, defaultdict
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_ledger():
    p = os.path.join(BASE, "数据", "线索台账.jsonl")
    rows = []
    with open(p, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    return rows


def day_of(r):
    """取 first_seen 的日期部分 YYYY-MM-DD。"""
    return str(r.get("first_seen") or "")[:10]


def week_key(day):
    """自然周（周一为起点），返回 'YYYY-MM-DD~YYYY-MM-DD'。"""
    try:
        dt = datetime.strptime(day, "%Y-%m-%d")
    except Exception:
        return "未知"
    monday = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    monday = monday.fromordinal(monday.toordinal() - monday.weekday())
    sunday = monday.fromordinal(monday.toordinal() + 6)
    return "%s~%s" % (monday.strftime("%Y-%m-%d"), sunday.strftime("%Y-%m-%d"))


def pct(a, b):
    return "%.1f%%" % (100.0 * a / b) if b else "-"


def stat_block(rows, label):
    total = len(rows)
    biz = [r for r in rows if r.get("category") == "涉企"]
    out = ["[%s] 新增 %d 条，涉企 %d 条，占比 %s" % (label, total, len(biz), pct(len(biz), total))]
    if biz:
        src = Counter((r.get("channel") or "?").split("·")[0] for r in biz)
        out.append("  涉企来源: %s" % dict(src.most_common()))
        for r in biz:
            out.append("    %s %s | %s" % (day_of(r), r.get("id"), str(r.get("title") or "")[:46]))
    return out


def by_week(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[week_key(day_of(r))].append(r)
    out = ["=== 按自然周 ==="]
    out.append("%-26s %6s %6s %8s" % ("周", "新增", "涉企", "占比"))
    for k in sorted(groups):
        g = groups[k]
        b = sum(1 for r in g if r.get("category") == "涉企")
        out.append("%-26s %6d %6d %8s" % (k, len(g), b, pct(b, len(g))))
    return out


def by_boundary(rows, boundary):
    before = [r for r in rows if day_of(r) < boundary]
    after = [r for r in rows if day_of(r) >= boundary]
    out = ["=== 分界日 %s 前后对比 ===" % boundary]
    out += stat_block(before, "分界前")
    out += stat_block(after, "分界后（含当日）")
    # 按天细分分界后
    days = defaultdict(list)
    for r in after:
        days[day_of(r)].append(r)
    out.append("  分界后逐日:")
    for d in sorted(days):
        g = days[d]
        b = sum(1 for r in g if r.get("category") == "涉企")
        out.append("    %s 新增 %d 涉企 %d (%s)" % (d, len(g), b, pct(b, len(g))))
    return out


def by_recent(rows, n):
    """按报告文件里的期次统计最近 N 期（用报告里的本期结果行）。"""
    import re
    rd = os.path.join(BASE, "报告")
    files = sorted(f for f in os.listdir(rd) if f.startswith("2026-") and f.endswith(".md"))
    files = files[-n:]
    out = ["=== 最近 %d 期（报告口径）===" % n]
    for f in files:
        t = open(os.path.join(rd, f), encoding="utf-8").read()
        m = re.search(r"本期结果[：:]([^\n]+)", t)
        add = re.search(r"新增\s*(\d+)", m.group(1)) if m else None
        biz = re.search(r"涉企\s*(\d+)", m.group(1)) if m else None
        out.append("  %s 新增=%s 涉企=%s" % (f[:-3], add.group(1) if add else "?", biz.group(1) if biz else "未标"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boundary", help="分界日 YYYY-MM-DD，给出前后对比")
    ap.add_argument("--recent", type=int, help="只看最近 N 期报告")
    args = ap.parse_args()

    rows = load_ledger()
    lines = []
    if args.recent:
        lines += by_recent(rows, args.recent)
    else:
        lines += by_week(rows)
        lines += stat_block(rows, "全部历史")
    if args.boundary:
        lines += by_boundary(rows, args.boundary)
    print("\n".join(lines))


if __name__ == "__main__":
    main()

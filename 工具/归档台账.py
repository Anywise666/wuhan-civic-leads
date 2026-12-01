#!/usr/bin/env python3
"""把台账按 first_seen 月份归档到 数据/归档/YYYY-MM.jsonl（非破坏性，台账本身不删行）。

用法：
    python 工具/归档台账.py
"""
import json
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LEDGER = BASE / "数据" / "线索台账.jsonl"
OUT_DIR = BASE / "数据" / "归档"


def month_of(row):
    for key in ("first_seen", "post_time", "published_at"):
        s = str(row.get(key) or "")
        if len(s) >= 7 and s[4] == "-":
            return s[:7]
    return "unknown"


def main():
    groups = defaultdict(list)
    rows = 0
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        groups[month_of(row)].append(row)
        rows += 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for month, items in sorted(groups.items()):
        path = OUT_DIR / f"{month}.jsonl"
        path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in items) + "\n", encoding="utf-8")
        print(f"归档 {month}: {len(items)} 条 -> {path.name}")
    print(f"归档完成：台账 {rows} 条，月份 {len(groups)} 个")


if __name__ == "__main__":
    main()

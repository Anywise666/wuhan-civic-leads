#!/usr/bin/env python3
"""按指纹/URL/编号在台账与归档中查重，避免智能体整文件读取上万条台账。

用法：
    python 工具/查重.py cjn:4113735 gov:2884645
    python 工具/查重.py https://liuyan.cjn.cn/threads/content?tid=4113735
    python 工具/查重.py WH-20261125-001

输出命中的编号与状态；有命中退出码 1，无命中 0。
"""
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
FILES = [BASE / "数据" / "线索台账.jsonl"] + sorted((BASE / "数据" / "归档").glob("*.jsonl"))


def terms_of(row):
    vals = []
    for key in ("fingerprint", "id", "source_url", "channel_url"):
        v = str(row.get(key) or "")
        if v:
            vals.append(v)
    for m in row.get("mirrors") or []:
        if isinstance(m, dict) and m.get("url"):
            vals.append(str(m["url"]))
        elif isinstance(m, str):
            vals.append(m)
    ref = str(row.get("ref_no") or "")
    if ref:
        vals.append(ref)
    return vals


def main(argv):
    needles = [a.strip() for a in argv if a.strip()]
    if not needles:
        print("用法：python 工具/查重.py <指纹/URL/编号> [...]")
        return 2
    hits = []
    for path in FILES:
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            blob = "\n".join(terms_of(row))
            for n in needles:
                if n in blob:
                    hits.append((row.get("id"), row.get("status"), row.get("title", "")[:40], path.name))
                    break
    seen = set()
    for hid, status, title, src in hits:
        if hid in seen:
            continue
        seen.add(hid)
        print(f"{hid}\t{status}\t{title}\t{src}")
    hits = [h for h in hits if h[0] in seen]
    print(f"查重完成：命中 {len(hits)} 条")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


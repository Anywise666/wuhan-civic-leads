#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""免费读取武汉城市留言板最新 20 条（公开 JSON 接口），供每期查重与初筛。

接口：POST https://api1-liuyan.cjn.cn/messageboard/api/essearch/querySearchMapByPage
实测返回最近约 1 天的 20 条帖子（含正文、dateline、queryCode），
分页/过滤参数无效，所以只作“最新 20 条”兜底，不能替代关键词检索。

用法：
    python3 工具/留言板最新.py            # 列出最新 20 条，标注是否已在台账
    python3 工具/留言板最新.py --json     # 机器可读
"""
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LEDGER = BASE / "数据" / "线索台账.jsonl"
URL = "https://api1-liuyan.cjn.cn/messageboard/api/essearch/querySearchMapByPage"
CN = timezone(timedelta(hours=8))


def fetch():
    req = urllib.request.Request(URL, data=b"{}", method="POST", headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0",
        "Referer": "https://liuyan.cjn.cn/",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read())


def ledger_refs() -> set:
    refs = set()
    if not LEDGER.exists():
        return refs
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            o = json.loads(line)
        except Exception:
            continue
        for k in ("ref_no", "fingerprint", "id"):
            v = str(o.get(k) or "")
            if v:
                refs.add(v)
    return refs


def main() -> int:
    try:
        d = fetch()
    except Exception as e:
        print(f"# 接口失败: {str(e)[:120]}", file=sys.stderr)
        return 1
    rows = ((d.get("data") or {}).get("rows")) or []
    refs = ledger_refs()
    as_json = "--json" in sys.argv
    out = []
    for r in rows:
        src = r.get("source") or {}
        code = str(r.get("queryCode") or src.get("queryCode") or "")
        ts = r.get("dateline") or src.get("dateline")
        when = ""
        if ts:
            try:
                when = datetime.fromtimestamp(int(ts), CN).strftime("%Y-%m-%d %H:%M")
            except Exception:
                when = str(ts)
        content = (r.get("content") or src.get("content") or "").replace("\n", " ").strip()
        title = (r.get("title") or src.get("title") or content)[:60]
        hit = bool(code and any(code in x for x in refs))
        out.append({"queryCode": code, "time": when, "title": title,
                    "content": content[:200], "in_ledger": hit})
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    print(f"# 最新 {len(out)} 条（★=已在台账，跳过；其余按规则核验）")
    for o in out:
        mark = "★" if o["in_ledger"] else " "
        print(f"{mark} {o['queryCode']}\t{o['time']}\t{o['title']}")
    print(f"# 已在台账 {sum(1 for o in out if o['in_ledger'])} 条，待核 {sum(1 for o in out if not o['in_ledger'])} 条")
    return 0


if __name__ == "__main__":
    sys.exit(main())

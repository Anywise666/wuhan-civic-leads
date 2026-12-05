#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性订正：台账中 channel_url 写成裸主站首页的，改为该条 source_url 详情页。

背景（2026-12-05）：41 条 channel_url 是 liuyan.cjn.cn/、tousu.sina.com.cn/ 等主站首页，
用户点进去找不到本条诉求。source_url 都是有效详情页，故把 channel_url 订正为详情页。
幂等：订正后再次运行显示"无"。自动备份 数据/线索台账.jsonl.bak-YYYYMMDD-HHMM（gitignore）。
用法：python3 工具/订正主站链接.py [--apply]   不带 --apply 只预览。
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LEDGER = BASE / "数据" / "线索台账.jsonl"
HOME = re.compile(r"https?://[^/]+/?(?:index\.(?:html?|shtml|php|aspx))?(?:\?|$)", re.I)


def is_home(u):
    u = str(u or "").strip()
    return bool(u and HOME.match(u))


def main() -> int:
    apply = "--apply" in sys.argv
    lines = LEDGER.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(l) for l in lines if l.strip()]
    fixed = 0
    out = []
    for r in rows:
        ch = str(r.get("channel_url") or "")
        src = str(r.get("source_url") or "")
        if is_home(ch) and src and not is_home(src):
            r["channel_url"] = src
            fixed += 1
            out.append(f"  [改] {r.get('id')}: {ch} -> {src[:60]}")
    print(f"台账 {len(rows)} 条；需订正 channel_url 主站链接 {fixed} 条")
    for line in out[:20]:
        print(line)
    if not apply:
        print("预览模式（未改动）。确认后加 --apply。")
        return 0
    if not fixed:
        print("无主站链接，无需订正。")
        return 0
    bak = LEDGER.with_name(LEDGER.name + ".bak-" + datetime.now().strftime("%Y%m%d-%H%M"))
    bak.write_text(LEDGER.read_text(encoding="utf-8"), encoding="utf-8")
    LEDGER.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"已备份 -> {bak.name}")
    print(f"已订正 {fixed} 条")
    return 0


if __name__ == "__main__":
    sys.exit(main())

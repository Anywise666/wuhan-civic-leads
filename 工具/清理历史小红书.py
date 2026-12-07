#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性清理：从 数据/社媒发现.jsonl 删除历史混入的小红书非线索条目。

规则与源头脚本、看板生成共用 工具/线索质量.py（同源口径）。
只删小红书；其他平台不动。删除前自动备份为 数据/社媒发现.jsonl.bak-YYYYMMDD-HHMM。
幂等：重复运行不会破坏（第二次已无垃圾）。
用法：python3 工具/清理历史小红书.py [--apply]   不带 --apply 只预览。
"""
import json
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "工具"))
import 线索质量 as xquality

SOCIAL = BASE / "数据" / "社媒发现.jsonl"


def main() -> int:
    apply = "--apply" in sys.argv
    rows = [json.loads(l) for l in SOCIAL.read_text(encoding="utf-8").splitlines() if l.strip()]
    keep, drop = [], []
    for r in rows:
        if r.get("platform") == "小红书" and xquality.is_bad(r.get("title"), r.get("summary"), r.get("url")):
            drop.append(r)
        else:
            keep.append(r)
    xhs_drop = len(drop)
    print(f"总 {len(rows)} 条；小红书非线索 {xhs_drop} 条；保留 {len(keep)} 条")
    for r in drop[:60]:
        print(f"  [剔] {str(r.get('id') or ''):<18} {str(r.get('title') or '')[:50]}")
    if not apply:
        print("预览模式（未改动）。确认后加 --apply。")
        return 0
    if not drop:
        print("无垃圾条目，无需清理。")
        return 0
    bak = SOCIAL.with_name(SOCIAL.name + ".bak-" + datetime.now().strftime("%Y%m%d-%H%M"))
    bak.write_text(SOCIAL.read_text(encoding="utf-8"), encoding="utf-8")
    # 本次删除的 URL 追加进黑名单，防止换标题后重现
    bl_file = BASE / "数据" / ".xhs_剔除链接.txt"
    bl = xquality.load_blacklist()
    new_urls = sorted({str(r.get("url") or "").split("#")[0] for r in drop if r.get("url")} - bl)
    if new_urls:
        bl |= set(new_urls)
        bl_file.write_text("\n".join(sorted(bl)) + "\n", encoding="utf-8")
    SOCIAL.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in keep) + "\n", encoding="utf-8")
    print(f"已备份 -> {bak.name}")
    print(f"已清理 {xhs_drop} 条小红书非线索；黑名单新增 {len(new_urls)} 条；剩余 {len(keep)} 条")
    return 0


if __name__ == "__main__":
    sys.exit(main())

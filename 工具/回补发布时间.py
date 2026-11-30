#!/usr/bin/env python3
"""回补台账中缺失的 post_time（留言/投诉实际时间）。

- 武汉城市留言板：走公开详情接口 dateline_txt；
- 其他渠道：抓取原文页，找“留言时间/反映时间/投诉时间”；
- 不推测、不编造，取不到就保持缺失；写入前自动备份。
"""
import datetime
import json
import re
import shutil
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LEDGER = BASE / "数据" / "线索台账.jsonl"
BACKUP = BASE / "数据" / "线索台账.jsonl.bak-backfill"

CJN_API = "https://api1-liuyan.cjn.cn/messageboard/internetUserInterface/selectThreadsOne"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


def cjn_post_time(tid: str, retries: int = 2):
    data = urllib.parse.urlencode({"tid": tid}).encode()
    req = urllib.request.Request(
        CJN_API, data=data,
        headers={"Origin": "https://liuyan.cjn.cn", "Referer": "https://liuyan.cjn.cn/",
                 "User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"},
    )
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                obj = json.loads(r.read().decode("utf-8")).get("threadsObj") or {}
            txt = obj.get("dateline_txt")
            if txt:
                return str(txt).replace(" ", "T") + "+08:00"
            epoch = obj.get("dateline")
            if epoch:
                ts = datetime.datetime.fromtimestamp(int(epoch), datetime.timezone(datetime.timedelta(hours=8)))
                return ts.strftime("%Y-%m-%dT%H:%M:%S+08:00")
            return None
        except Exception:
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    return None


def page_post_time(url: str):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=8) as r:
            html = r.read().decode("utf-8", "replace")
    except Exception:
        return None
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text)
    m = re.search(r"(?:留言时间|反映时间|投诉时间|来信时间)[：:]\s*"
                  r"(20\d{2}-\d{2}-\d{2})\s+(\d{2}:\d{2}(?::\d{2})?)", text)
    if m:
        return f"{m.group(1)}T{m.group(2)}+08:00"
    return None


def main():
    rows = [json.loads(line) for line in LEDGER.read_text(encoding="utf-8").splitlines() if line.strip()]
    shutil.copyfile(LEDGER, BACKUP)
    filled = {"cjn": 0, "page": 0}
    remain = 0
    for r in rows:
        if str(r.get("post_time") or "").strip():
            continue
        url = str(r.get("source_url") or r.get("channel_url") or "")
        channel = str(r.get("channel") or "")
        val = None
        tid = re.search(r"tid=(\d+)", url)
        if tid and ("liuyan.cjn.cn" in url or "城市留言板" in channel):
            val = cjn_post_time(tid.group(1))
            if val:
                filled["cjn"] += 1
        elif url.startswith("http"):
            val = page_post_time(url)
            if val:
                filled["page"] += 1
        if val:
            r["post_time"] = val
        else:
            remain += 1
    LEDGER.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"回补完成：留言板 {filled['cjn']} 条，其他页面 {filled['page']} 条，仍缺失 {remain} 条；备份 {BACKUP}")


if __name__ == "__main__":
    main()


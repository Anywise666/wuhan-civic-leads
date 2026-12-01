#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 360 搜索（so.com）站外检索小红书公开笔记链接（免费，不消耗 DeepSeek 搜索额度）。

背景：DeepSeek 自研搜索索引自 2026-12-01 起不再返回 xiaohongshu.com 结果
（site: 查询稳定返回 0 条），而 360 搜索仍收录。本脚本只做“发现”，不抓正文
（小红书正文需登录，规则禁止绕过），输出交给智能体写入 数据/社媒发现.jsonl。

用法：
    python3 工具/搜小红书.py                 # 默认 5 个话题
    python3 工具/搜小红书.py 物业 退费 欠薪   # 指定话题
"""
import gzip
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SOCIAL = BASE / "数据" / "社媒发现.jsonl"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
LINK = re.compile(r'https?://(?:www\.)?xiaohongshu\.com/(?:explore|discovery/item)/[A-Za-z0-9]+')
ANCHOR = re.compile(r'<a[^>]+href="([^"]*xiaohongshu\.com/(?:explore|discovery/item)/[A-Za-z0-9]+)"[^>]*>(.*?)</a>', re.S | re.I)
DEFAULT_TOPICS = ["物业 投诉", "退费 维权", "欠薪", "噪音 扰民", "延期交房"]


def clean(s: str) -> str:
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", s).strip()[:80]


def fetch(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", "replace")


def known_urls() -> set:
    seen = set()
    if SOCIAL.exists():
        for line in SOCIAL.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                u = json.loads(line).get("url") or ""
            except Exception:
                continue
            if u:
                seen.add(u.split("#")[0])
    return seen


TITLE = re.compile(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', re.I)
DESC = re.compile(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', re.I)
COMPLAINT = re.compile(r"投诉|维权|退费|退款|欠薪|讨薪|扰民|物业|延期|交房|避坑|避雷|举报|违建|停工|烂尾|停水|漏水|噪音")


def meta(url: str):
    """读公开页面 meta（og:title / description），不需要登录，不抓正文。"""
    try:
        html = fetch(url, timeout=20)
    except Exception:
        return "", ""
    t = TITLE.search(html)
    d = DESC.search(html)
    title = re.sub(r"\s*-\s*小红书\s*$", "", (t.group(1) if t else "")).strip()
    desc = re.sub(r"\s+", " ", d.group(1) if d else "").strip()
    return title, desc


def main() -> int:
    topics = sys.argv[1:] or DEFAULT_TOPICS
    seen = known_urls()
    new = []
    for t in topics:
        q = f"site:xiaohongshu.com 武汉 {t}"
        try:
            html = fetch("https://www.so.com/s?q=" + urllib.parse.quote(q))
        except Exception as e:
            print(f"# 抓取失败 {t}: {str(e)[:80]}", file=sys.stderr)
            time.sleep(1.2)
            continue
        got = 0
        for u in dict.fromkeys(LINK.findall(html)):
            key = u.split("#")[0]
            if key in seen:
                continue
            seen.add(key)
            new.append([key, t])
            got += 1
        print(f"# {t}: +{got}")
        time.sleep(1.2)

    enriched, dropped = [], 0
    for url, topic in new[:15]:
        title, desc = meta(url)
        blob = f"{title} {desc}"
        if title or desc:
            if ("武汉" not in blob) or not COMPLAINT.search(blob):
                dropped += 1
                continue
        enriched.append((url, title or "（无标题）", desc[:60], topic))
        time.sleep(0.8)

    print(f"# 新增 {len(new)} 条，补标题/摘要后保留 {len(enriched)} 条（过滤不相关 {dropped} 条，已排除已有）")
    for url, title, desc, topic in enriched:
        print(f"{url}\t{title}\t{desc}\t{topic}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""小红书站外发现（DeepSeek Messages 搜索为主，360 为兜底）。

背景（2026-12-01 实测）：
- DeepSeek 的独立 Search API（/v1/tools/search）对 site:xiaohongshu.com
  稳定返回 0 条（16 分钟 8 轮抽样全空），不是间歇性；
- 但 DeepSeek 的 Messages 服务端 web_search（deepseek-official 用的那条）
  仍收录小红书，返回带标题的结果；
- 360 搜索也能拿到链接，但相关性差，只作兜底。

成本：Messages 搜索 1 次约 8k 输入 + 0.4k 输出 token（≈¥0.01–0.02），
不走 Search API 按次计费；360 兜底免费。

用法：
    python3 工具/搜小红书.py           # 2 次 Messages 搜索
    python3 工具/搜小红书.py --fallback-only   # 只跑 360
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
ENV = Path("/etc/wuhan-leads.env")
XHS = re.compile(r'https?://(?:www\.)?xiaohongshu\.com/(?:explore|discovery/item)/[A-Za-z0-9]+')
COMPLAINT = re.compile(r"投诉|维权|退费|退款|欠薪|讨薪|扰民|物业|延期|交房|避坑|避雷|举报|违建|停工|烂尾|停水|漏水|噪音")
QUERIES = [
    "site:xiaohongshu.com 武汉 物业 投诉 维权 退费",
    "site:xiaohongshu.com 武汉 欠薪 噪音 延期交房 违建",
]


def api_key() -> str:
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            if line.startswith("DEEPSEEK_API_KEY="):
                return line.split("=", 1)[1].strip()
    return ""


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


def messages_search(q: str, key: str):
    body = {"model": "deepseek-v4-flash", "max_tokens": 300,
            "messages": [{"role": "user", "content": "Perform a web search for the query: " + q}],
            "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}]}
    req = urllib.request.Request("https://api.deepseek.com/anthropic/v1/messages",
        data=json.dumps(body).encode(), method="POST",
        headers={"x-api-key": key, "Authorization": "Bearer " + key,
                 "anthropic-version": "2023-06-01", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.loads(r.read())
    items = []
    for b in d.get("content", []):
        if b.get("type") == "web_search_tool_result":
            for x in (b.get("content") or []):
                if x.get("type") == "web_search_result":
                    items.append({"title": x.get("title") or "", "url": x.get("url") or ""})
    return items, d.get("usage") or {}


def fetch(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0",
        "Accept-Language": "zh-CN,zh;q=0.9", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", "replace")


def fallback_360() -> list:
    out = []
    for q in ["site:xiaohongshu.com 武汉 物业 投诉", "site:xiaohongshu.com 武汉 噪音 扰民"]:
        try:
            html = fetch("https://www.so.com/s?q=" + urllib.parse.quote(q))
        except Exception:
            continue
        out += [{"url": u, "title": ""} for u in dict.fromkeys(XHS.findall(html))]
        time.sleep(1.2)
    return out


def main() -> int:
    key = api_key()
    seen = known_urls()
    found, used = [], []
    if key and "--fallback-only" not in sys.argv:
        for q in QUERIES:
            try:
                items, usage = messages_search(q, key)
            except Exception as e:
                print(f"# Messages 搜索失败 {q[:40]}: {str(e)[:100]}", file=sys.stderr)
                continue
            used.append({"q": q, "n": len(items), "in": usage.get("input_tokens"), "out": usage.get("output_tokens")})
            found += items
            time.sleep(0.5)
    if not found:
        print("# Messages 无结果，改用 360 兜底", file=sys.stderr)
        found = fallback_360()

    kept = []
    for it in found:
        m = XHS.search(it.get("url") or "")
        if not m:
            continue
        url = m.group(0).split("#")[0]
        title = (it.get("title") or "").strip()
        if url in seen:
            continue
        blob = f"{title} {url}"
        if title and "武汉" not in blob:
            continue
        seen.add(url)
        kept.append((url, title or "（无标题）"))

    print(f"# 调用 {len(used)} 次 Messages 搜索 {json.dumps(used, ensure_ascii=False) if used else ''}")
    print(f"# 小红书链接 {len(kept)} 条（已去重、已排除社媒发现.jsonl 已有）")
    for url, title in kept:
        print(f"{url}\t{title}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

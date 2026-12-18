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
    python3 工具/搜小红书.py           # 从 20 组词池轮换取 4 组 Messages 搜索
    python3 工具/搜小红书.py --max-queries N --dry-run  # 实验：临时组数、不写轮换状态
    python3 工具/搜小红书.py --fallback-only   # 只跑 360
轮换状态存 数据/.xhs_query_state.json（不入 git）；连续 2 期 0 新增自动跳批。

成本调优（2026-12-19 实测，cursor=8 同一批词对比）：
    2 组 ≈¥0.013/期 得 4 链接；4 组 ≈¥0.055/期 得 11 链接；6 组 ≈¥0.086/期 得 16 链接。
    6→4 组省 36% 成本、链接降 31%，后段词（交通/物业）重复多、过滤率高，故默认降为 4。
源头质量：脚本按标题先滤非线索（工具/线索质量.py 的 title_skipped），归集 agent 按
规则/采集规则.md 四之二 再判定摘要是否合格（无具体对象+损害+事实就不写入 jsonl），
看板端同源模块 线索质量.is_bad 兜底；三处规则同一来源。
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
# 源头质量过滤（2026-12-05）：脚本只拿到 title，先按标题剔明显的非线索类型；
# 摘要级判定（空壳/套话）由归集 agent 按 规则/采集规则.md 四之二、部署/任务.txt 第5条执行。
# 看板端与历史清理调用同一 工具/线索质量.py，三处同源，避免垃圾进 jsonl。
sys.path.insert(0, str(BASE / "工具"))
import 线索质量 as xquality


def title_ok(title: str) -> bool:
    """标题级源头过滤：非线索标题直接跳过（从宽，只拦明显类型）。"""
    return not xquality.title_skipped(title)
# 大词池轮换（2026-12-03）：旧版固定 2 组词衰减到 0 新增；实测多维主题词每组能拿 7-10 条新链接。
# 每期从词池按顺序取 QUERIES_PER_RUN 组，cursor 记录位置；连续 2 期 0 新增则强制跳一批（A+C 策略）。
# 2026-12-19：6→4 组（实测降本 36%，详见文件头成本调优）。
QUERIES = [
    "site:xiaohongshu.com 武汉 物业 投诉 维权 退费",
    "site:xiaohongshu.com 武汉 欠薪 噪音 延期交房 违建",
    "site:xiaohongshu.com 武汉 退费 预付卡 维权",
    "site:xiaohongshu.com 武汉 租房 押金 房东 退租",
    "site:xiaohongshu.com 武汉 延期交房 烂尾 停工 保交楼",
    "site:xiaohongshu.com 武汉 装修 漏水 维权 装修公司",
    "site:xiaohongshu.com 武汉 健身 美容 预付卡 跑路",
    "site:xiaohongshu.com 武汉 违建 噪音 扰民 举报",
    "site:xiaohongshu.com 武汉 中介 租房 被骗 曝光",
    "site:xiaohongshu.com 武汉 开发商 虚假宣传 维权",
    "site:xiaohongshu.com 武汉 教育 培训 退费 投诉",
    "site:xiaohongshu.com 武汉 医疗 医院 投诉 曝光",
    "site:xiaohongshu.com 武汉 交通 地铁 公交 投诉",
    "site:xiaohongshu.com 武汉 小区 物业费 避雷",
    "site:xiaohongshu.com 武汉 求职 招聘 欠薪 骗局",
    "site:xiaohongshu.com 武汉 二手房 买房 纠纷 曝光",
    "site:xiaohongshu.com 武汉 快递 物流 丢件 投诉",
    "site:xiaohongshu.com 武汉 餐饮 消费 维权 避雷",
    "site:xiaohongshu.com 武汉 停车 收费 投诉",
    "site:xiaohongshu.com 武汉 装修 押金 不退 投诉",
]
QUERIES_PER_RUN = 4  # 2026-12-19 实测优化：6→4，省约36%成本、链接降约31%
STATE = BASE / "数据" / ".xhs_query_state.json"


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"cursor": 0, "zero": 0}


def save_state(cursor: int, zero: int) -> None:
    try:
        STATE.write_text(json.dumps({"cursor": cursor, "zero": zero}, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print(f"# 状态文件写入失败（不影响本轮）: {str(e)[:60]}", file=sys.stderr)


def pick_queries(state: dict, per_run: int = None) -> tuple:
    """按 cursor 取 per_run 组并推进；连续 2 期 0 新增额外跳一批。返回 (本期的查询列表, 新 cursor)。"""
    n = len(QUERIES)
    k = per_run if isinstance(per_run, int) and 1 <= per_run <= n else QUERIES_PER_RUN
    cursor = int(state.get("cursor", 0)) % n
    zero = int(state.get("zero", 0))
    picked = [QUERIES[(cursor + i) % n] for i in range(k)]
    new_cursor = (cursor + k) % n
    if zero >= 2:
        # 连续 2 期 0 新增：跳过当前这批，换下一批
        print(f"# 连续 {zero} 期 0 新增，轮换到下一批查询词", file=sys.stderr)
        new_cursor = (new_cursor + k) % n
    return picked, new_cursor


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
    blacklist = xquality.load_blacklist()
    state = load_state()
    # 实验参数（2026-12-19）：--max-queries N 临时改变组数；--dry-run 不写 state。
    args = sys.argv[1:]
    max_q = None
    if "--max-queries" in args:
        try:
            max_q = int(args[args.index("--max-queries") + 1])
        except (ValueError, IndexError):
            max_q = None
    dry_run = "--dry-run" in args
    queries, new_cursor = pick_queries(state, max_q)
    found, used = [], []
    if key and "--fallback-only" not in sys.argv:
        for q in queries:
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
    skipped_title = 0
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
        seen.add(url)  # 无论是否过滤都记 seen，避免下一轮换词后又被抓回来
        if url in blacklist:
            skipped_title += 1  # 已判定无效、被剔除过的链接，换标题也不许重现
            continue
        if not title_ok(title):
            skipped_title += 1
            continue
        kept.append((url, title or "（无标题）"))

    zero = 0 if kept else int(state.get("zero", 0)) + 1
    if dry_run:
        print(f"# [DRY-RUN] 不写轮换状态（cursor 保持 {state.get('cursor', 0)}）", file=sys.stderr)
    else:
        save_state(new_cursor, zero)
    print(f"# 调用 {len(used)} 次 Messages 搜索 {json.dumps(used, ensure_ascii=False) if used else ''}")
    print(f"# 小红书链接 {len(kept)} 条（已去重、排除已有、源头过滤非线索标题/黑名单重现 {skipped_title} 条）")
    print(f"# 查询轮换状态 cursor={new_cursor} consecutive_zero={zero}")
    for url, title in kept:
        print(f"{url}\t{title}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

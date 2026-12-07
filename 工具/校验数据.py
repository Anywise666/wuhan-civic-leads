#!/usr/bin/env python3
"""按《采集规则》自动校验台账、社媒发现与报告，尽早发现口径漂移。

用法：
    python 工具/校验数据.py                 # 打印错误/警告，出错退出码 1
    python 工具/校验数据.py --json out.json  # 同时输出机器可读结果
    python 工具/校验数据.py --quiet          # 只输出汇总行

退出码：0 无错误；1 有错误；2 文件缺失/无法读取。
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LEDGER = BASE / "数据" / "线索台账.jsonl"
SOCIAL = BASE / "数据" / "社媒发现.jsonl"
REPORTS = BASE / "报告"
# 已剔除小红书 URL 黑名单（换标题重现检测）——W 级警告，不阻断 validate
_BL = BASE / "数据" / ".xhs_剔除链接.txt"
XHS_BLACKLIST = {l.strip() for l in _BL.read_text(encoding="utf-8").splitlines() if l.strip()} if _BL.exists() else set()

ALLOWED_STATUS = {"未办结", "处理中", "未处理", "已回复未办结", "办结不满意", "已回复"}
ALLOWED_LEVEL = {"A", "B", "C"}
ALLOWED_CATEGORY = {"民生", "涉企"}
ALLOWED_PLATFORM = {"小红书", "微博", "抖音", "快手"}
ALLOWED_DOMAINS = (
    "wuhan.gov.cn", "cjn.cn", "people.com.cn", "tousu.sina.com.cn",
    "weibo.com", "weibo.cn", "xiaohongshu.com", "douyin.com",
    "hubei.gov.cn", "hubeidaily.net", "cnhubei.com",
)
BLACKLIST = re.compile(
    "人大|政协|建议答复|提案答复|政策解读|通知公告|规划公示|征求意见|政府工作报告|"
    "预决算|权责清单|收费清单|政府采购|招标公告|人事任免|统计数据|新闻发布会|领导调研|办事指南"
)
PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
IDCARD = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(\+08:00)?$")
ID_RE = re.compile(r"^WH-\d{8}-\d{3}$")

errors, warns = [], []


def err(code, msg):
    errors.append({"code": code, "msg": msg})


def warn(code, msg):
    warns.append({"code": code, "msg": msg})


def load_jsonl(path):
    rows = []
    if not path.exists():
        return None
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as e:
            err("json", f"{path.name} 第 {i} 行不是合法 JSON：{e}")
    return rows


def host_of(url):
    m = re.match(r"https?://([^/]+)", str(url or ""))
    return m.group(1).lower() if m else ""


def check_ledger():
    rows = load_jsonl(LEDGER)
    if rows is None:
        err("missing", "数据/线索台账.jsonl 不存在")
        return 0
    ids, fps = Counter(), Counter()
    for r in rows:
        rid = str(r.get("id") or "").strip()
        ids[rid] += 1
        if not ID_RE.match(rid):
            err("id-format", f"{rid or '(空 id)'} 编号格式应为 WH-YYYYMMDD-NNN")
        for f in ("title", "channel", "source_url", "status", "category", "verify_level"):
            if not str(r.get(f) or "").strip():
                err("missing-field", f"{rid} 缺少字段 {f}")
        if r.get("category") not in ALLOWED_CATEGORY:
            err("category", f"{rid} 类别非法：{r.get('category')}")
        st = r.get("status")
        if st not in ALLOWED_STATUS:
            err("status", f"{rid} 状态非法：{st}")
        if r.get("verify_level") not in ALLOWED_LEVEL:
            err("level", f"{rid} 核验等级非法：{r.get('verify_level')}")
        if not str(r.get("status_evidence") or "").strip():
            err("evidence", f"{rid} 缺少状态依据")
        url = str(r.get("source_url") or "")
        if url and not url.startswith("http"):
            err("url", f"{rid} 原文链接不是 http(s)：{url}")
        elif url and not any(host_of(url) == d or host_of(url).endswith("." + d) for d in ALLOWED_DOMAINS):
            warn("domain", f"{rid} 来源域名不在白名单：{host_of(url)}")
        # 主站首页链接无法溯源到本条诉求（2026-12-05 发现 41 条）——W 级提醒，不阻断
        for _k in ("source_url", "channel_url"):
            _u = str(r.get(_k) or "").strip()
            if _u and re.match(r"https?://[^/]+/?(?:index\.(?:html?|shtml|php|aspx))?(?:\?|$)", _u, re.I):
                warn("homepage-url", f"{rid} {_k} 是主站首页，无法溯源到本条：{_u[:50]}")
        title = str(r.get("title") or "")
        if BLACKLIST.search(title):
            err("blacklist", f"{rid} 标题命中工作文书黑名单：{title[:40]}")
        text = " ".join(str(r.get(k) or "") for k in ("title", "summary", "complainant"))
        if PHONE.search(text):
            err("pii-phone", f"{rid} 含未脱敏手机号")
        if IDCARD.search(text):
            err("pii-id", f"{rid} 含未脱敏身份证号")
        pt = str(r.get("post_time") or "").strip()
        if pt and not (DATE_ONLY.match(pt) or DATETIME.match(pt)):
            err("post-time", f"{rid} post_time 格式非法：{pt}")
        pub = str(r.get("published_at") or "").strip()
        if not pub:
            warn("published", f"{rid} 缺少 published_at")
        fp = str(r.get("fingerprint") or "").strip()
        if fp:
            fps[fp] += 1
    for rid, n in ids.items():
        if n > 1:
            err("dup-id", f"编号重复 {rid} × {n}")
    for fp, n in fps.items():
        if n > 1:
            err("dup-fingerprint", f"去重指纹重复 {fp} × {n}")
    return len(rows)


def check_social():
    rows = load_jsonl(SOCIAL)
    if rows is None:
        warn("missing-social", "数据/社媒发现.jsonl 不存在（可接受）")
        return 0
    ids = Counter()
    for r in rows:
        rid = str(r.get("id") or "").strip()
        ids[rid] += 1
        if not rid:
            err("social-id", "社媒记录缺少 id")
        if r.get("platform") not in ALLOWED_PLATFORM:
            err("social-platform", f"{rid} 平台非法：{r.get('platform')}")
        if str(r.get("status") or "") != "未核验":
            err("social-status", f"{rid} 社媒状态必须为“未核验”")
        if not str(r.get("title") or "").strip():
            err("social-title", f"{rid} 缺少标题")
        url = str(r.get("url") or "")
        if not url.startswith("http"):
            err("social-url", f"{rid} 缺少原帖链接")
        if r.get("platform") == "小红书" and url.split("#")[0] in XHS_BLACKLIST:
            warn("social-blacklist", f"{rid} 命中已剔除 URL 黑名单（换标题重现）：{url[:60]}")
        if len(str(r.get("summary") or "")) > 160:
            warn("social-summary", f"{rid} 摘要偏长（>{160} 字）")
        found = str(r.get("found_at") or "")
        if found and not (DATE_ONLY.match(found[:10]) or DATETIME.match(found)):
            err("social-found", f"{rid} found_at 格式非法：{found}")
    for rid, n in ids.items():
        if rid and n > 1:
            err("social-dup", f"社媒编号重复 {rid} × {n}")
    return len(rows)


def check_reports():
    if not REPORTS.is_dir():
        err("missing-reports", "报告/ 不存在")
        return 0
    files = [p for p in REPORTS.glob("*.md") if p.name != "进度.md"]
    if len(files) > 100:
        warn("report-count", f"报告 {len(files)} 期，超过保留上限 100")
    for p in files:
        text = p.read_text(encoding="utf-8", errors="replace")
        if "## 一、" not in text:
            err("report-template", f"{p.name} 缺少“## 一、”章节")
        if "## 七、合规声明" not in text:
            warn("report-template", f"{p.name} 缺少合规声明章节")
        if "https://" not in text:
            warn("report-source", f"{p.name} 没有任何原文链接")
    return len(files)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", dest="json_path")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    n_ledger = check_ledger()
    n_social = check_social()
    n_reports = check_reports()

    result = {
        "ledger": n_ledger, "social": n_social, "reports": n_reports,
        "errors": errors, "warnings": warns,
    }
    if args.json_path:
        Path(args.json_path).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if not args.quiet:
        for e in errors:
            print(f"[E] {e['code']}: {e['msg']}")
        for w in warns[:20]:
            print(f"[W] {w['code']}: {w['msg']}")
        if len(warns) > 20:
            print(f"[W] …另有 {len(warns) - 20} 条警告")

    print(f"校验完成：台账 {n_ledger} 条，社媒 {n_social} 条，报告 {n_reports} 期；"
          f"错误 {len(errors)}，警告 {len(warns)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

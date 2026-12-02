# -*- coding: utf-8 -*-
"""把最新看板、规则、数据与报告同步推送到 GitHub Pages 仓库（供定时任务调用，失败不阻塞主流程）。

用法：
    python 工具\\更新线上.py              # 同步并推送
    set DRY_RUN=1 & python 工具\\更新线上.py   # 只打印差异，不提交、不推送

同步内容（工作目录 -> 发布\\github）：
    看板\\index.html  -> index.html
    规则\\*.md        -> 规则\\
    数据\\*           -> 数据\\
    报告\\*.md        -> 报告\\
    工具\\*           -> 工具\\（跳过 _ 开头的临时脚本）

依赖：工具\\ssh_github.cmd（调用 Windows 原生 ssh，绕开 MSYS 管道限制）
失败不阻塞归集：任何失败只返回非零码并打印原因，调用方忽略即可。
"""
import fnmatch
import hashlib
import os
import shutil
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
REPO = BASE / "发布" / "github"
SSH = BASE / "工具" / "ssh_github.cmd"
REMOTE = "git@github.com:Anywise666/wuhan-civic-leads.git"

INDEX_SRC = BASE / "看板" / "index.html"
INDEX_DST = REPO / "index.html"
REPORT_DIR = BASE / "报告"

# 报告保留：服务器 run.sh 与本地推送统一只保留最近 100 期（不含 进度.md）
REPORT_KEEP = int(os.environ.get("REPORT_KEEP", "100"))
VALIDATOR = BASE / "工具" / "校验数据.py"
SKIP_VALIDATE = os.environ.get("SKIP_VALIDATE") == "1"

# (工作目录子目录, 文件通配)
SYNC_DIRS = [
    ("规则", "*.md"),
    ("数据", "*"),
    ("报告", "*.md"),
    ("工具", "*"),
]

SKIP_NAMES = {"token.txt", "__pycache__"}
SKIP_SUFFIXES = (".zip", ".tmp", ".log")

DRY_RUN = os.environ.get("DRY_RUN") == "1"

ENV = os.environ.copy()
ENV["GIT_SSH"] = str(SSH)
ENV["GIT_TERMINAL_PROMPT"] = "0"


def git(*args, cwd=None):
    # 继承标准输出，避免沙箱禁止的管道捕获
    p = subprocess.run(["git", *args], cwd=cwd or REPO, env=ENV)
    return p.returncode


def should_skip(name: str) -> bool:
    return (
        name.startswith("_")
        or name in SKIP_NAMES
        or name.lower().endswith(SKIP_SUFFIXES)
    )


def report_date(name: str):
    """从 YYYY-MM-DD_HHMM.md 取日期，取不到返回 None。"""
    stamp = name.split("_")[0]
    try:
        y, m, d = (int(x) for x in stamp.split("-"))
        return date(y, m, d)
    except (ValueError, IndexError):
        return None


def keep_report_names() -> set:
    """取工作区与仓库报告名的并集，按时间倒序保留最近 REPORT_KEEP 期（排除 进度.md）。

    用并集而不是只看工作区：本地报告不全时不会误删仓库里更新的报告。
    """
    names = set()
    for d in (REPORT_DIR, REPO / "报告"):
        if d.is_dir():
            names |= {p.name for p in d.glob("*.md") if p.name != "进度.md"}
    return set(sorted(names, reverse=True)[:REPORT_KEEP])


def differs(src: Path, dst: Path) -> bool:
    try:
        if not dst.exists() or src.stat().st_size != dst.stat().st_size:
            return True
        return hashlib.sha256(src.read_bytes()).digest() != hashlib.sha256(dst.read_bytes()).digest()
    except OSError:
        return True


def sync_dirs() -> tuple:
    """把工作目录的规则/数据/报告/工具复制进克隆，返回 (更新, 跳过)。"""
    updated, skipped = 0, 0
    keep_reports = keep_report_names()
    for sub, pattern in SYNC_DIRS:
        src_dir = BASE / sub
        dst_dir = REPO / sub
        if not src_dir.is_dir():
            print(f"跳过：{sub}\\ 不存在")
            continue
        for src in sorted(src_dir.iterdir()):
            if not src.is_file() or not fnmatch.fnmatch(src.name, pattern) or should_skip(src.name):
                continue
            if sub == "报告" and src.name != "进度.md" and src.name not in keep_reports:
                skipped += 1
                continue
            dst = dst_dir / src.name
            if not differs(src, dst):
                continue
            if DRY_RUN:
                print(f"[DRY] 将更新 {sub}\\{src.name}")
            else:
                dst_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            updated += 1
    return updated, skipped


def prune_old_reports() -> int:
    """删除仓库中超出最近 REPORT_KEEP 期的报告副本（历史仍在 git 里）。"""
    dst_dir = REPO / "报告"
    if not dst_dir.is_dir():
        return 0
    keep_reports = keep_report_names()
    removed = 0
    for dst in sorted(dst_dir.glob("*.md")):
        if dst.name == "进度.md" or dst.name in keep_reports:
            continue
        if DRY_RUN:
            print(f"[DRY] 将删除 报告\\{dst.name}")
        else:
            dst.unlink()
        removed += 1
    return removed


def main() -> int:
    if not INDEX_SRC.exists():
        print("看板不存在，先运行 python 工具\\生成看板.py")
        return 1

    if not (REPO / ".git").exists():
        if DRY_RUN:
            print(f"[DRY] 需要克隆 {REMOTE}")
        elif REPO.exists():
            shutil.rmtree(REPO, ignore_errors=True)
        if not DRY_RUN:
            REPO.parent.mkdir(parents=True, exist_ok=True)
            print("克隆仓库…")
            if git("clone", REMOTE, str(REPO), cwd=str(BASE)) != 0:
                print("CLONE_FAIL")
                return 2

    if DRY_RUN:
        if not (REPO / ".git").exists():
            print("[DRY] 克隆后才会继续比较")
            return 0
    else:
        shutil.copy2(INDEX_SRC, INDEX_DST)

    updated, skipped = sync_dirs()
    pruned = prune_old_reports()
    print(f"文件更新 {updated} 个，超出保留期跳过 {skipped} 个，清理旧报告 {pruned} 个")

    if not SKIP_VALIDATE and VALIDATOR.exists():
        print("校验数据…")
        vrc = subprocess.run(
            [sys.executable, str(VALIDATOR), "--json", str(BASE / "数据" / "校验结果.json")]
        ).returncode
        if vrc != 0:
            print("VALIDATE_FAIL：自动校验未通过，已中止推送（可设 SKIP_VALIDATE=1 跳过）")
            return 5

    if DRY_RUN:
        print("DRY_RUN：未提交、未推送")
        return 0

    git("add", "-A")
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=REPO, env=ENV,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    ).stdout.strip()
    if not status:
        print("NO_CHANGES")
        return 0

    changed = len([line for line in status.splitlines() if line.strip()])
    stamp = time.strftime("%Y-%m-%d %H:%M")
    if git("-c", "user.name=Anywise666", "-c", "user.email=Anywise666@users.noreply.github.com",
           "commit", "-m", f"自动更新 {stamp}（{changed} 个文件）") != 0:
        print("COMMIT_FAIL")
        return 3

    # 推送（双机对称，2026-12-02）：先 fetch，按 ahead/behind 决定对齐/快进/自动解冲突。
    # 接力/配置类文档一律取远端版本，避免覆盖另一台机器的修正；解冲突失败绝不硬推。
    # 只列仓库中真实存在的接力/配置文档（AGENTS.md 不在发布仓库，勿列）
    DOCS = ["报告/进度.md", "README.md", "README-运维说明.md"]

    def sync_remote() -> bool:
        if git("fetch", "origin", "main") != 0:
            print("FETCH_FAIL：跳过本轮推送")
            return False
        cnt = ["git", "rev-list", "--count"]

        def revs(a, b):
            p = subprocess.run(cnt + [a + ".." + b], cwd=REPO, env=ENV,
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            try:
                return int(p.stdout.strip() or 0)
            except ValueError:
                return 0

        ahead, behind = revs("origin/main", "HEAD"), revs("HEAD", "origin/main")
        if behind == 0:
            return True
        if ahead == 0:
            # 本地无独有提交：快进对齐（含远端 force-push 重写历史的场景）
            return git("reset", "--hard", "origin/main") == 0
        # 真分叉：-X theirs 自动解冲突（台账/报告/看板为 append 型，保留本地新数据）
        if git("-c", "user.name=Anywise666", "-c", "user.email=Anywise666@users.noreply.github.com",
               "rebase", "-X", "theirs", "origin/main") != 0:
            git("rebase", "--abort")
            print("REBASE_CONFLICT：自动解冲突失败，放弃本轮推送（下次重跑重试，绝不硬推分叉状态）")
            return False
        # 接力/配置文档取远端版本
        doc_changed = False
        for f in DOCS:
            dst = REPO / f
            if dst.exists():
                p = subprocess.run(["git", "diff", "--quiet", "origin/main", "--", f], cwd=REPO, env=ENV)
                if p.returncode != 0:
                    if git("checkout", "origin/main", "--", f) == 0:
                        git("add", "--", f)
                        doc_changed = True
        if doc_changed:
            git("-c", "user.name=Anywise666", "-c", "user.email=Anywise666@users.noreply.github.com",
                "commit", "--amend", "--no-edit")
        return True

    pushed = False
    for attempt in (1, 2, 3):
        if not sync_remote():
            print(f"SYNC_FAIL（第 {attempt} 次）")
            time.sleep(attempt * 5)
            continue
        if git("push", "origin", "main") == 0:
            pushed = True
            break
        print(f"PUSH_RETRY（第 {attempt} 次失败）")
        time.sleep(attempt * 5)
    if not pushed:
        print("PUSH_FAIL：3 次均失败，下次重跑重试")
        return 4
    print(f"PUSH_OK（{changed} 个文件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())

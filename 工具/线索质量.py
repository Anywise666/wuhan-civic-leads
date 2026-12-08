#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""小红书社媒线索质量判定（源头脚本 / 看板生成 / 历史清理 共用同一口径）。

背景（2026-12-05）：词池轮换后小红书混入大量科普/攻略/新闻/社交/情绪帖与套话空壳。
经三轮收紧形成以下规则。DSH 归集 agent 读的是 规则/采集规则.md 四之二 与
部署/任务.txt 第5条的同一套文字口径；本模块供 Python 脚本端使用，三处口径需保持一致。

判定一条"有效社媒线索" = 具名对象 + 具体损害/争议 + 可复述的事实摘要（三缺一即剔除）。
"""
import re
from pathlib import Path

# 已判定无效、被剔除过的小红书 URL 黑名单（2026-12-06：13 条旧垃圾换标题后重现，故加硬拦截）
# 文件由 工具/清理历史小红书.py 生成维护，位于 数据/.xhs_剔除链接.txt（入 git，随仓库同步到服务器）。
_BLACKLIST_FILE = Path(__file__).resolve().parent.parent / "数据" / ".xhs_剔除链接.txt"


def load_blacklist() -> set:
    """读取已剔除 URL 黑名单；文件不存在返回空集。"""
    try:
        return {l.strip() for l in _BLACKLIST_FILE.read_text(encoding="utf-8").splitlines() if l.strip()}
    except Exception:
        return set()


# ① 科普/攻略/清单/榜单标题——非诉求
GUIDE = re.compile(r"攻略|指南|必看|清单|律师|法律|颁布|\d+招|劝大家|留心|注意细节|经验|心得|干货|教程|必读|有用吗|今日榜单|汇总|上了武汉城市留言板")
# ② 情绪吐槽标题——无硬证据则剔
EMOTION = re.compile(r"避雷|离谱|真坑|太坑|坑人|吐槽|遇雷|遇坑|血泪|一言难尽|只坑|遭罪|糟心|恶心|不堪入目|很坑|最坑|这操作|新坑|避坑|不爽")
# 硬证据：金额 / 官方法律行动 / 具体损害事实——命中则②可豁免
HARD = re.compile(r"\d+元|\d+万|\d+块|\d+%|12315|12345|报警|举报|起诉|投诉|卫健委|税务|中毒|吃出|异物|苍蝇|虫子|丢件|关店|闭店|失联|停工|烂尾|押金不退|不退押金|强扣|拖欠|欠薪|被指|伪造|违规|商改住|无证|拍照车牌|不送电|退款|退费|维权|死亡|致死|扯皮|推诿|瓷砖|施工|增项|押金")
# 强硬证据：用于空壳豁免。"退费/维权/投诉"这类诉求类型词不算——它们本身不等于具体事实。
HARD_STRONG = re.compile(r"\d+元|\d+万|\d+块|\d+%|12315|12345|报警|举报|起诉|卫健委|税务|中毒|吃出|异物|苍蝇|虫子|丢件|关店|闭店|失联|强扣|伪造|商改住|无证|拍照车牌|不送电|施工|瓷砖|扯皮|推诿|恶意找茬|停工|烂尾|拖欠|欠薪|押金|死亡|致死")
# ③ 空壳摘要——只能写套话，给不出具体事实
EMPTY = re.compile(r"搜索摘要|仅为.{0,12}标题|内容仅为搜索摘要|仅作线索标现|未点名|正文细节未核验|具体诉求未核验|具体情形未核验|具体事项未核实|具体门店.{0,8}未核验|细节未核验|内容未核实|未披露|未披[露示]|细节未披|内容细节|具体.{0,10}未披露|经过未披露|经过未提|未说明具体|细节不详|内容不详")
# ③之二 留白式表述：把细节推给原帖/待核——即便含硬词也不算具体事实，直接剔（2026-12-08）
# 这类是空壳的变体："施工争议细节以原帖为准""押金/合同争议，具体经过以原帖为准"——
# 看似有硬词，实则一条可复述事实都没给。命中即剔，不受 HARD_STRONG 豁免。
VAGUE = re.compile(r"以原帖为准|以原文为准|原帖为准|原文为准|细节待核|具体.{0,8}待核|待核[，。；]|有待核实|尚待核实|详情见原帖|详见原帖|以原帖内容为准|经过.{0,6}以原帖")
# ④ 非诉求帖：新闻资讯 / 生活社交 / 泛提醒
NONLEAD = re.compile(r"有救了|终于交付|想练|姐妹们|求推荐|找搭子|险些被骗|买房警惕|警惕[:：]")
# ⑤ 纯猜测
GUESS = re.compile(r"很可能要|疑似要|怀疑.{0,8}跑路")


def is_bad(title: str, summary: str = "", url: str = "") -> bool:
    """返回 True 表示该条应剔除（非线索/空壳/低质/黑名单重现）。仅用于小红书。

    url 命中黑名单（已判定无效、被剔除过的链接）直接剔——防止换标题措辞后重现。
    """
    title = str(title or "")
    summary = str(summary or "")
    if url and url.split("#")[0] in load_blacklist():
        return True
    if GUIDE.search(title):
        return True
    # 情绪标题("避雷/太坑"等)须有强硬证据才豁免；"退款/退费/投诉"这类诉求类型词不算证据，
    # 否则"宝妈避雷：预付卡退款难"会因"退款"被放行（2026-12-08 校准）。
    if EMOTION.search(title) and not HARD_STRONG.search(summary):
        return True
    # 空壳判定加长度门槛：长摘要（≥60字）即便含"搜索摘要"字样也可能是有内容的转述
    # 空壳判定：摘要含套话（搜索摘要/未核验/未点名…）且无硬证据 → 剔。
    # 关键：即便摘要短，只要含具体事实（HARD 命中：商改住/强扣3000元/停工/瓷砖施工…）就不算空壳，
    # 避免误杀"光谷房东强扣3000元押金失联"这类真线索（2026-12-05 校准）。
    # 留白式表述（以原帖为准/待核）优先于硬证据豁免：看似有"施工/押金"实则没给事实 → 剔
    if VAGUE.search(summary):
        return True
    if EMPTY.search(summary) and not HARD_STRONG.search(summary):
        return True
    if NONLEAD.search(title):
        return True
    if GUESS.search(title):
        return True
    return False


def title_skipped(title: str) -> bool:
    """脚本端专用：仅按标题判断（脚本只有 title，从宽，只拦明显类型）。"""
    return bool(GUIDE.search(str(title or "")) or NONLEAD.search(str(title or "")) or GUESS.search(str(title or "")))

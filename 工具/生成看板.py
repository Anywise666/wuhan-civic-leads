# -*- coding: utf-8 -*-
r"""生成单文件线索看板：数据\线索台账.jsonl -> 看板\index.html

用法：
    python 工具\生成看板.py
产物不依赖网络与外部资源，可直接双击打开、发微信/邮件，或由静态服务器托管。
"""
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LEDGER = BASE / "数据" / "线索台账.jsonl"
OUT = BASE / "看板" / "index.html"

# 看板展示上限：台账数据仍全量累积（历史档案，不删行），
# 只限制嵌入 HTML 的条数，避免上万条时前端卡顿。
DISPLAY_CAP = int(os.environ.get("DISPLAY_CAP", "500"))
SOCIAL_CAP = int(os.environ.get("SOCIAL_CAP", "200"))

def _ts(x):
    return str(x.get("post_time") or x.get("published_at") or x.get("first_seen") or "")

def cap_rows(rows):
    """返回 (展示用子集, 说明文本)。台账全量仍在 rows，不改动。"""
    total = len(rows)
    if total <= DISPLAY_CAP:
        return rows, f"台账共 {total} 条"
    keep_ids = {x.get("id") for x in sorted(rows, key=_ts)[-DISPLAY_CAP:]}
    capped = [x for x in rows if x.get("id") in keep_ids]
    return capped, f"看板显示最近 {len(capped)} 条 / 台账共 {total} 条（完整台账见 数据/线索台账.jsonl）"

TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="manifest" href="./manifest.webmanifest">
<meta name="theme-color" content="#0b3d5c">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="武汉线索">
<meta name="mobile-web-app-capable" content="yes">
<meta name="application-name" content="武汉线索">
<link rel="apple-touch-icon" href="./icon-180.png">
<title>武汉诉求线索看板</title>
<style>
  :root{
    --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --bg:#f6f8fb;
    --brand:#0b3d5c; --brand2:#155e85; --red:#c8102e;
    --amber:#b45309; --amber-bg:#fef3c7;
    --orange:#c2410c; --orange-bg:#ffedd5;
    --danger:#b91c1c; --danger-bg:#fee2e2;
    --gray:#475569; --gray-bg:#e2e8f0;
    --green:#15803d; --green-bg:#dcfce7;
  }
  *,*::before,*::after{box-sizing:border-box}
  html,body{max-width:100%;overflow-x:hidden}
  body{margin:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;color:var(--ink);background:var(--bg);line-height:1.6}
  body.modal-open{overflow:hidden}
  .wrap{max-width:1180px;margin:0 auto;padding:0 20px}
  .hero{background:linear-gradient(135deg,#0b3d5c 0%,#155e85 70%,#1d6f9c 100%);color:#fff;padding:34px 0 28px}
  .kicker{font-size:13px;letter-spacing:.18em;opacity:.8;margin-bottom:6px}
  h1{margin:0 0 6px;font-size:30px;letter-spacing:.02em}
  .sub{margin:0 0 14px;opacity:.86;font-size:14px}
  .installBtn{display:none}
  /* 一级信息：核心数据，放最前、数字放大突出 */
  .stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
  .stat{position:relative;background:rgba(255,255,255,.14);border:1px solid rgba(255,255,255,.24);border-radius:12px;padding:14px 16px}
  .stat b{display:block;font-size:36px;font-weight:750;line-height:1.1;color:#fff;letter-spacing:.01em;font-variant-numeric:tabular-nums}
  .stat span{font-size:12.5px;opacity:.9;margin-top:3px;display:block}
  .stat.is-new{background:linear-gradient(135deg,rgba(244,63,94,.30),rgba(190,18,60,.14));border-color:rgba(255,205,214,.4)}
  .stat.is-new b{color:#fff}
  .stat-social{background:linear-gradient(135deg,rgba(244,63,94,.30),rgba(190,18,60,.14));border-color:rgba(255,196,204,.45)}
  .stats-note{font-size:11px;color:rgba(255,255,255,.72);margin-top:8px;line-height:1.5}
  .stat-tag{position:absolute;right:8px;bottom:8px;font-size:9px;line-height:1.4;padding:1px 5px;border-radius:5px;background:rgba(255,255,255,.16);color:#ffe1e7;white-space:nowrap}
  /* 二级信息：本轮新增 / 社媒，紧凑提示条 */
  .brief-bar{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 0}
  .brief{flex:1 1 220px;display:flex;align-items:center;gap:9px;padding:8px 13px;border-radius:10px;font-size:13px;line-height:1.4;background:rgba(255,255,255,.11);border:1px solid rgba(255,255,255,.2);backdrop-filter:blur(6px)}
  .brief .bi{flex:0 0 auto;width:24px;height:24px;border-radius:7px;display:grid;place-items:center;font-size:13px;background:rgba(255,255,255,.16)}
  .brief .bt{flex:1 1 auto;min-width:0}
  .brief .bt b{color:#fff;font-weight:700}
  .brief .bt .l2{display:block;font-size:11.5px;opacity:.8}
  .brief-new{background:linear-gradient(90deg,rgba(244,63,94,.26),rgba(190,18,60,.10));border-color:rgba(255,205,214,.38)}
  .brief-new .bi{background:linear-gradient(135deg,#f43f5e,#be123c);box-shadow:0 2px 7px rgba(190,18,60,.4)}
  /* 三级信息：更新节奏，小字醒目提醒 */
  .update-note{display:flex;align-items:center;flex-wrap:wrap;gap:6px;margin:11px 0 0;font-size:11.5px;color:rgba(255,255,255,.85)}
  .update-note .dot{width:6px;height:6px;border-radius:50%;background:#7ee3a0;box-shadow:0 0 7px #7ee3a0;flex:0 0 auto}
  .update-note b{color:#fff;font-weight:600}
  .update-note .sep{opacity:.45}
  main{padding:22px 0 8px}
  .tabs{display:flex;margin:0 0 14px;border-bottom:1px solid var(--line)}
  .tabs button{flex:1 1 0;border:0;background:none;padding:10px 16px;font-size:14.5px;color:var(--muted);cursor:pointer;border-bottom:2px solid transparent;margin-bottom:-1px;text-align:center;transition:color .15s ease,border-color .15s ease}
  .tabs button.on{color:var(--brand);border-bottom-color:var(--brand);font-weight:600}
  .tabs button b{font-size:12px;font-weight:600;color:var(--muted);margin-left:4px}
  .tabs button.on b{color:var(--brand)}
  .tabpane{display:none;scroll-margin-top:16px}
  .tabpane.on{display:block}
  .toolbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:14px}
  .filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center;flex:1 1 auto}
  .filterToggle{display:none}
  .toolbar input,.toolbar select{height:38px;border:1px solid var(--line);border-radius:9px;padding:0 12px;font-size:14px;background:#fff;color:var(--ink);outline:none}
  .toolbar input{flex:1 1 280px;min-width:220px}
  .toolbar input:focus,.toolbar select:focus{border-color:#7aa8c4;box-shadow:0 0 0 3px rgba(21,94,133,.12)}
  .toolbar button{height:38px;border:1px solid var(--line);border-radius:9px;padding:0 14px;background:#fff;color:var(--muted);cursor:pointer;font-size:14px}
  .toolbar button:hover{color:var(--brand);border-color:#9dbdd0}
  #count{margin-left:auto;color:var(--muted);font-size:13px}
  .tablewrap{background:#fff;border:1px solid var(--line);border-radius:14px;overflow:auto;box-shadow:0 1px 2px rgba(15,23,42,.04)}
  table{width:100%;border-collapse:collapse;min-width:920px}
  thead th{position:sticky;top:0;background:#f8fafc;color:var(--muted);font-weight:600;font-size:12.5px;text-align:left;padding:12px 14px;border-bottom:1px solid var(--line);white-space:nowrap;z-index:1}
  tbody td{padding:12px 14px;border-bottom:1px solid #eef2f7;font-size:14px;vertical-align:top}
  tbody tr{cursor:pointer;transition:background .15s ease}
  tbody tr:hover{background:#f1f7fb}
  body.modal-open tbody tr:hover{background:transparent}
  tbody tr:last-child td{border-bottom:none}
  .id{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:12.5px;color:var(--muted);white-space:nowrap}
  .title{font-weight:600}
  .src{color:var(--muted);font-size:12.5px;white-space:nowrap}
  .date{color:var(--muted);font-size:12.5px;white-space:nowrap}
  .tlab{display:inline-block;font-size:10px;padding:0 4px;border-radius:4px;margin-right:4px;font-weight:600}
  .tlab-post{background:#e8f1fb;color:#0b3d5c}
  .tlab-page{background:#f1f5f9;color:#64748b}
  .badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}
  .b-proc{color:var(--amber);background:var(--amber-bg)}
  .b-replied{color:var(--orange);background:var(--orange-bg)}
  .b-open{color:var(--danger);background:var(--danger-bg)}
  .b-none{color:var(--gray);background:var(--gray-bg)}
  .b-done{color:var(--green);background:var(--green-bg)}
  .cat{font-size:12px;padding:2px 8px;border-radius:6px;background:#eef4f9;color:#0b3d5c;white-space:nowrap}
  .cat-ent{background:#fdf2f4;color:#a3122b}
  .srcb{display:inline-block;padding:1px 7px;border-radius:5px;font-size:11px;font-weight:600;margin-right:6px;vertical-align:1px;white-space:nowrap}
  .src-off{background:#e8f1fb;color:#0b3d5c}
  .src-media{background:#eef2f7;color:#475569}
  .src-plat{background:#fff4e5;color:#b45309}
  .src-soc{background:#fdecef;color:#a3122b}
  .plat-xhs{background:#fdecef;color:#a3122b}
  .plat-wb{background:#fff1e6;color:#c2410c}
  .plat-dy{background:#eef0f4;color:#111827}
  .social{margin-top:28px;scroll-margin-top:96px}
  .social h2{font-size:18px;margin:0 0 6px}
  .social .warn{color:#a3122b;font-size:12.5px;margin:0 0 12px;line-height:1.7}
  .social-tools{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:0 0 12px}
  .social-filter{display:flex;gap:8px;flex-wrap:wrap;margin:0}
  .social-tools .newonly{height:34px;font-size:12.5px}
  .social-filter button{border:1px solid var(--line);background:#fff;color:var(--muted);border-radius:999px;padding:4px 12px;font-size:12.5px;cursor:pointer}
  .social-filter button.on{background:var(--brand);border-color:var(--brand);color:#fff}
  .social-cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
  .scard{background:#fff;border:1px solid #f3d2d8;border-left:4px solid #c8102e;border-radius:10px;padding:10px 12px}
  .scard.is-new{border-color:#f0a9b8;border-left-color:#e11d48;background:linear-gradient(180deg,#fff7f9 0%,#fff 55%);box-shadow:0 2px 10px rgba(225,29,72,.08)}
  .scard h3{margin:4px 0 6px;font-size:14px;line-height:1.45}
  .scard p{margin:0 0 6px;font-size:12.5px;color:#475569;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
  .scard .meta{font-size:11.5px;color:var(--muted)}
  .copybtn{border:1px solid var(--line);background:#fff;color:var(--brand);border-radius:6px;font-size:11px;padding:1px 7px;cursor:pointer}
  .hint{color:var(--muted);font-size:12.5px;margin:10px 2px 0}
  .empty{padding:40px;text-align:center;color:var(--muted)}
  .cards{display:none}
  .grp{margin-bottom:14px}
  .grp-title{display:flex;justify-content:space-between;align-items:center;font-size:13px;font-weight:600;color:var(--muted);margin:4px 2px 8px}
  .bottomnav{display:none}
  .card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px 14px;cursor:pointer;transition:background .15s ease,border-color .15s ease,transform .15s ease;-webkit-tap-highlight-color:transparent}
  .card:hover{background:#f7fbfe;border-color:#c9dce8}
  .card:active{background:#eef6fb;transform:scale(.995)}
  body.modal-open .card:active,body.modal-open .card:hover{background:#fff;border-color:var(--line);transform:none}
  .card.is-new{border-color:#f0a9b8;border-left:4px solid #e11d48;background:linear-gradient(180deg,#fff7f9 0%,#fff 60%);box-shadow:0 2px 10px rgba(225,29,72,.08)}
  .card.is-new:hover{background:linear-gradient(180deg,#fff1f4 0%,#fff 60%);border-color:#e11d48}
  .newtag{display:inline-block;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:700;color:#fff;background:linear-gradient(135deg,#f43f5e,#be123c);white-space:nowrap;letter-spacing:.3px;box-shadow:0 1px 3px rgba(190,18,60,.28)}
  .newonly{display:inline-flex;align-items:center;gap:7px;height:38px;padding:0 12px 0 13px;border:1px solid rgba(225,29,72,.26)!important;border-radius:999px!important;background:linear-gradient(180deg,#fff 0%,#fff5f7 100%)!important;color:#be123c!important;font-size:13.5px;font-weight:600;letter-spacing:.01em;box-shadow:0 1px 2px rgba(15,23,42,.04),inset 0 1px 0 rgba(255,255,255,.9);transition:all .18s ease;white-space:nowrap}
  .newonly .dot{width:7px;height:7px;border-radius:50%;background:#e11d48;box-shadow:0 0 0 3px rgba(225,29,72,.12);flex:0 0 auto}
  .newonly .num{display:inline-grid;place-items:center;min-width:20px;height:20px;padding:0 6px;border-radius:999px;background:rgba(225,29,72,.10);color:#be123c;font-size:12px;font-weight:700}
  .newonly:hover{border-color:rgba(225,29,72,.5)!important;box-shadow:0 4px 14px rgba(225,29,72,.14);transform:translateY(-1px)}
  .newonly.on{background:linear-gradient(135deg,#f43f5e 0%,#be123c 100%)!important;color:#fff!important;border-color:#be123c!important;box-shadow:0 5px 18px rgba(190,18,60,.32)}
  .newonly.on .dot{background:#fff;box-shadow:0 0 0 3px rgba(255,255,255,.22)}
  .newonly.on .num{background:rgba(255,255,255,.2);color:#fff}
  .stat-new b{color:#ffe0e6}
  tbody tr.is-new{background:#fff7f9}
  tbody tr.is-new:hover{background:#fff1f4}
  body.modal-open tbody tr.is-new:hover{background:#fff7f9}
  .card .top{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:6px}
  .card h3{margin:0 0 6px;font-size:15.5px;line-height:1.45;font-weight:600}
  .card .meta{color:var(--muted);font-size:12px;display:flex;flex-wrap:wrap;gap:6px}
  .card .sum{color:#475569;font-size:13px;margin-top:6px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
  .modal{position:fixed;inset:0;background:rgba(15,23,42,0);backdrop-filter:blur(0);display:flex;align-items:center;justify-content:center;padding:20px;z-index:50;opacity:0;visibility:hidden;pointer-events:none;transition:opacity .22s ease,background .22s ease,backdrop-filter .22s ease,visibility 0s linear .22s}
  .modal.open{opacity:1;visibility:visible;pointer-events:auto;background:rgba(15,23,42,.55);backdrop-filter:blur(2px);transition:opacity .22s ease,background .22s ease,backdrop-filter .22s ease,visibility 0s}
  .panel-wrap{background:#fff;border:1px solid #dbe4ee;border-radius:16px;width:100%;max-width:760px;min-width:0;max-height:86vh;position:relative;box-shadow:0 24px 60px rgba(15,23,42,.30);opacity:0;transform:translateY(14px) scale(.98);transition:opacity .22s cubic-bezier(.22,.61,.36,1),transform .26s cubic-bezier(.22,.61,.36,1)}
  .modal.open .panel-wrap{opacity:1;transform:translateY(0) scale(1)}
  .panel{max-height:86vh;overflow:auto;padding:26px 28px;-webkit-overflow-scrolling:touch;border-radius:16px;overflow-wrap:anywhere;word-break:break-word}
  @media (prefers-reduced-motion:reduce){
    .modal,.modal.open,.panel-wrap,.modal.open .panel-wrap{transition:none}
  }
  .panel h2{margin:6px 0 4px;font-size:21px;line-height:1.45}
  .panel .meta{color:var(--muted);font-size:13px;margin-bottom:14px}
  .panel dl{display:grid;grid-template-columns:92px minmax(0,1fr);gap:12px 14px;margin:0}
  .panel dt{color:var(--muted);font-size:13px;padding-top:2px}
  .panel dd{margin:0;font-size:14px;padding-bottom:10px;border-bottom:1px dashed #e8eef6}
  .panel dl dd:last-child{border-bottom:0;padding-bottom:0}
  .panel-wrap .close{position:absolute;right:16px;top:14px;border:none;background:rgba(241,245,249,.95);backdrop-filter:blur(4px);width:32px;height:32px;border-radius:50%;font-size:18px;cursor:pointer;color:var(--muted);z-index:5;box-shadow:0 1px 4px rgba(15,23,42,.10);transition:background .15s ease,color .15s ease;-webkit-tap-highlight-color:transparent;-webkit-touch-callout:none;user-select:none;outline:none}
  .panel-wrap .close:hover{background:#e2e8f0;color:var(--ink)}
  .panel-wrap .close:focus{outline:none}
  .panel-wrap .close:focus-visible{outline:2px solid #94a3b8;outline-offset:2px}
  .panel a{color:var(--brand2)}
  .panel .quote{background:#f8fafc;border-left:3px solid #9dbdd0;padding:8px 12px;border-radius:0 8px 8px 0;color:#334155}
  footer{border-top:1px solid var(--line);margin-top:26px;padding:20px 0 30px;color:var(--muted);font-size:12.5px}
  @media (max-width:720px){
    .stats{grid-template-columns:repeat(2,1fr)}
    h1{font-size:24px}
    .panel dl{grid-template-columns:1fr}
  }
  @media (max-width:760px){
    .tablewrap{display:none}
    .cards{display:grid;gap:10px}
    .hero{padding:22px 0 16px}
    h1{font-size:22px}
    .sub{font-size:12.5px;margin-bottom:14px}
    .stats{grid-template-columns:repeat(2,1fr);gap:10px}
    .social-cards{grid-template-columns:1fr}
    .installBtn{display:flex;align-items:center;justify-content:center;gap:6px;margin:12px auto 0;background:rgba(255,255,255,.14);border:1px solid rgba(255,255,255,.38);color:#fff;border-radius:999px;padding:7px 18px;font-size:12.5px}
    .stat{padding:12px 10px;border-radius:10px}
    .stat-tag{right:6px;bottom:6px;font-size:8.5px;padding:1px 4px}
    .stat b{font-size:26px}
    .stat span{font-size:10.5px;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .brief{flex:1 1 100%}
    .tabpane{scroll-margin-top:96px}
    .tabs{position:sticky;top:0;z-index:22;background:rgba(246,248,251,.97);backdrop-filter:blur(8px);margin:0 0 4px}
    .tabs button{padding:9px 18px;font-size:15px}
    .toolbar{position:sticky;top:46px;z-index:20;background:rgba(246,248,251,.97);backdrop-filter:blur(8px);padding:8px 0;margin:0 0 10px;flex-wrap:nowrap}
    .toolbar input{flex:1 1 auto;min-width:0;font-size:16px;height:36px}
    .filterToggle{display:inline-flex;align-items:center;justify-content:center;height:36px;padding:0 14px;border:1px solid var(--line);border-radius:9px;background:#fff;color:var(--brand);font-size:14px;flex:0 0 auto}
    .filters{display:none;position:absolute;left:0;right:0;top:48px;background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px;box-shadow:0 14px 34px rgba(15,23,42,.16);flex-direction:column;gap:10px;z-index:25}
    .filters.open{display:flex}
    .filters select{width:100%;height:38px;font-size:16px}
    .filters button{width:100%;height:38px}
    #count{display:none}
    .modal{align-items:flex-end;padding:0}
    .panel-wrap{max-width:none;width:100%;max-height:92vh;border-radius:18px 18px 0 0;transform:translateY(40px) scale(1)}
    .modal.open .panel-wrap{transform:translateY(0) scale(1)}
    .panel{max-height:92vh;padding:30px 18px calc(26px + env(safe-area-inset-bottom));border-radius:18px 18px 0 0}
    .panel-wrap::before{content:"";position:absolute;top:9px;left:50%;transform:translateX(-50%);width:42px;height:4px;border-radius:2px;background:#d7e0ea;z-index:6}
    .panel-wrap .close{top:16px}
    .panel h2{font-size:18px}
    footer{padding-bottom:calc(20px + env(safe-area-inset-bottom))}
    main{padding-bottom:78px}
    .bottomnav{display:flex;position:fixed;left:0;right:0;bottom:0;z-index:30;background:#fff;border-top:1px solid var(--line);padding:6px 0 calc(6px + env(safe-area-inset-bottom));box-shadow:0 -2px 10px rgba(15,23,42,.06)}
    .bottomnav button{flex:1;border:0;background:none;color:var(--muted);font-size:13px;padding:7px 0;cursor:pointer;display:flex;flex-direction:column;align-items:center;gap:2px}
    .bottomnav button b{font-size:11px;font-weight:600;line-height:1}
    .bottomnav button.on b{color:var(--brand)}
    .stat{padding:10px 12px}
    .stat b{font-size:22px}
    .grp{scroll-margin-top:112px}
  }
  @media (min-width:761px) and (max-width:1080px){
    .tablewrap{display:none}
    .cards{display:block}
    .grp{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
    .grp-title{grid-column:1/-1;margin-top:2px}
    .stat b{font-size:22px}
    .hero{padding:26px 0 20px}
  }
</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <div class="kicker">武汉市 · 民生与涉企诉求线索库</div>
    <h1>武汉诉求线索看板</h1>
    <p class="sub">公开线索归集 · 可溯源 · 已脱敏 · 剔除已办结事项</p>
    <div class="stats" id="stats"></div>
    <div class="stats-note">社媒发现为未核验内容，单独统计，不计入正式线索总数</div>
    <div class="brief-bar">
      <div class="brief brief-new" id="newRow"><span class="bi">🆕</span><span class="txt bt" id="newNote"></span></div>
    </div>
    <p class="update-note" role="status" aria-live="polite"><span class="dot"></span>数据<b>每 6 小时</b>自动更新<span class="sep">·</span>更新时刻 <b>00:00 / 06:00 / 12:00 / 18:00</b><span class="sep">·</span>最近更新 <b id="lastUpdate">—</b></p>
    <button id="installBtn" class="installBtn" type="button">安装到桌面</button>
  </div>
</header>
<main class="wrap">
  <div class="tabs" id="tabs">
    <button type="button" data-tab="main" class="on">正式线索 <b id="tabMainCount">0</b></button>
    <button type="button" data-tab="social">社媒发现 <b id="tabSocialCount">0</b></button>
  </div>
  <div class="tabpane on" id="paneMain">
  <div class="toolbar">
    <input id="q" type="search" placeholder="搜索标题、摘要、承办单位、编号…">
    <button id="newOnly" class="newonly" type="button" title="只看本轮新增线索"><span class="dot"></span>本轮新增 <span class="num" id="newCountBtn">0</span></button>
    <button id="filterToggle" class="filterToggle" type="button">筛选</button>
    <div class="filters" id="filters">
      <select id="cat"><option value="">全部类别</option></select>
      <select id="status"><option value="">全部状态</option></select>
      <select id="src"><option value="">全部渠道</option></select>
      <select id="srctype">
        <option value="">全部来源类型</option>
        <option value="官方">官方</option>
        <option value="媒体">媒体</option>
        <option value="平台">平台</option>
        <option value="其他">其他</option>
      </select>
      <select id="sort">
        <option value="post_desc" selected>留言时间 新→旧</option>
        <option value="page_desc">页面发布日期 新→旧</option>
        <option value="found_desc">首次发现 新→旧</option>
        <option value="id_asc">编号 旧→新</option>
        <option value="id_desc">编号 新→旧</option>
      </select>
      <button id="reset" type="button">重置</button>
    </div>
    <span id="count"></span>
  </div>
  <div class="tablewrap">
    <table>
      <thead><tr><th>编号</th><th>类别</th><th>标题</th><th>渠道</th><th>留言/发布</th><th>状态</th><th>核验</th></tr></thead>
      <tbody id="rows"></tbody>
    </table>
  </div>
  <div id="cards" class="cards"></div>
  <p class="hint">点击任意一条查看诉求摘要、投诉人（脱敏）、承办单位、状态依据与原文链接。</p>
  </div>
  <div class="tabpane" id="paneSocial">
  <section id="social" class="social">
    <h2>社媒发现（未核验，请自行甄别）</h2>
    <p class="warn">以下内容来自小红书等用户发帖，仅作线索发现，未经官方核实，不构成事实认定；请自行甄别，注意保护个人信息。<br>手机端跳转 App 可能失败（笔记被删/私密/深链限制）：可点「复制链接」在浏览器或 App 内打开，或按标题搜索。</p>
    <div class="social-tools">
      <div class="social-filter" id="socialFilter"></div>
      <button id="socialNewOnly" class="newonly" type="button" title="只看本轮新增社媒线索"><span class="dot"></span>本轮新增 <span class="num" id="socNewCountBtn">0</span></button>
    </div>
    <div id="socialCards" class="social-cards"></div>
  </section>
  </div>
</main>
<footer>
  <div class="wrap">
    <div id="gen"></div>
    <div style="margin-top:6px">数据来源：武汉市政府门户“来信公示”、委办局来信公示、武汉城市留言板、人民网领导留言板、黑猫投诉等公开页面。投诉人信息已按规范脱敏，不含身份证号、房号等敏感信息；内容仅反映公开页面记载，不构成对事实的最终认定。</div>
    <div style="margin-top:6px">时间说明：<span class="tlab tlab-post">留言</span>实际留言/投诉时间 · <span class="tlab tlab-page">发布</span>页面发布日期（来源只给日期时使用）</div>
    <div style="margin-top:6px">来源标签：<span class="srcb src-off">官方</span>政府/官方平台 · <span class="srcb src-media">媒体</span>官媒报道 · <span class="srcb src-plat">平台</span>黑猫等投诉平台 · <span class="srcb src-soc">社媒</span>用户发布，未核验</div>
    <div style="margin-top:6px">维护：服务器 systemd 定时任务，每 6 小时自动归集；台账与逐期报告见 GitHub 仓库。</div>
    <div style="margin-top:6px">__CB_STATUS__</div>
    <div style="margin-top:6px">访问不畅时：请稍后重试，或向分享者索取离线 HTML 文件（本站支持 PWA 离线查看）。</div>
  </div>
</footer>
<nav class="bottomnav" id="bottomnav">
  <button type="button" data-cat="" class="on"><b id="navAll">0</b>全部</button>
  <button type="button" data-cat="民生"><b id="navCivil">0</b>民生</button>
  <button type="button" data-cat="涉企"><b id="navEnt">0</b>涉企</button>
  <button type="button" data-cat="__social"><b id="navSoc">0</b>社媒</button>
</nav>
<div class="modal" id="modal">
  <div class="panel-wrap">
    <button class="close" id="close" type="button" aria-label="关闭">×</button>
    <div class="panel">
      <div id="detail"></div>
    </div>
  </div>
</div>
<div class="modal" id="helpModal">
  <div class="panel-wrap">
    <button class="close" id="helpClose" type="button" aria-label="关闭">×</button>
    <div class="panel">
      <h2>安装到桌面</h2>
      <p id="helpBody" style="font-size:14px;color:#334155;white-space:pre-line"></p>
      <p style="font-size:12.5px;color:var(--muted);margin-top:10px">装好后从桌面图标启动，全屏无地址栏；首次联网打开过后可离线查看。</p>
    </div>
  </div>
</div>
<script>
const DATA = __DATA__;
const SOCIAL = __SOCIAL__;
const TOTALS = __TOTALS__;
const NEW_COUNT = __NEWCOUNT__;
const NEW_BASIS = __NEWBASIS__;
const SOC_NEW_COUNT = __SOCNEWCOUNT__;
let socialPlat = "";
let newOnly = false;
let socialNewOnly = false;

const esc = s => String(s == null ? "" : s)
  .replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")
  .replace(/"/g,"&quot;").replace(/'/g,"&#39;");

const fmtDate = s => {
  if(!s) return "";
  const t = String(s).replace("T"," ").replace("+08:00","");
  return t.length >= 16 ? t.slice(0,16) : t.slice(0,10);
};
const hasPostTime = x => /^\d{4}-\d{2}-\d{2}/.test(String(x.post_time || ""));
const pageTimeOf = x => String(x.published_at || x.page_date || "");
const sortTimeOf = (x, mode) => mode === "page_desc" ? pageTimeOf(x)
  : mode === "found_desc" ? String(x.first_seen || x.last_verified || "")
  : (hasPostTime(x) ? String(x.post_time).replace(" ", "T") : pageTimeOf(x));
function timeCell(x){
  if(hasPostTime(x)) return `<span class="tlab tlab-post">留言</span>${esc(fmtDate(x.post_time))}`;
  return `<span class="tlab tlab-page">发布</span>${esc(fmtDate(pageTimeOf(x)))}`;
}

const statusClass = s => {
  if(/已办结|已解决/.test(s)) return "b-done";
  if(/已回复未办结/.test(s)) return "b-replied";
  if(/处理中/.test(s)) return "b-proc";
  if(/未办结/.test(s)) return "b-open";
  return "b-none";
};

const catClass = c => c === "涉企" ? "cat cat-ent" : "cat";

function sourceType(x){
  const ch = String(x.channel || "");
  const fp = String(x.fingerprint || "");
  if(/小红书|微博|抖音|贴吧/.test(ch) || fp.indexOf("xhs") === 0) return "社媒";
  if(/黑猫/.test(ch)) return "平台";
  if(/留言板|来信公示|政府|人民网|12345/.test(ch)) return "官方";
  if(/日报|广电|新闻|极目|荆楚/.test(ch)) return "媒体";
  return "其他";
}
function srcClass(x){
  const t = sourceType(x);
  return t === "官方" ? "src-off" : t === "媒体" ? "src-media" : t === "平台" ? "src-plat" : t === "社媒" ? "src-soc" : "src-media";
}
function platClass(p){
  const s = String(p || "");
  if(/小红书/.test(s)) return "plat-xhs";
  if(/微博/.test(s)) return "plat-wb";
  if(/抖音|快手/.test(s)) return "plat-dy";
  return "src-soc";
}
let sorted = DATA.slice();

function sortBy(mode){
  const arr = DATA.slice();
  if(mode === "id_asc") arr.sort((a,b)=> String(a.id||"").localeCompare(String(b.id||"")));
  else if(mode === "page_desc" || mode === "found_desc" || mode === "post_desc")
    arr.sort((a,b)=> sortTimeOf(b,mode).localeCompare(sortTimeOf(a,mode)));
  else arr.sort((a,b)=> String(b.id||"").localeCompare(String(a.id||"")));
  return arr;
}

function cardHtml(x){
  const idx = sorted.indexOf(x);
  return `<article class="card${x.__is_new?" is-new":""}" data-i="${idx}">
      <div class="top">
        ${x.__is_new?'<span class="newtag">本轮新增</span>':""}
        <span class="badge ${statusClass(x.status)}">${esc(x.status)}</span>
        <span class="${catClass(x.category)}">${esc(x.category)}</span>
        <span class="srcb ${srcClass(x)}">${sourceType(x)}</span>
        <span class="date">${esc(x.verify_level)} 级</span>
      </div>
      <h3>${esc(x.title)}</h3>
      <div class="meta"><span>${esc(x.id)}</span><span>${timeCell(x)}</span><span>${esc(x.channel)}</span></div>
      <div class="sum">${esc(x.summary)}</div>
    </article>`;
}

function uniq(key){  return [...new Set(sorted.map(x=>x[key]).filter(Boolean))];
}

function initSelects(){
  uniq("category").forEach(v=>{
    const o=document.createElement("option"); o.value=v; o.textContent=v; cat.appendChild(o);
  });
  uniq("status").forEach(v=>{
    const o=document.createElement("option"); o.value=v; o.textContent=v; document.getElementById("status").appendChild(o);
  });
  const srcKey = x => x.channel;
  [...new Set(sorted.map(srcKey).filter(Boolean))].forEach(v=>{
    const o=document.createElement("option"); o.value=v; o.textContent=v.length>22?v.slice(0,22)+"…":v; src.appendChild(o);
  });
}

function renderSocial(){
  const el = document.getElementById("socialCards");
  const plats = ["", "小红书", "微博", "抖音"];
  const counts = { "": SOCIAL.length };
  plats.slice(1).forEach(p=>{ counts[p] = SOCIAL.filter(s=>s.platform===p).length; });
  document.getElementById("socialFilter").innerHTML = plats.map(p=>
    `<button type="button" data-plat="${p}" class="${socialPlat===p?"on":""}">${p||"全部"} ${counts[p]||0}</button>`
  ).join("");

  // 平台筛选 + 本轮新增筛选，按发现时间倒序：最新的排最前
  const list = SOCIAL.filter(s=>{
    if(socialPlat && s.platform!==socialPlat) return false;
    if(socialNewOnly && !s.__is_new) return false;
    return true;
  }).sort((a,b)=> String(b.found_at||"").localeCompare(String(a.found_at||"")));
  // 同步「只看新增」按钮激活态
  document.getElementById("socialNewOnly").classList.toggle("on", socialNewOnly);
  if(!list.length){
    el.innerHTML = `<div class="empty">${socialNewOnly?"本轮无新增社媒线索":"本期暂无社媒发现"}</div>`;
  } else {
    el.innerHTML = list.map(s=>`<article class="scard${s.__is_new?" is-new":""}">
      <div class="top">${s.__is_new?'<span class="newtag">本轮新增</span>':""}<span class="srcb ${platClass(s.platform)}">${esc(s.platform||"社媒")}</span><span class="date">${esc(fmtDate(s.found_at))} 发现</span></div>
      <h3>${esc(s.title)}</h3>
      <p>${esc(s.summary)}</p>
      <div class="meta">关键词：${esc(s.keyword||"")} · <a href="${esc(s.url)}" target="_blank" rel="noopener">查看原帖</a> · <button class="copybtn" type="button" data-url="${esc(s.url)}">复制链接</button> · 未核验</div>
    </article>`).join("");
  }
  document.getElementById("navSoc").textContent = String(SOCIAL.length);
  document.getElementById("tabSocialCount").textContent = String(TOTALS.social);
}

function renderStats(list){  const total=TOTALS.total;
  const civil=TOTALS.civil;
  const ent=TOTALS.ent;
  const items=[["总数",total,"","",""],["民生",civil,"","",""],["涉企",ent,"","",""],["社媒",TOTALS.social," stat-social","social","未核验"]];
  stats.innerHTML = items.map(([k,v,cls,tab,tag])=>`<div class="stat${cls}"${tab?` data-tab="${tab}" role="button" tabindex="0" style="cursor:pointer"`:""}${tag?` title="${k}发现未核验，不计入正式线索总数"`:""}><b>${v}</b><span>${k}</span>${tag?`<span class="stat-tag">${tag}</span>`:""}</div>`).join("");
}

function render(){
  sorted = sortBy(document.getElementById("sort").value);
  const q=(document.getElementById("q").value||"").trim().toLowerCase();
  const c=cat.value, s=document.getElementById("status").value, sr=src.value;
  const st=document.getElementById("srctype").value;
  const list=sorted.filter(x=>{
    if(newOnly && !x.__is_new) return false;
    if(c && x.category!==c) return false;
    if(s && x.status!==s) return false;
    if(sr && x.channel!==sr) return false;
    if(st && sourceType(x)!==st) return false;
    if(q){
      const hay=[x.id,x.title,x.summary,x.handler,x.channel,x.ref_no].join(" ").toLowerCase();
      if(!hay.includes(q)) return false;
    }
    return true;
  });
  count.textContent = `当前 ${list.length} / ${sorted.length} 条`;
  if(!list.length){
    rows.innerHTML = `<tr><td colspan="7"><div class="empty">没有匹配的线索</div></td></tr>`;
    document.getElementById("cards").innerHTML = `<div class="empty">没有匹配的线索</div>`;
    return;
  }
  rows.innerHTML = list.map((x,i)=>{
    const idx = sorted.indexOf(x);
    return `<tr class="${x.__is_new?"is-new":""}" data-i="${idx}">
      <td class="id">${x.__is_new?'<span class="newtag">新</span> ':""}${esc(x.id)}</td>
      <td><span class="${catClass(x.category)}">${esc(x.category)}</span></td>
      <td class="title">${esc(x.title)}</td>
      <td class="src"><span class="srcb ${srcClass(x)}">${sourceType(x)}</span>${esc(x.channel)}</td>
      <td class="date">${timeCell(x)}</td>
      <td><span class="badge ${statusClass(x.status)}">${esc(x.status)}</span></td>
      <td class="date">${esc(x.verify_level)}</td>
    </tr>`;
  }).join("");
  const groups = new Map();
  list.forEach(x=>{
    const k = x.category || "其他";
    if(!groups.has(k)) groups.set(k, []);
    groups.get(k).push(x);
  });
  const order = ["民生","涉企"];
  const keys = [...groups.keys()].sort((a,b)=>{
    const ia = order.indexOf(a), ib = order.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
  document.getElementById("cards").innerHTML = keys.map(k=>`
    <section class="grp" data-cat="${esc(k)}">
      <div class="grp-title"><span>${esc(k)}</span><span>${groups.get(k).length} 条</span></div>
      ${groups.get(k).map(cardHtml).join("")}
    </section>`).join("");
  updateNav();
}

function openDetail(i){
  const x=sorted[i]; if(!x) return;
  const link = x.channel_url || x.source_url || "";
  detail.innerHTML = `
    <div class="meta">${esc(x.id)} · ${esc(x.category)} · ${hasPostTime(x)? "留言时间 "+esc(fmtDate(x.post_time)) : "页面发布日期 "+esc(fmtDate(pageTimeOf(x)))}</div>
    <h2>${esc(x.title)}</h2>
    <div class="meta">${esc(x.channel)}${x.ref_no? " · 编号 "+esc(x.ref_no):""}</div>
    <dl>
      <dt>留言时间</dt><dd>${x.post_time? esc(fmtDate(x.post_time)) : "原文未显示"}</dd>
      <dt>页面发布日期</dt><dd>${esc(fmtDate(pageTimeOf(x))) || "原文未载"}</dd>
      <dt>诉求摘要</dt><dd>${esc(x.summary)}</dd>
      <dt>投诉人</dt><dd>${esc(x.complainant || "未披露")}</dd>
      <dt>承办单位</dt><dd>${esc(x.handler || "原文未载")}</dd>
      <dt>当前状态</dt><dd><span class="badge ${statusClass(x.status)}">${esc(x.status)}</span></dd>
      <dt>状态依据</dt><dd class="quote">${esc(x.status_evidence || "原文未载")}</dd>
      <dt>溯源</dt><dd>${esc(x.verify_level)} 级 · ${esc(x.confidence || "")}置信度${x.notes? " · "+esc(x.notes):""}</dd>
      <dt>原文链接</dt><dd>${link? `<a href="${esc(link)}" target="_blank" rel="noopener">${esc(link)}</a>` : "无"}</dd>
      <dt>去重指纹</dt><dd class="id">${esc(x.fingerprint || "")}</dd>
    </dl>`;
  if(document.activeElement && document.activeElement.blur) document.activeElement.blur();
  // 每次打开都从顶部开始：重置弹窗滚动容器，避免沿用上一张卡片关闭时的位置
  const scroller = detail.parentElement;
  if(scroller && typeof scroller.scrollTo === "function") scroller.scrollTo(0,0);
  else if(scroller) scroller.scrollTop = 0;
  modal.classList.add("open");
  document.body.classList.add("modal-open");
}

function closeModal(){
  modal.classList.remove("open");
  document.body.classList.remove("modal-open");
}

document.getElementById("rows").addEventListener("click", e=>{
  const tr=e.target.closest("tr[data-i]"); if(tr) openDetail(Number(tr.dataset.i));
});
document.getElementById("cards").addEventListener("click", e=>{
  const c=e.target.closest(".card[data-i]"); if(c) openDetail(Number(c.dataset.i));
});

function updateNav(){
  const cur = cat.value || "";
  document.querySelectorAll("#bottomnav button").forEach(b=>{
    b.classList.toggle("on", (b.dataset.cat || "") === cur);
  });
}

function initNavCounts(){
  navAll.textContent = TOTALS.total;
  navCivil.textContent = TOTALS.civil;
  navEnt.textContent = TOTALS.ent;
  document.getElementById("tabMainCount").textContent = String(TOTALS.total);
}

// 滚动到标签栏（吸顶栏本身），让 hero 完整滚出视野、条目紧贴标签栏下方；
// 这样不会因 pane 的 scroll-margin 残留空白而露出 hero 底部的「安装到桌面」按钮
function scrollToEntries(name){
  const tabs = document.getElementById("tabs");
  if(!tabs){ window.scrollTo({top:0, behavior:"smooth"}); return; }
  // 直接滚到标签栏绝对位置，让上方 hero 完整离开视野、标签栏紧贴顶部
  const y = tabs.getBoundingClientRect().top + window.pageYOffset;
  window.scrollTo({top:y, behavior:"smooth"});
}

function switchTab(name, opts){
  document.querySelectorAll("#tabs button").forEach(b=>b.classList.toggle("on", b.dataset.tab===name));
  document.getElementById("paneMain").classList.toggle("on", name==="main");
  document.getElementById("paneSocial").classList.toggle("on", name==="social");
  // 同步底栏：社媒标签高亮底栏「社媒」，正式线索标签按当前分类高亮
  document.querySelectorAll("#bottomnav button").forEach(b=>{
    const isSoc = (b.dataset.cat || "") === "__social";
    b.classList.toggle("on", name==="social" ? isSoc : !isSoc && (b.dataset.cat||"")===(cat.value||""));
  });
  if(!opts || opts.scroll !== false){ scrollToEntries(name); }
}

document.getElementById("stats").addEventListener("click", e=>{
  const s = e.target.closest("[data-tab]"); if(!s) return;
  switchTab(s.dataset.tab);
});

document.getElementById("tabs").addEventListener("click", e=>{
  const b = e.target.closest("button[data-tab]"); if(!b) return;
  switchTab(b.dataset.tab);
});

document.getElementById("socialCards").addEventListener("click", e=>{
  const b = e.target.closest(".copybtn"); if(!b) return;
  const url = b.dataset.url || "";
  const done = ()=>{ b.textContent = "已复制"; setTimeout(()=>{ b.textContent = "复制链接"; }, 1500); };
  const fallback = ()=>{
    const ta = document.createElement("textarea");
    ta.value = url; document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); done(); } catch(_){}
    document.body.removeChild(ta);
  };
  if(navigator.clipboard && window.isSecureContext){
    navigator.clipboard.writeText(url).then(done).catch(fallback);
  } else { fallback(); }
});

document.getElementById("socialFilter").addEventListener("click", e=>{
  const b = e.target.closest("button[data-plat]"); if(!b) return;
  socialPlat = b.dataset.plat || "";
  renderSocial();
});

// 社媒只看本轮新增
document.getElementById("socialNewOnly").addEventListener("click", ()=>{
  socialNewOnly = !socialNewOnly;
  renderSocial();
});

document.getElementById("bottomnav").addEventListener("click", e=>{
  const b = e.target.closest("button[data-cat]"); if(!b) return;
  if(b.dataset.cat === "__social"){
    switchTab("social");  // 定位到社媒条目顶部
    return;
  }
  switchTab("main", {scroll:false});
  cat.value = b.dataset.cat || "";
  render();
  requestAnimationFrame(()=>{
    const c = cat.value;
    if(c){
      const g = document.querySelector(`.grp[data-cat="${c}"]`);
      if(g){ g.scrollIntoView({behavior:"smooth", block:"start"}); return; }
    }
    scrollToEntries("main");  // 全部：定位到正式线索条目顶部
  });
});
document.getElementById("close").addEventListener("click", closeModal);
modal.addEventListener("click", e=>{ if(e.target===modal) closeModal(); });
document.addEventListener("keydown", e=>{ if(e.key==="Escape") closeModal(); });
["q","cat","status","src","sort","srctype"].forEach(id=>{
  const el=document.getElementById(id);
  el.addEventListener(el.tagName==="INPUT"?"input":"change", render);
});
reset.addEventListener("click", ()=>{ document.getElementById("q").value=""; cat.value=""; document.getElementById("status").value=""; src.value=""; document.getElementById("srctype").value=""; document.getElementById("sort").value="post_desc"; document.getElementById("filters").classList.remove("open"); socialPlat=""; newOnly=false; socialNewOnly=false; document.getElementById("newOnly").classList.remove("on"); render(); renderSocial(); });

// 只看本轮新增：切换筛选状态并重绘
document.getElementById("newOnly").addEventListener("click", ()=>{
  newOnly = !newOnly;
  document.getElementById("newOnly").classList.toggle("on", newOnly);
  switchTab("main");
  render();
});

const filtersEl = document.getElementById("filters");
document.getElementById("filterToggle").addEventListener("click", ()=>filtersEl.classList.toggle("open"));
filtersEl.addEventListener("change", ()=>filtersEl.classList.remove("open"));
document.addEventListener("click", e=>{
  if(!filtersEl.contains(e.target) && e.target.id !== "filterToggle") filtersEl.classList.remove("open");
});

document.getElementById("gen").textContent = "生成时间：" + __GEN__ + " · 覆盖窗口 __WINDOW__";
document.getElementById("lastUpdate").textContent = NEW_BASIS.replace("最新采集批次","").trim();
document.getElementById("newCountBtn").textContent = String(NEW_COUNT);
document.getElementById("socNewCountBtn").textContent = String(SOC_NEW_COUNT);
document.getElementById("newNote").innerHTML = NEW_COUNT > 0 ? `<span>本轮新增 <b>${NEW_COUNT} 条</b> · 社媒 <b>${SOC_NEW_COUNT} 条</b></span><span class="l2">已标红，点「本轮新增」可只看新线索</span>` : `<span>本轮无新增线索</span><span class="l2">${NEW_BASIS}</span>`;
initSelects(); initNavCounts(); renderStats(sorted); render(); renderSocial();

let deferredPrompt = null;
let installed = false;
window.addEventListener("beforeinstallprompt", e=>{ e.preventDefault(); deferredPrompt = e; });
window.addEventListener("appinstalled", ()=>{ installed = true; });

function showInstallHelp(prefix){
  const ua = navigator.userAgent;
  let msg;
  if(/MicroMessenger/i.test(ua)) msg = "你在微信内置浏览器里：点右上角「…」→「在浏览器打开」，再在浏览器菜单里选「安装应用 / 添加到主屏幕」。";
  else if(/QQ\//i.test(ua)) msg = "QQ 内置浏览器不支持安装：点右上角「…」→「在浏览器打开」，再用 Chrome 打开本页。";
  else if(/iPhone|iPad|iPod/i.test(ua)) msg = "Safari：点底部「分享」按钮 →「添加到主屏幕」。";
  else if(/HONOR|Huawei|HMSCore|MagicUI/i.test(ua)) msg = "荣耀/华为自带浏览器多数版本没有「添加到桌面」，也不会弹安装框。\n\n可试：\n1) 点「书签」→ 长按本页书签 →「添加到桌面」；\n2) 点「分享」→ 分享面板里找「添加到主屏幕」；\n3) 都没有就装 Chrome，打开本页 →「⋮ → 安装应用」，才是全屏、可离线的版本。";
  else msg = "Chrome：点右上角「⋮」→「安装应用」或「添加到主屏幕」；若没有这一项，先刷新一次页面再试。";
  document.getElementById("helpBody").textContent = (prefix ? prefix + "\n\n" : "") + msg;
  if(document.activeElement && document.activeElement.blur) document.activeElement.blur();
  document.getElementById("helpModal").classList.add("open");
}

document.getElementById("installBtn").addEventListener("click", async ()=>{
  if(installed) return;
  if(deferredPrompt){
    try { deferredPrompt.prompt(); }
    catch(_) { deferredPrompt = null; showInstallHelp("安装框没有弹出："); return; }
    setTimeout(()=>{ if(!installed) showInstallHelp("如果安装框没有出现，请按下面的方式操作："); }, 2500);
    try { await deferredPrompt.userChoice; } catch(_){}
    deferredPrompt = null;
    return;
  }
  showInstallHelp();
});
document.getElementById("helpClose").addEventListener("click", ()=>document.getElementById("helpModal").classList.remove("open"));
document.getElementById("helpModal").addEventListener("click", e=>{ if(e.target.id==="helpModal") e.target.classList.remove("open"); });

if ("serviceWorker" in navigator && location.protocol === "https:") {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("./sw.js", { updateViaCache: "none" }).then((reg) => {
      reg.update().catch(() => {});            // 每次打开主动检查新版 SW（缓存版本号变更即触发清旧缓存）
      setInterval(() => reg.update().catch(() => {}), 3600000); // 页面常开时每小时检查一次
    }).catch(() => {});
  });
}
</script>
</body>
</html>
"""


def main() -> int:
    if not LEDGER.exists():
        print(f"未找到台账：{LEDGER}")
        return 1
    rows = []
    for lineno, line in enumerate(LEDGER.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception as exc:  # noqa: BLE001
            print(f"第 {lineno} 行无法解析：{exc}")
            return 1
    if not rows:
        print("台账为空，先生成线索后再看板")
        return 1

    social_raw = []
    social_file = BASE / "数据" / "社媒发现.jsonl"
    if social_file.exists():
        for line in social_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    social_raw.append(json.loads(line))
                except Exception:
                    pass

    # 社媒区清洗：采集阶段按关键词标 platform，常把黑猫/消保/新闻/留言板误标成小红书。
    # 展示层按 URL 域名纠正：只留真社媒（小红书/微博/抖音/快手），非社媒一律剔除；
    # 再与正式台账按 URL/标题去重，避免社媒区重复展示已入库事项。
    def _norm_url(u):
        s = str(u or "").strip().lower()
        s = re.sub(r"^https?://", "", s)
        s = re.sub(r"^www\.", "", s)
        return s.split("#")[0].rstrip("/")

    def _social_platform(url):
        host = _norm_url(url)
        if "xiaohongshu.com" in host or "xhslink.com" in host:
            return "小红书"
        if "douyin.com" in host or "kuaishou.com" in host:
            return "抖音" if "douyin" in host else "快手"
        if "tousu" in host:  # 黑猫投诉 tousu.sina.com.cn 等属正式投诉平台，不算社媒
            return None
        # m.weibo.cn / weibo.cn / weibo.com / sina 新闻均为微博系社媒
        if "weibo.cn" in host or "weibo.com" in host or "sina.com" in host:
            return "微博"
        return None  # 消保/新闻/政府留言板等一律不算社媒

    # 正式台账已有的 URL/标题集合（含 mirrors）
    ledger_urls = set()
    ledger_titles = set()
    for x in rows:
        for k in ("source_url", "channel_url"):
            if x.get(k):
                ledger_urls.add(_norm_url(x[k]))
        for m in (x.get("mirrors") or []):
            if isinstance(m, dict) and m.get("url"):
                ledger_urls.add(_norm_url(m["url"]))
            elif isinstance(m, str):
                ledger_urls.add(_norm_url(m))
        if x.get("title"):
            ledger_titles.add(re.sub(r"\s+", "", str(x["title"])))

    # 小红书 360 兜底检索只给"搜索摘要…未核验"空壳，无真实诉求，占位数且误导。
    # 判定：摘要是搜索摘要套话、或标题是榜单/汇总噪声——只过滤小红书（其他平台摘要质量稳定）。
    def _is_hollow(s, real):
        if real != "小红书":
            return False
        title = str(s.get("title") or "")
        summary = str(s.get("summary") or "")
        if re.search(r"榜单|今日榜单|汇总|合集|排行榜", title):
            return True
        if re.search(r"搜索摘要|仅为.{0,12}标题|内容仅为搜索摘要|仅作线索标现", summary) and len(summary) < 60:
            return True
        return False

    # 小红书质量门槛（2026-12-05 收紧）：词池轮换后混入大量"避雷/攻略"标题党。
    # 规则：① 标题是科普/攻略/清单/榜单（律师法律/攻略/指南/必看/N招/留心/经验/清单/有用吗…）→ 剔除；
    #       ② 标题是情绪吐槽（避雷/离谱/坑/吐槽/遇雷/血泪/遭罪/糟心/避坑…）且摘要无"硬证据"→ 剔除。
    # 硬证据 = 金额数字 或 官方/法律行动（12315/12345/报警/举报/投诉/卫健委/税务）
    #          或 具体损害事实（中毒/吃出异物/丢件/关店失联/停工/欠薪/退款/商改住/被指…）。
    # 用户明确：有具体名但只用"避雷"措辞、无硬细节的也算无效。只作用于小红书。
    _XHS_GUIDE = re.compile(r"攻略|指南|必看|清单|律师|法律|颁布|\d+招|劝大家|留心|注意细节|经验|心得|干货|教程|必读|有用吗|今日榜单|汇总|上了武汉城市留言板")
    _XHS_EMOTION = re.compile(r"避雷|离谱|真坑|太坑|坑人|吐槽|遇雷|遇坑|血泪|一言难尽|只坑|遭罪|糟心|恶心|不堪入目|很坑|最坑|这操作|新坑|避坑|不爽")
    _XHS_HARD = re.compile(r"\d+元|\d+万|\d+块|\d+%|12315|12345|报警|举报|起诉|投诉|卫健委|税务|中毒|吃出|异物|苍蝇|虫子|丢件|关店|闭店|失联|停工|烂尾|押金不退|不退押金|强扣|拖欠|欠薪|被指|伪造|违规|商改住|无证|拍照车牌|不送电|退款|退费|维权|死亡|致死")
    # 空壳：标题像诉求但摘要明确说没内容/未点名/细节未核验。
    _XHS_EMPTY = re.compile(r"未点名|正文细节未核验|具体诉求未核验|具体情形未核验|具体事项未核实|具体门店.{0,8}未核验|细节未核验|内容未核实")
    # 非诉求帖：新闻资讯（有救了/终于交付）、生活社交（想练/姐妹们/求推荐）、泛提醒（买房警惕/险些被骗）。
    _XHS_NONLEAD = re.compile(r"有救了|终于交付|想练|姐妹们|求推荐|找搭子|险些被骗|买房警惕|警惕[:：]")
    # 纯猜测（尚无事实）：很可能要|怀疑…跑路|疑似要。
    _XHS_GUESS = re.compile(r"很可能要|疑似要|怀疑.{0,8}跑路")

    def _is_low_quality(s, real):
        if real != "小红书":
            return False
        title = str(s.get("title") or "")
        summary = str(s.get("summary") or "")
        if _XHS_GUIDE.search(title):
            return True
        if _XHS_EMOTION.search(title) and not _XHS_HARD.search(summary):
            return True
        if _XHS_EMPTY.search(summary):
            return True
        if _XHS_NONLEAD.search(title):
            return True
        if _XHS_GUESS.search(title):
            return True
        return False

    social_rows = []
    dropped_nonsocial = dropped_dup = dropped_hollow = dropped_lowq = 0
    for s in social_raw:
        real = _social_platform(s.get("url"))
        if not real:
            dropped_nonsocial += 1
            continue
        if _norm_url(s.get("url")) in ledger_urls or re.sub(r"\s+", "", str(s.get("title") or "")) in ledger_titles:
            dropped_dup += 1
            continue
        if _is_hollow(s, real):
            dropped_hollow += 1
            continue
        if _is_low_quality(s, real):
            dropped_lowq += 1
            continue
        s = dict(s)
        s["platform"] = real  # 用 URL 判定的真实平台覆盖采集标记
        social_rows.append(s)
    print(f"社媒清洗：原始 {len(social_raw)} 条，剔除非社媒 {dropped_nonsocial} 条，剔除与台账重复 {dropped_dup} 条，剔除小红书空壳 {dropped_hollow} 条，剔除小红书低质 {dropped_lowq} 条，保留 {len(social_rows)} 条")

    display_rows, cap_note = cap_rows(rows)

    # 本轮新增：以 first_seen 最新采集批次（精确到分钟）为新增，稳定且幂等——
    # 不依赖跨机共享的状态文件（那样谁先生成谁就把"新增"吃掉），任意机器重复生成结果一致。
    # 每轮 dsh 归集写入条目时 first_seen 取该轮时间，故最新批次即"上一次刷新得到的新条目"。
    latest_seen = max((str(x.get("first_seen") or "")[:16] for x in rows), default="")
    new_ids = {str(x.get("id")) for x in rows if str(x.get("first_seen") or "")[:16] == latest_seen}
    new_basis = f"最新采集批次 {latest_seen.replace('T',' ')}"
    for x in display_rows:
        x["__is_new"] = str(x.get("id")) in new_ids
    print(f"本轮新增标记：{new_basis} {len(new_ids)} 条")

    # 社媒新增：同样按 found_at 最新批次（与正式线索同轮采集，规则一致、幂等）
    latest_social = max((str(s.get("found_at") or "")[:16] for s in social_rows), default="")
    social_new_count = 0
    for s in social_rows:
        s["__is_new"] = str(s.get("found_at") or "")[:16] == latest_social
        if s["__is_new"]:
            social_new_count += 1
    print(f"社媒本轮新增标记：最新批次 {latest_social.replace('T',' ')} {social_new_count} 条")

    social_total = len(social_rows)
    if social_total > SOCIAL_CAP:
        social_rows = sorted(social_rows, key=lambda s: str(s.get("found_at") or ""), reverse=True)[:SOCIAL_CAP]
        social_rows.sort(key=lambda s: str(s.get("found_at") or ""))
        print(f"社媒展示上限：最近 {SOCIAL_CAP} 条 / 共 {social_total} 条")

    totals = {
        "total": len(rows),
        "civil": sum(1 for x in rows if x.get("category") == "民生"),
        "ent": sum(1 for x in rows if x.get("category") == "涉企"),
        "social": social_total,
        "shown": len(display_rows),
        "social_shown": len(social_rows),
    }

    data_js = json.dumps(display_rows, ensure_ascii=False).replace("</", "<\\/")
    gen = datetime.now().strftime("%Y-%m-%d %H:%M") + " · " + cap_note
    window = "2026-10-26 至 2026-11-25"

    cb_status = "国内镜像（CloudBase）：暂未配置"
    status_file = BASE / "数据" / "cloudbase_status.json"
    if status_file.exists():
        try:
            st = json.loads(status_file.read_text(encoding="utf-8"))
            at = str(st.get("at", "")).replace("T", " ")[:16]
            ok = bool(st.get("ok"))
            cb_status = "国内镜像（CloudBase）最近同步：" + at + (" ✅" if ok else " ⚠️ 失败（请检查 CLI 登录态）")
        except Exception:
            cb_status = "国内镜像（CloudBase）：状态文件读取失败"

    html_text = (
        TEMPLATE.replace("__DATA__", data_js)
        .replace("__SOCIAL__", json.dumps(social_rows, ensure_ascii=False).replace("</", "<\\/"))
        .replace("__TOTALS__", json.dumps(totals, ensure_ascii=False))
        .replace("__GEN__", json.dumps(gen, ensure_ascii=False))
        .replace("__WINDOW__", window)
        .replace("__NEWCOUNT__", str(len(new_ids)))
        .replace("__NEWBASIS__", json.dumps(new_basis, ensure_ascii=False))
        .replace("__SOCNEWCOUNT__", str(social_new_count))
        .replace("__CB_STATUS__", cb_status)
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html_text, encoding="utf-8")
    print(f"已生成 {len(display_rows)} 条（台账共 {len(rows)} 条）-> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())












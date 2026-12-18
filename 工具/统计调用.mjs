// 统计最近一次会话的工具调用次数，追加到 数据/调用统计.jsonl
// 用法：node 工具/统计调用.mjs [--session <id>] [--dry]
// 依赖 Node 22+ 的 zlib.zstdDecompressSync 读取 session.v4.jsonl.zstd
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

const DRY = process.argv.includes('--dry');
const here = path.dirname(fileURLToPath(import.meta.url));
const BASE = path.resolve(here, '..');
const DSH_HOME = process.env.DSH_HOME || path.join(os.homedir(), '.dsh');
const OUT = path.join(BASE, '数据', '调用统计.jsonl');
const SEARCH_UNIT = 0.005; // 元/次（DeepSeek Search API，5 元/千次）

function decode(file) {
  const buf = fs.readFileSync(file);
  if (file.endsWith('.zstd')) {
    if (typeof zlib.zstdDecompressSync !== 'function') return null;
    return zlib.zstdDecompressSync(buf).toString('utf8');
  }
  return buf.toString('utf8');
}

function allSessions() {
  const root = path.join(DSH_HOME, 'sessions');
  const found = [];
  if (!fs.existsSync(root)) return found;
  for (const cwdDir of fs.readdirSync(root, { withFileTypes: true })) {
    if (!cwdDir.isDirectory()) continue;
    const cwdPath = path.join(root, cwdDir.name);
    for (const s of fs.readdirSync(cwdPath, { withFileTypes: true })) {
      if (!s.isDirectory()) continue;
      const dir = path.join(cwdPath, s.name);
      const file = fs.readdirSync(dir).find((f) => f.startsWith('session.v4.jsonl'));
      if (!file) continue;
      const full = path.join(dir, file);
      found.push({ id: s.name, file: full, cwdDir: cwdDir.name, mtime: fs.statSync(full).mtimeMs });
    }
  }
  found.sort((a, b) => b.mtime - a.mtime);
  return found;
}

function countSession(file) {
  const text = decode(file);
  if (!text) return null;
  const counts = {};
  let start = null, end = null, turns = 0, queries = 0, msgIn = 0, msgOut = 0;
  const xhs = new Set();
  for (const line of text.split('\n')) {
    if (!line) continue;
    let o;
    try { o = JSON.parse(line); } catch { continue; }
    if (o.type === 'session' && o.createdAt) start = o.createdAt;
    if (typeof o.time === 'number') end = o.time;
    if (o.type === 'turn/start') turns += 1;
    if (o.type === 'tool/call') {
      const n = (o.data && o.data.name) || '?';
      counts[n] = (counts[n] || 0) + 1;
      if (n === 'web_search') {
        // 一次 web_search 调用可携带多个 queries，每个 query 都是一次计费请求
        try {
          const a = JSON.parse((o.data && o.data.arguments) || '{}');
          queries += Array.isArray(a.queries) ? a.queries.length : 1;
        } catch { queries += 1; }
      }
    }
    if (o.type === 'tool/result') {
      for (const m of line.matchAll(/xiaohongshu\.com\/(?:explore|discovery\/item)\/[A-Za-z0-9]+/g)) {
        xhs.add(m[0]);
      }
      // 搜小红书.py 会打印 `# 调用 N 次 Messages 搜索 [{"q":...,"in":5737,"out":371}]`
      // 会话日志里引号是转义的（\"in\":），所以正则要兼容反斜杠
      if (line.includes('Messages 搜索')) {
        for (const m of line.matchAll(/\\?"in\\?":\s*(\d+)[,}]\s*\\?"out\\?":\s*(\d+)/g)) {
          msgIn += Number(m[1]);
          msgOut += Number(m[2]);
        }
      }
    }
  }
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  const ws = counts.web_search || 0;
  return { start, end, turns, total, web_search: ws, search_queries: queries, xhs_links: xhs.size, msg_in: msgIn, msg_out: msgOut, web_fetch: counts.web_fetch || 0, read: counts.read || 0, bash: counts.bash || 0, counts };
}

const args = process.argv.slice(2);
const sidIdx = args.indexOf('--session');
let target = null;
if (sidIdx >= 0 && args[sidIdx + 1]) {
  target = allSessions().find((s) => s.id === args[sidIdx + 1]) || null;
} else {
  target = allSessions().find((s) => s.cwdDir.includes('wuhan-leads')) || allSessions()[0] || null;
}

if (!target) { console.log('统计调用: 未找到会话'); process.exit(0); }
const c = countSession(target.file);
if (!c) { console.log('统计调用: 会话无法解压（Node 不支持 zstd？）'); process.exit(0); }

const MSG_IN_UNIT = 2.0 / 1e6;   // 元/token（deepseek-flash 高峰输入价，空闲减半）
const MSG_OUT_UNIT = 8.0 / 1e6;  // 元/token（高峰输出价，空闲减半）

const searchCost = Number((c.search_queries * SEARCH_UNIT).toFixed(3));
const xhsCost = Number((c.msg_in * MSG_IN_UNIT + c.msg_out * MSG_OUT_UNIT).toFixed(3));

const row = {
  at: new Date().toISOString(),
  session: target.id,
  start: c.start ? new Date(c.start).toISOString() : null,
  turns: c.turns,
  total: c.total,
  web_search: c.web_search,
  search_queries: c.search_queries,
  xhs_links: c.xhs_links,
  xhs_msg_tokens_in: c.msg_in,
  xhs_msg_tokens_out: c.msg_out,
  web_fetch: c.web_fetch,
  read: c.read,
  bash: c.bash,
  other: c.total - c.web_search - c.web_fetch - c.read - c.bash,
  search_cost_cny: searchCost,
  xhs_cost_cny: xhsCost,
  total_cost_cny: Number((searchCost + xhsCost).toFixed(3)),
};

console.log(`统计调用: ${row.session} 总调用 ${row.total}（搜索 ${row.web_search} 次=查询 ${row.search_queries} 条 / 小红书口径 ${row.xhs_links} 链接 / 抓取 ${row.web_fetch}）`);
console.log(`成本: Search API ¥${row.search_cost_cny} + 小红书 Messages ¥${row.xhs_cost_cny}（${row.xhs_msg_tokens_in}+${row.xhs_msg_tokens_out} tok）= 合计 ¥${row.total_cost_cny}/期（高峰价上限，空闲时段约减半）`);

// 幂等：同一 session 只保留一行（重跑不会重复计数）
let lines = [];
let hadOwn = false;
if (fs.existsSync(OUT)) {
  lines = fs.readFileSync(OUT, 'utf8').split('\n').filter(Boolean).filter((l) => {
    try {
      const o = JSON.parse(l);
      if (o.session === row.session) { hadOwn = true; return false; }
      return true;
    } catch { return true; }
  });
}
const prev = (() => {
  if (!lines.length) return null;
  try { return JSON.parse(lines[lines.length - 1]); } catch { return null; }
})();

// 断供告警：小红书链接连续两期为 0，写 error.log（不阻塞归集）
try {
  if (prev && (prev.xhs_links || 0) === 0 && row.xhs_links === 0) {
    const line = `${new Date().toISOString()} xhs dry: 连续两期小红书链接为 0（${prev.session} / ${row.session}）\n`;
    fs.appendFileSync(path.join(BASE, 'logs', 'error.log'), line, 'utf8');
    console.log('告警: 小红书连续两期为 0，已记 logs/error.log');
  }
} catch { /* 统计失败不影响归集 */ }

// 写入前自检：汇总行关键字段必须是有限数字，任何一项跑偏都不写，
// 避免畸形统计行污染 jsonl（历史出现过 search_queries 被写成数组的情形）。
const NUM_FIELDS = ['total', 'web_search', 'search_queries', 'xhs_links',
  'search_cost_cny', 'xhs_cost_cny', 'total_cost_cny'];
const badField = NUM_FIELDS.find((k) => typeof row[k] !== 'number' || !Number.isFinite(row[k]));
if (badField) {
  console.error(`统计格式校验失败：${badField} 不是有效数字，跳过写入`);
  try {
    fs.appendFileSync(path.join(BASE, 'logs', 'error.log'),
      `${new Date().toISOString()} 统计格式校验失败：${badField}=${JSON.stringify(row[badField])}，跳过本行\n`, 'utf8');
  } catch { /* 告警失败不影响主流程 */ }
  process.exit(0);
}

if (!DRY) {
  lines.push(JSON.stringify(row));
  const tmp = OUT + '.tmp';
  fs.writeFileSync(tmp, lines.join('\n') + '\n', 'utf8');
  fs.renameSync(tmp, OUT);
  console.log(`已写入 ${lines.length} 行（本 session ${hadOwn ? '覆盖旧行' : '新增'}）`);
}

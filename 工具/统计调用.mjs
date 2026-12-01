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
  let start = null, end = null, turns = 0, queries = 0;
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
    }
  }
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  const ws = counts.web_search || 0;
  return { start, end, turns, total, web_search: ws, search_queries: queries, xhs_links: xhs.size, web_fetch: counts.web_fetch || 0, read: counts.read || 0, bash: counts.bash || 0, counts };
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

const row = {
  at: new Date().toISOString(),
  session: target.id,
  start: c.start ? new Date(c.start).toISOString() : null,
  turns: c.turns,
  total: c.total,
  web_search: c.web_search,
  search_queries: c.search_queries,
  xhs_links: c.xhs_links,
  web_fetch: c.web_fetch,
  read: c.read,
  bash: c.bash,
  other: c.total - c.web_search - c.web_fetch - c.read - c.bash,
  search_cost_cny: Number((c.search_queries * SEARCH_UNIT).toFixed(3)),
};

console.log(`统计调用: ${row.session} 总调用 ${row.total}（搜索 ${row.web_search} 次=查询 ${row.search_queries} 条 / 小红书链接 ${row.xhs_links} / 抓取 ${row.web_fetch}），搜索成本约 ${row.search_cost_cny} 元`);

// 断供告警：小红书链接连续两期为 0，写 error.log（不阻塞归集）
try {
  const prev = fs.existsSync(OUT)
    ? fs.readFileSync(OUT, 'utf8').trim().split('\n').filter(Boolean).pop()
    : null;
  if (prev) {
    const p = JSON.parse(prev);
    if ((p.xhs_links || 0) === 0 && row.xhs_links === 0) {
      const line = `${new Date().toISOString()} xhs dry: 连续两期小红书链接为 0（${p.session} / ${row.session}）\n`;
      fs.appendFileSync(path.join(BASE, 'logs', 'error.log'), line, 'utf8');
      console.log('告警: 小红书连续两期为 0，已记 logs/error.log');
    }
  }
} catch { /* 统计失败不影响归集 */ }
if (!DRY) {
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.appendFileSync(OUT, JSON.stringify(row) + '\n', 'utf8');
}

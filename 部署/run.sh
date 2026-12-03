#!/usr/bin/env bash
# 每期执行：headless 归集 -> 刷新看板 -> 同步 CloudBase -> 推送 GitHub
set -u

APP=/opt/wuhan-leads
# dsh 的 bin 用 env node，必须把 Node24 放 PATH 最前
for d in /opt/node24 /opt/node22; do
  if [ -x "$d/bin/dsh" ]; then export PATH="$d/bin:$PATH"; fi
done
cd "${APP}" || exit 1
mkdir -p logs

if [ -f /etc/wuhan-leads.env ]; then set -a; . /etc/wuhan-leads.env; set +a; fi
if [ -f "${APP}/.env" ]; then set -a; . "${APP}/.env"; set +a; fi
if [ -z "${WORKBUDDY_BRIDGE_TOKEN:-}" ]; then
  echo "$(date '+%F %T') WORKBUDDY_BRIDGE_TOKEN 未设置，跳过" >> logs/error.log
  exit 2
fi
# WorkBuddy 桥健康检查（模型走本地 8790 端口）
if ! curl -sS -o /dev/null http://127.0.0.1:8790/health 2>/dev/null; then
  echo "$(date '+%F %T') WorkBuddy 桥未就绪，尝试拉起" >> logs/error.log
  systemctl start wb-bridge.service 2>/dev/null || true
  sleep 3
fi

# 凭据到期提醒（2026-12-02 加）：从 /v1/identity 读 auth.expiresAt，
# 剩余 ≤3 天每天告警、≤1 天（当日）用醒目告警；不阻塞归集，只写 error.log。
# 上游登录过期无法自动续期，必须人工重新登录；提前提醒可避免看板断档。
if command -v python3 >/dev/null 2>&1; then
  IDENT=$(curl -sS --max-time 8 http://127.0.0.1:8790/v1/identity -H "Authorization: Bearer ${WORKBUDDY_BRIDGE_TOKEN}" 2>/dev/null || true)
  if [ -n "${IDENT}" ]; then
    EXPIRY_WARN=$(printf '%s' "${IDENT}" | python3 -c '
import sys, json, datetime
try:
    d = json.load(sys.stdin)
    exp = d.get("auth", {}).get("expiresAt", "")
    if not exp:
        print(""); sys.exit(0)
    # 服务器 Python 3.6 无 fromisoformat：expiresAt 形如 2026-12-30T05:00:52.522Z，
    # 取前 19 字符按 UTC 解析即可（桥返回的是 UTC）
    from datetime import datetime, timezone
    t = datetime.strptime(exp[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    days = (t - datetime.now(timezone.utc)).total_seconds() / 86400
    if days <= 0:
        print("EXPIRED|" + exp)
    elif days <= 1:
        print("TODAY|%.1f|%s" % (days, exp))
    elif days <= 3:
        print("SOON|%.1f|%s" % (days, exp))
    else:
        print("")
except Exception:
    print("")
' 2>/dev/null || true)
    case "${EXPIRY_WARN}" in
      TODAY*)
        echo "$(date '+%F %T') 【紧急】WorkBuddy 登录凭据今天到期！请立即重新登录（POST /v1/auth/device），否则下一期归集将空跑。详情: ${EXPIRY_WARN}" >> logs/error.log ;;
      SOON*)
        echo "$(date '+%F %T') 【提醒】WorkBuddy 登录凭据 3 天内到期，请尽快重新登录。详情: ${EXPIRY_WARN}" >> logs/error.log ;;
      EXPIRED*)
        echo "$(date '+%F %T') 【已过期】WorkBuddy 登录凭据已过期，请立即重新登录。详情: ${EXPIRY_WARN}" >> logs/error.log ;;
    esac
  fi
fi

# 模型兜底：免费 hy4flash-free 被账号级 429 限流时，切到同名低成本 hy4flash (x0.03) 保证定时执行
PATCH=/root/.dsh/profiles/headless/cordis.patch.yml
PROBE_MODEL() {
  curl -sS --max-time 20 http://127.0.0.1:8790/v1/chat/completions \
    -H "Authorization: Bearer ${WORKBUDDY_BRIDGE_TOKEN}" -H "Content-Type: application/json" \
    --data-binary "{\"model\":\"$1\",\"messages\":[{\"role\":\"user\",\"content\":\"x\"}],\"max_tokens\":1}" 2>/dev/null
}
restore_model() {
  if [ -f "${PATCH}.fallback-bak" ]; then
    mv -f "${PATCH}.fallback-bak" "${PATCH}"
  fi
}
if PROBE_MODEL hy4flash-free | grep -qE '6004|429|频率限制|超出频率|不可用'; then
  echo "$(date '+%F %T') hy4flash-free 被限流，尝试兜底 hy4flash (x0.03)" >> logs/error.log
  if PROBE_MODEL hy4flash | grep -qE '6004|429|频率限制|超出频率|不可用'; then
    echo "$(date '+%F %T') hy4flash 也被限流，跳过本轮；下次 timer 自动重试" >> logs/error.log
    exit 0
  fi
  # 两个模型都探测通过后才临时切换；trap 保证本期结束/异常都恢复默认
  cp -a "${PATCH}" "${PATCH}.fallback-bak"
  trap restore_model EXIT
  sed -i 's/model: hy4flash-free/model: hy4flash/' "${PATCH}"
  echo "$(date '+%F %T') 已临时切换默认模型为 hy4flash (x0.03)，本期结束后恢复" >> logs/error.log
fi

LOG="logs/run-$(date +%F_%H%M).log"
find logs -name 'run-*.log' -mtime +30 -delete 2>/dev/null || true

echo "$(date '+%F %T') start" >> "${LOG}"
dsh --profile headless --permission-mode workspace-write --approval-policy never \
    < "${APP}/部署/任务.txt" >> "${LOG}" 2>&1
RC=$?

# 统计本期工具调用与搜索查询数（只读会话日志；失败不影响主流程）
if command -v node >/dev/null 2>&1 && [ -f 工具/统计调用.mjs ]; then
  node 工具/统计调用.mjs >> "${LOG}" 2>&1 || echo "$(date '+%F %T') call stats failed" >> logs/error.log
fi

# 空跑/认证失败防护（2026-12-02 加）：
# 上游登录过期时 dsh 会零工具调用空跑，旧逻辑照常生成看板/部署/推送，
# 导致看板悄悄停在旧批次、还把空数据提交。这里一旦发现立即中止发布，
# 不生成/部署/推送空数据，并让 systemd 记失败，便于及时发现（timer 下轮仍会重试）。
PUB_GUARD=0
GUARD_REASON=""
if grep -qiE 'login expired|upstream_auth_error|no local login credential|bad or missing token' "${LOG}"; then
  echo "$(date '+%F %T') 归集防护：WorkBuddy 上游登录态失效，本轮中止（需重新登录）" >> logs/error.log
  PUB_GUARD=1
  GUARD_REASON="auth-expired"
fi
LAST_STAT=$(tail -n 1 数据/调用统计.jsonl 2>/dev/null || true)
if [ "${PUB_GUARD}" -eq 0 ] && [ -n "${LAST_STAT}" ]; then
  TOTAL_CALLS=$(printf '%s' "${LAST_STAT}" | python3 -c 'import sys,json; print(json.loads(sys.stdin.read()).get("total",-1))' 2>/dev/null || echo -1)
  if [ "${TOTAL_CALLS}" = "0" ]; then
    echo "$(date '+%F %T') 归集防护：本期工具调用为 0（空跑），本轮中止发布" >> logs/error.log
    PUB_GUARD=1
    GUARD_REASON="zero-calls"
  fi
fi
if [ "${PUB_GUARD}" -ne 0 ]; then
  # 醒目告警：一行 ALERT 前缀，便于 grep / 外部监控抓取
  echo "$(date '+%F %T') ALERT: 本期未发布 reason=${GUARD_REASON} rc=${RC}（查 logs/error.log 与 ${LOG}）" >> logs/error.log
  echo "$(date '+%F %T') done rc=${RC} (publish guarded: ${GUARD_REASON}, not deployed)" >> "${LOG}"
  exit 3
fi

# 报告只保留最近 100 期
if [ -d 报告 ]; then
  ls -1 报告/*.md 2>/dev/null | grep -v '/进度\.md$' | sort | head -n -100 | while read -r old; do rm -f "$old"; done
fi

# 首轮生成看板（供 CloudBase 部署与 GitHub 推送）
if command -v python3 >/dev/null 2>&1; then
  python3 工具/生成看板.py >> "${LOG}" 2>&1 || true
  [ -f 看板/index.html ] && cp 看板/index.html index.html
fi

# 自动校验（不阻塞归集，结果写入 数据/校验结果.json 并记日志）
if command -v python3 >/dev/null 2>&1 && [ -f 工具/校验数据.py ]; then
  python3 工具/校验数据.py --quiet --json 数据/校验结果.json >> "${LOG}" 2>&1
  VRC=$?
  [ "${VRC}" -ne 0 ] && echo "$(date '+%F %T') data validate failed rc=${VRC}" >> logs/error.log
fi

# 台账按月归档（非破坏性，仅写 数据/归档/，不随仓库同步）
if command -v python3 >/dev/null 2>&1 && [ -f 工具/归档台账.py ]; then
  python3 工具/归档台账.py >> "${LOG}" 2>&1 || echo "$(date '+%F %T') archive failed" >> logs/error.log
fi

# 同步到腾讯云 CloudBase（国内镜像），并记录状态供页脚展示
TCB_CLI=/opt/cloudbase-cli/bin/tcb
TCB_ENV="${TCB_ENV:-whtvzzzx-d7gcnr78x597bb5ef}"
CB_OK=false
if [ -x "${TCB_CLI}" ] && [ -f 看板/index.html ]; then
  rm -rf .deploy-site && mkdir -p .deploy-site
  cp 看板/index.html .deploy-site/index.html
  for f in manifest.webmanifest sw.js icon-180.png icon-192.png icon-512.png icon-maskable-512.png go.html; do
    [ -f "$f" ] && cp "$f" .deploy-site/
  done
  if "${TCB_CLI}" hosting deploy .deploy-site -e "${TCB_ENV}" --concurrency 10 >> "${LOG}" 2>&1; then
    CB_OK=true
  else
    echo "$(date '+%F %T') cloudbase deploy failed" >> logs/error.log
  fi
  python3 - "${CB_OK}" "${TCB_ENV}" <<'PY' >> "${LOG}" 2>&1 || true
import datetime, json, sys
ok = sys.argv[1] == "true"
json.dump(
    {"at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
     "ok": ok, "env": sys.argv[2]},
    open("数据/cloudbase_status.json", "w", encoding="utf-8"),
    ensure_ascii=False,
)
PY
  # 带上同步状态再生成一次看板，并重新部署，保证 CloudBase 页脚也是最新状态
  if command -v python3 >/dev/null 2>&1; then
    python3 工具/生成看板.py >> "${LOG}" 2>&1 || true
    [ -f 看板/index.html ] && cp 看板/index.html index.html
    cp 看板/index.html .deploy-site/index.html 2>/dev/null
    "${TCB_CLI}" hosting deploy .deploy-site -e "${TCB_ENV}" --concurrency 10 >> "${LOG}" 2>&1 || true
  fi
fi

# 推送 GitHub（deploy key）
# 双机（服务器 + 本机）都会写这个仓库，且都可能重写历史；推送策略必须对两边对称、可自愈。
KEY="${APP}/.ssh_deploy_key"
[ -f "${KEY}" ] || KEY=/root/.ssh/wuhan_deploy
export GIT_SSH_COMMAND="ssh -i ${KEY} -o IdentitiesOnly=yes -o UserKnownHostsFile=/root/.ssh/known_hosts"
GIT_USER="wuhan-leads-agent"; GIT_MAIL="agent@users.noreply.github.com"

sync_remote() {
  # fetch 失败（VPN/网络/认证）直接跳过，绝不硬推
  git fetch origin main >> "${LOG}" 2>&1 || {
    echo "$(date '+%F %T') fetch 失败，跳过本轮推送" >> logs/error.log
    return 1
  }

  ahead=$(git rev-list --count origin/main..HEAD 2>/dev/null || echo 0)
  behind=$(git rev-list --count HEAD..origin/main 2>/dev/null || echo 0)

  if [ "${behind}" -eq 0 ]; then
    return 0                      # 本地已含远端（或完全一致），直接 push
  fi
  if [ "${ahead}" -eq 0 ]; then
    # 本地无独有提交：快进对齐（含远端 force-push 重写历史的场景）
    git reset --hard origin/main >> "${LOG}" 2>&1 || return 1
    return 0
  fi

  # 真分叉：两台机器各写了内容。用 -X theirs 自动解冲突——
  # 台账/报告/看板是 append 型，冲突时保留本地刚生成的新数据；git 还会自动 drop 已在上游的重复提交。
  if ! git -c user.name="${GIT_USER}" -c user.email="${GIT_MAIL}" \
       rebase -X theirs origin/main >> "${LOG}" 2>&1; then
    git rebase --abort 2>/dev/null || true
    echo "$(date '+%F %T') rebase 自动解冲突失败，放弃本轮推送（下轮重试，绝不硬推分叉状态）" >> logs/error.log
    return 1
  fi

  # 接力/配置类文档不是 append 型，本地旧值不应覆盖另一台机器的修正：一律取远端版本。
  # AGENTS.md 不在发布仓库，勿列（checkout 不存在的文件会失败）
  for f in '报告/进度.md' 'README.md' 'README-运维说明.md'; do
    if ! git diff --quiet origin/main -- "$f" 2>/dev/null; then
      git checkout origin/main -- "$f" 2>/dev/null && git add -- "$f" 2>/dev/null
    fi
  done
  if ! git diff --cached --quiet 2>/dev/null; then
    git -c user.name="${GIT_USER}" -c user.email="${GIT_MAIL}" commit --amend --no-edit >> "${LOG}" 2>&1 || true
  fi
  return 0
}

# 先提交让工作区和暂存区都干净（git rebase 要求两者都干净）
git add -A >> "${LOG}" 2>&1
if ! git diff --cached --quiet; then
  git -c user.name="${GIT_USER}" -c user.email="${GIT_MAIL}" \
      commit -m "自动归集 $(date '+%F %H:%M')" >> "${LOG}" 2>&1
fi

pushed=0
for attempt in 1 2 3; do
  if ! sync_remote; then
    echo "$(date '+%F %T') sync attempt ${attempt} failed" >> logs/error.log
    sleep $((attempt * 5))
    continue
  fi
  if git push origin main >> "${LOG}" 2>&1; then pushed=1; break; fi
  echo "$(date '+%F %T') push attempt ${attempt} failed" >> logs/error.log
  sleep $((attempt * 5))
done
[ "${pushed}" = "1" ] || echo "$(date '+%F %T') push failed after retries; next run retries" >> logs/error.log

echo "$(date '+%F %T') done rc=${RC}" >> "${LOG}"
exit ${RC}




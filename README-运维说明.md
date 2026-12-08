# wuhan-leads 服务器部署运维说明

## 环境事实（实测）

- 服务器：`172.32.18.2:22`，root。
  - 旧笔记本 KZ：密钥 `C:\Users\KZ\.ssh\id_ed25519`（历史路径）。
  - 家里 NUC（2026-11-28 起）：专用密钥 `C:\Users\NUC\AppData\Local\wuhan-maintain\id_ed25519`（公钥已加进服务器 `/root/.ssh/authorized_keys`，注释 `nuc-verify-2026-11-28`）。此密钥在持久目录、不在 D 盘沙箱区，权限正常。
  - 连接命令（务必带 `IdentitiesOnly=yes`，否则 SSH 会尝试 agent 里其他密钥导致 Permission denied；
    同时必须指定 `UserKnownHostsFile` 指向持久目录下随密钥一起保存的 known_hosts，否则 SSH 只读
    `C:\Users\NUC\.ssh\known_hosts`，会因找不到主机密钥报 `Host key verification failed`）：
    ```
    ssh -o IdentitiesOnly=yes -o UserKnownHostsFile=C:\Users\NUC\AppData\Local\wuhan-maintain\known_hosts -i C:\Users\NUC\AppData\Local\wuhan-maintain\id_ed25519 root@172.32.18.2
    ```
    - 服务器主机密钥（`172.32.18.2` ED25519）已写在 `C:\Users\NUC\AppData\Local\wuhan-maintain\known_hosts`
      和 `D:\dsh\wuhan_known_hosts`，指纹 `SHA256:Ag8k63cIuv27zhraXJdl7KgvfyKEuRYBpVXC3ArcgyY`。
      不需要也不应该用 `StrictHostKeyChecking=no` 绕过。
    Windows 自带 OpenSSH 在 `C:\Windows\System32\OpenSSH\ssh.exe`。
  - 本机 git：系统 PATH 里没有，随 GitHub Desktop 安装，实际路径
    `C:\Users\NUC\AppData\Local\GitHubDesktop\app-3.7.0\resources\app\git\cmd\git.exe`（版本 2.56.1.windows.1）。
    用这个 git 推 GitHub 时要用系统 OpenSSH（GitHub 认证密钥是 `C:\Users\NUC\.ssh\id_ed25519`）：
    设 `$env:GIT_SSH = 'C:\Windows\System32\OpenSSH\ssh.exe'` 再执行 `git fetch`/`git push`；
    直接用 Git 自带 ssh.exe 在 DSH 沙箱里会报 `couldn't create signal pipe, Win32 error 5`。
  - **服务器 `/root/.ssh/authorized_keys` 现有 3 把公钥**（2026-11-28 清理后）：① `kevinzhwq@Gitee`（指纹 `2uvhJAOt…`，Gitee 系，旧设备）；② `gitee`（`DqecBh7B…`，Gitee 系）；③ `nuc-verify-2026-11-28`（`4Mzs+DEH0…`，当前 NUC 持久密钥，日常维护就用这把）。
    - 已删除僵尸公钥 `nuc-workbuddy`（`JPYZOPZC…`）：其私钥在早前清理中丢失、本机全盘无残留，永远配不上，故移除。删除前备份在 `/root/.ssh/authorized_keys.bak-20261128-cleanup`，需要可恢复。
    - 另有更早备份 `authorized_keys.bak-20261126`（3 把）。VPN 出口 IP 会变，不必按 IP 对应机器。
- 系统：CentOS 8.5.2111，glibc 2.28，kernel 4.18（Node 官方 Tier 1 最低线，刚好够）
- 硬件：40 核 / 30G 内存 / 66G 可用磁盘
- **隔离安装**：Node **v24.22.3** 在 `/opt/node24`，dsh `0.2.2-rc.5` 全局装在其下；系统 Node 18 (`/usr/bin/node`) 不动，小程序 `/opt/aigc/server/app.js` 与 hannews `/opt/hannews-adp/server/src/app.js` 不受影响（实测两个进程仍存活、minio active）
- 工作目录：`/opt/wuhan-leads`，含 `规则/ 工具/ 数据/ reports/ logs/`
- 专用 deploy key：`/opt/wuhan-leads/.ssh_deploy_key`（公钥 `.pub`），git 配置 `/opt/wuhan-leads/.ssh_config`

## 两项已完成（2026-11-28）

1. ~~DeepSeek API Key~~ 已弃用：模型改走 WorkBuddy 免费桥（默认 `hy4flash-free`，credit=0），见 [部署/服务器WorkBuddy改造.md](部署/服务器WorkBuddy改造.md)。原 `DEEPSEEK_API_KEY` 行仍保留在 `/etc/wuhan-leads.env` 作备用，回滚方法见该文档。
2. ~~GitHub Deploy key 上线~~ 已完成：`/opt/wuhan-leads/.ssh_deploy_key` 已配 remote 并验证可推送；run.sh 推送前加 `git fetch && git rebase origin/main`，双机维护不再冲突。
   - 例外（实测 2026-11-30）：若 `git fetch` 提示 `forced update`（远端重写历史，如清理 `.work/` 的 force push），**不要 rebase**（会逐个重放、冲突成灾）。先确认本地改动已包含在远端（比对提交信息/内容），再 `git reset --hard origin/main` 对齐。该次对齐后本地 `HEAD=adc6a9a`、`rev-list=0 0`。

## 素材同步

本地需要搬到服务器 `/opt/wuhan-leads/` 的：`规则/`、`工具/`、`数据/`、以及**任务提示词**（写成 `/opt/wuhan-leads/任务.txt`）。路径告诉我，我来搬。

## 手动跑一期

```bash
export PATH=/opt/node24/bin:$PATH
cd /opt/wuhan-leads
dsh --profile headless --permission-mode workspace-write --approval-policy never "$(cat 任务.txt)"
```

## KZ 笔记本维护流程（2026-12-02 补）

在旧笔记本 KZ 上改代码、推送、部署前，按此走，避免双机冲突：

1. **先拉最新、核对 HEAD 再改**：`git fetch origin && git rebase origin/main`（本地有未提交改动要先 `commit` 再 rebase），然后 `git log -1 --oneline` 确认 HEAD 已到远端最新（以 `git log -1 origin/main` 为准，当前为 `7532ffe`；不要硬记某个提交号，每次 fetch 后以远端为准）。若 `git fetch` 提示 `forced update`，不要 rebase，确认本地改动已在远端后用 `git reset --hard origin/main` 对齐。
   - **不要跳过这步**：KZ 若停在旧版本直接维护会踩三个坑——① 没有 `部署/任务.txt` 的社媒 id 必填规则（`110eb3a`），手动归集写出无 id 条目会让 GitHub Actions `validate` 变红；② 没有 `工具/搜小红书.py` 的 20 组词池轮换（`1c7c929`），小红书产出趋近 0；③ 没有 `工具/更新线上.py` 的最新 `sync_remote`（`be2b3b4` 起），推送可能重演 non-fast-forward 连拒。
2. **改完推送**：直接 `git push origin main`。`工具/更新线上.py` 部署脚本的推送段已内置 `sync_remote`（fetch→按 ahead/behind 对齐/快进/`rebase -X theirs` 自动解冲突，接力文档取远端，失败不硬推），所以通过它推送会自动解冲突；手动 `git push` 则要先做完第 1 步。
3. **解冲突失败时**：脚本会打印 `REBASE_CONFLICT` / `PUSH_FAIL` 并放弃本轮（不会硬推分叉）；此时不要强推，先比对本地与远端差异，或找 NUC 侧协同后再重跑。
4. **部署服务器**：部署流程不变（素材同步见上）；服务器 run.sh 已经是同款 `sync_remote`，两边对称。
5. **小红书轮换状态是本地文件**：`数据/.xhs_query_state.json` 不入 git，KZ 与服务器各自独立轮换、互不影响，符合手动维护机定位。KZ 手动跑小红书归集时用 KZ 自己的状态文件即可，无需与服务器同步。

一句话：**先拉到最新 HEAD 再改、改完再推、冲突交给 sync_remote、解不开就停手别硬推**。

## systemd timer（已配好文件，待启用）

```bash
cp wuhan-leads.service wuhan-leads.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now wuhan-leads.timer
systemctl list-timers wuhan-leads.timer      # 看下次触发时间
systemctl status wuhan-leads.service         # 看最近一次执行结果
```

改频率：编辑 `wuhan-leads.timer` 里的 `OnCalendar`，然后 `systemctl daemon-reload && systemctl restart wuhan-leads.timer`。
当前频率（2026-11-29 起）：`OnCalendar=*-*-* 00,06,12,18:00`（每 6 小时一次，因为归集改走 WorkBuddy 积分计费，需提高刷新频率）。原 12 小时配置备份在服务器 `/etc/systemd/system/wuhan-leads.timer.bak-12h`。

停掉：`systemctl stop wuhan-leads.timer && systemctl disable wuhan-leads.timer`。

## cron 替代方案（二选一，别和 timer 同时开）

```cron
0 */2 * * * cd /opt/wuhan-leads && PATH=/opt/node24/bin:$PATH DEEPSEEK_API_KEY=$(grep DEEPSEEK_API_KEY /etc/wuhan-leads.env | cut -d= -f2-) /opt/node24/bin/dsh --profile headless --permission-mode workspace-write --approval-policy never "$(cat /opt/wuhan-leads/任务.txt)" >> /opt/wuhan-leads/logs/cron.log 2>&1
```

## 日志

- stdout：`/opt/wuhan-leads/logs/run.log`
- stderr：`/opt/wuhan-leads/logs/error.log`
- systemd 运行记录：`journalctl -u wuhan-leads.service -n 50`

日志轮转建议在 `/etc/logrotate.d/wuhan-leads` 配 weekly + rotate 4 + compress。

## 已知坑（已验证）

- dsh 最新版 `0.2.2-rc.5` 是 prerelease，`npm install -g @deepseek-ai/dsh` 在 npm 10 下会报 ETARGET；必须显式带版本 `npm install -g @deepseek-ai/dsh@0.2.2-rc.5`。
- 该版 engines 要求 `node >=24.9.0`，所以必须装在 `/opt/node24`，22 虽然有 `--help` 能跑但不保证稳定。
- headless 官方支持 stdin：`echo "任务" | dsh --profile headless`；`--permission-mode` 和 `--approval-policy never` 实测是合法 flag。
- 服务器 SSH 主机指纹警告（非量子安全密钥交换）可忽略，不影响功能。
- **WorkBuddy 上游登录过期（2026-12-02 实测）**：本地凭据文件还在但 refresh token 失效，`dsh` 归集会零工具调用空跑，旧逻辑照常生成/部署空看板，导致看板批次静默停在旧时间；日志关键字 `upstream login expired`。恢复：在服务器 `POST http://127.0.0.1:8790/v1/auth/device`（带桥令牌）拿 URL → 浏览器登录 WorkBuddy → 轮询 `GET /v1/auth/device?state=...` 到 `status: ready`（约 10 分钟有效）。run.sh 已加防护：命中登录过期或零工具调用即 `exit 3` 中止发布，不再污染看板。
- **双机 push 冲突根治（2026-12-02）**：两台机器都写仓库时，旧逻辑 rebase 冲突后 abort 仍硬推分叉状态，5 次 push 全被 non-fast-forward 拒绝。run.sh 现改为 `sync_remote`：fetch → 按 ahead/behind 对齐/快进/`rebase -X theirs` 自动解冲突，接力文档（`报告/进度.md`、`README.md`、`README-运维说明.md`、`AGENTS.md`）取远端版，失败绝不硬推、下轮 timer 重试。笔记本侧 `工具/更新线上.py` 的推送段也已同步为同样的策略（旧逻辑仅 push 失败后 pull --rebase 一次，有同类风险）。此策略双机对称适用。
- **凭据到期提醒（2026-12-02）**：run.sh 每期从 `GET /v1/identity` 读 `auth.expiresAt`，剩余 ≤3 天每天在 error.log 告警、≤1 天用【紧急】标记；不阻塞归集。注意服务器 Python 3.6.8 无 `datetime.fromisoformat`，解析用 `strptime(exp[:19], "%Y-%m-%dT%H:%M:%S")`。登录仍须人工（设备码流程见上一条），提醒只保证不断档发现。
- **GitHub Actions validate 失败（2026-12-03）**：`.github/workflows/validate.yml` 每次 push 跑 `python 工具/校验数据.py`；返回非 0 则 Actions 变红（与服务器定时归集、看板部署无关）。12-02 两次失败（commit `68fcb4d`、`8b34eea`）根因是 `数据/社媒发现.jsonl` 有 3 条社媒缺 `id` 字段（`[E] social-id`），来自 12-03 00:15 归集批次。已补齐 id（`XHS-20261203-001`、`DY-20261203-001/002`），并在 `部署/任务.txt` 第 39 行补了 id 必填规则（格式 `平台前缀-YYYYMMDD-三位序号`：XHS/WB/DY/KS/SOC，当天从 001 递增），防止后续归集再写出无 id 条目。修复提交 `110eb3a`，validate 已转绿（success）。排查手法：`python 工具/校验数据.py` 在本地/服务器可直接复现，`[E]` 是错误、`[W]` 是警告（警告不导致失败）。
- **GitHub Actions validate 失败（2026-12-05）**：commit `caba01f`（06:07 自动归集）报 `[E] dup-fingerprint: cjn:4117685 × 2`。同一条城市留言板诉求（`tid=4117685`）被重复入库——旧条目 `WH-20261129-006`（11-29，A 级，完整 API 核验）与新条目 `WH-20261205-004`（12-05，B 级，搜索摘要）fingerprint 都是 `cjn:4117685`，但 `ref_no` 一个是 `4117685`、一个是 `cjn:4117685`，标题也一字不同，DSH 去重时未识别为同一条。处置：删除新重复条目、保留旧的（证据更全）；并在 `部署/任务.txt` 第 29 行补归一化规则——`cjn:4117685`/`cjn-4117685`/`4117685` 取纯数字比对，同源 URL 也算同一条，写入前扫台账有则只更新状态不新增。修复提交 `7532ffe`，validate 转绿。这类 validate 失败都可 `python 工具/校验数据.py` 本地复现后按 `[E]` 定位。

## 小红书渠道评估（2026-12-03）

- **产出下降的真正原因（2026-12-03 纠正）**：早期曾判断"平台没供给、不要提频"，**该判断已被实验证伪**。真实瓶颈是**查询词太窄（只有 2 组固定词）+ 去重永久化**——话题抓完就不再有新增，不是平台没内容。实验证据：换用 8 组多维主题词（物业/退费预付卡/欠薪讨薪/租房押金/延期交房/装修漏水/健身美容跑路/违建噪音），每组都返回 10 条小红书链接、去重后新增 7-10 条，8 组累计 74 条全新链接。而"动态生成词"（不带 site: 从台账拼词）实测 4 组全 0，不可行——故不选 B 方案，选 A+C。
- **已实施（commit `1c7c929`）**：`工具/搜小红书.py` 内置 20 组词池，每期从 `cursor` 顺序取 6 组（轮换，约 ¥0.06/期）；轮换状态存 `数据/.xhs_query_state.json`（已 gitignore，不入 git）；连续 2 期 0 新增自动跳一批；全部 6 组无结果才落 360 兜底。服务器端到端实测：6 组搜索拿到 21 条新链接（健身卡退费/租房押金/烂尾盘/装修避雷等真实帖），状态正确写入 `cursor=6`，验证后已重置为 0。
- **回测结论**：独立 Search API（`/v1/tools/search`，原渠道）对 `site:xiaohongshu.com` **仍返回 0 条，未恢复**；Messages web_search 正常稳定。空壳成因是旧版 Messages 每期只给 1-2 条新链接时用 360 补位，360 全是"搜索摘要…未核验"套话——不是 Messages 没执行（调用统计每期 `xhs_msg_tokens_in≈9000`、`xhs_cost≈¥0.024` 可证）。扩大词池后 Messages 供给充足，360 兜底基本不再触发。
- **小红书质量：源头治理（2026-12-05，三处同源）**：三轮看板端关键词收紧后仍有漏网，改为**从源头拦**，规则集中在 `工具/线索质量.py`（`is_bad()` 判摘要+标题、`title_skipped()` 仅标题），三处共用同一口径：
  1. **归集指令**（根本）：`规则/采集规则.md` 四之二 + `部署/任务.txt` 第5条写明——只写"具体诉求线索"（具名对象+具体损害/争议+可复述事实），科普/法律、攻略/清单、新闻资讯、生活社交、泛提醒/情绪吐槽、纯猜测（很可能/怀疑跑路）、空壳套话（"仅作线索发现/未核验/未点名/具体诉求未核验"且无硬证据）一律不写入 jsonl。三缺一即剔除。这是 DSH 归集 agent 每期必读的文字口径，垃圾在写入前就被拦。
  2. **搜索脚本**（前端）：`工具/搜小红书.py` 输出前按标题过 `title_skipped()` 先滤明显非线索（科普/攻略/新闻/社交/猜测），被滤的 URL 仍记入 seen 避免下轮重抓。
  3. **看板生成**（兜底）：`工具/生成看板.py` 调 `xquality.is_bad()`，只作用于小红书、其余平台不动。
  - **规则要点**：科普/攻略/清单/榜单标题 → 剔；情绪吐槽标题（避雷/离谱/坑/吐槽/遇雷/血泪/遭罪/避坑…）且无硬证据 → 剔；空壳套话且无强硬证据 → 剔；新闻（有救了/终于交付）、社交（想练/姐妹们）、泛提醒（买房警惕/险些被骗）、纯猜测 → 剔。硬证据=金额/12315/12345/报警/举报/投诉/卫健委/税务/中毒/吃出异物/丢件/关店失联/停工/欠薪/商改住/被指/伪造等；强硬证据（用于空壳豁免）另含施工/瓷砖/扯皮/推诿/强扣/恶意找茬等具体事实词，且不含"退费/维权/投诉"这类仅表诉求类型的弱词（否则误杀空壳）。
  - **历史清理**：`工具/清理历史小红书.py` 一次性删除 jsonl 里已混入的 52 条小红书垃圾（自动备份 `数据/社媒发现.jsonl.bak-YYYYMMDD-HHMM`，被 gitignore）；本地与服务器均已执行，社媒 263→211 条、看板小红书 52 条、攻略残留 0。**以后新数据靠源头规则不再产生垃圾，无需重复清理**（脚本幂等，重复运行显示"无垃圾条目"）。
  - **维护约定**：若要调整过滤口径，改 `工具/线索质量.py` 一处即可（看板/脚本/清理同步生效），但**必须同步更新 `规则/采集规则.md` 四之二 与 `部署/任务.txt` 第5条的文字口径**给 DSH agent；改完记得 `sw.js` 的 `CACHE` 版本号 +1。
- **PWA 缓存导致手机看不到更新（2026-12-05）**：数据已修干净、线上 index.html 已是新版，但用户手机（添加到主屏的 PWA）还显示旧条目。根因：Service Worker 缓存名固定 `wuhan-leads-v1` + CloudBase hosting 默认给静态文件 `Cache-Control: max-age=300, s-maxage=600`。修复（`243e682`）：① `sw.js` 缓存名升到 `wuhan-leads-v2`，activate 时删除所有非当前版本缓存——**以后每次改看板结构/过滤规则，记得同步把 sw.js 的 `CACHE` 版本号 +1**，用户下次打开即自动清旧缓存、无需手动操作；② `工具/生成看板.py` 的 SW 注册加 `updateViaCache:"none"` + `reg.update()`（打开时及每小时各查一次新版 SW）。注意 PWA 文件（sw.js/manifest/图标）在**仓库根目录**不在 `看板/`；服务器 `部署/run.sh` 部署时从根目录复制它们（第 161 行），手动部署也要 `cp "$f" .deploy-site/`（根目录）而非 `看板/$f`，否则 sw.js 静默跳过、永远不更新。用户端即时查看最新：下拉刷新或关掉 PWA 用浏览器无痕打开。
- **附带发现（未修）**：`README.md` 原承诺"小红书连续两期 0 命中写 error.log 告警"，但 `run.sh` 和 `部署/任务.txt` 都没有该逻辑，是空头承诺（README 已改正为"报告如实记录、无自动告警"）。若将来要自动告警需改采集流程，属新需求。
- **原文链接指向主站首页（2026-12-05 20:20）**：41 条台账 `channel_url` 只写了主站（liuyan.cjn.cn/、tousu.sina.com.cn/、weibo.com/），用户点详情"原文链接"进去是首页、找不到本条。根因：看板 `openDetail()` 取 `x.channel_url || x.source_url`——优先了主站；而 `source_url` 其实都是有效详情页。三处修复：① **看板**新增 `pickDetailUrl()`，优先详情页 `source_url`、主站 `channel_url` 只在 source 缺失/也是主站时兜底；② **存量数据**用 `工具/订正主站链接.py --apply` 把 41 条主站 `channel_url` 改成对应 `source_url` 详情页（自动备份、幂等，社媒同理未发现）；③ **预防**：`部署/任务.txt` 第29条加"链接必须可溯源到本条，禁止只写主站首页"硬要求；`工具/校验数据.py` 加 `homepage-url` W 级警告（不阻断 validate），每期自动提示。订正后校验警告回落至基线 23、错误 0，主站链接残留 0。改了数据结构与展示逻辑，SW 缓存升 v5。

- **已剔除小红书链接换标题重现（2026-12-07 10:30）**：源头治理后头两期社媒 0 新增（12-06 00:11/06:08），随后恢复产出（12-06 12:05 起微博抖音 8 条、12-06 18:00 小红书 2 条合格），但 12-07 00:03/06:03 两期冒出 15 条小红书，其中 **13 条是 12-05 已删除的旧链接换标题后重现**（"避雷武大停车场""游泳卡避雷贴""星荟城只坑穷人"等）——agent 把标题改成"用户反映…问题"、摘要改成"具体金额与经过未披露"绕过了关键词规则，而看板 `EMPTY` 正则不含"未披露"也拦不住。这证明**靠关键词补丁治不住"换措辞绕过"**。修复（双保险）：① **URL 黑名单** `数据/.xhs_剔除链接.txt`（入 git，55 条，来自 12-05 备份按 is_bad 重判的 52 条 + 本次新增 3 条），共享模块 `线索质量.is_bad()` 命中黑名单直接剔，`工具/搜小红书.py` 输出前也查黑名单；② **EMPTY 正则补"未披露/细节未披/内容不详"**等说法，看板兜底生效；③ **归集指令**（`部署/任务.txt` 第5条 + `规则/采集规则.md` 四之二）写明"未披露=空壳、已剔除 URL 不得重入"；④ `校验数据.py` 加 `social-blacklist` W 级警告。用升级后的 `工具/清理历史小红书.py --apply` 删除 18 条（15 条重现+3 条空壳，自动备份、幂等），社媒 242→224 条，校验 0 错误、黑名单警告 0。SW 缓存升 v6。**维护约定：以后每期 agent 写社媒前必须查黑名单；清理脚本删除的 URL 会自动追加进黑名单。**

- **小红书留白式空壳（2026-12-08 11:05）**：黑名单机制生效（12-07 起新增小红书 7 条黑名单命中 0），但 12-08 两期又冒出 7 条，其中 4 条是"细节以原帖为准/待核/退款难"的留白变体——agent 把"未披露"换成"以原帖为准""待核"绕过关键词；且"退款/押金"这类诉求类型词命中 HARD 让情绪标题"避雷…退款难"被豁免。修复：① 共享模块新增 `VAGUE` 正则（以原帖为准/待核/详见原帖…），命中即剔且不受 HARD_STRONG 豁免；② 情绪标题豁免从 HARD 改为 HARD_STRONG（"退款/退费/投诉"不再算硬证据）；③ 源头规则（`任务.txt` 第5条、`采集规则.md` 四之二）写明"以原帖为准/待核=空壳、退款押金不算硬证据"；④ `工具/清理历史小红书.py --apply` 清理 5 条（含 1 条历史同类空壳），黑名单 55→60，社媒 231→226，幂等复跑 0、校验 0 错误。保留 3 条真线索（射箭馆关门、公交拥挤、物业降费40%）。SW 缓存升 v7。

## 维护状态（最新，2026-12-08 11:05 CST）

| 项 | 状态 |
| --- | --- |
| 远端 HEAD | 待提交（小红书留白空壳治理 + VAGUE 正则 + EMOTION 用 HARD_STRONG 豁免 + SW v7）；本地、服务器均对齐，`git status` 干净 |
| GitHub Actions | `validate` 最近 = **success**；pages build 正常 |
| 服务器定时 | 每 6 小时（`00,06,12,18:00`）；最近一次 12-07 06:08 成功 |
| 数据校验 | 台账 424 条、社媒 226 条、报告 52 期；错误 0；黑名单 60 条 |
| 线上看板 | 待部署；SW 缓存版本 v7 |
| KZ 笔记本 | 需拉到最新；KZ 手工归集走 `规则/采集规则.md` 四之二 + `部署/任务.txt` 第5条（黑名单 URL 不得重入）、第29条（链接可溯源）新口径 |

说明：`be2b3b4`（12-02）修复接力文档列表误含 AGENTS.md 的死代码；`110eb3a`/`7532ffe` 分别修复社媒缺 id、重复指纹导致的 Actions validate 失败；`6b99458`（12-03）过滤小红书 360 空壳；`1c7c929`（12-03）小红书 20 组词池轮换。KZ 应对齐到 `7532ffe`。

双机冲突策略 `-X theirs` 是"冲突时保留本地（刚归集的新数据）"，前提是台账/看板为 append 型；若将来两台机器同时改同一条已存在线索的同一字段，自动解冲突会取本地、覆盖远端那次修改（不报错但远端改动丢失）。这是取舍不是 bug；当前 6 小时定时 + 两机错峰维护下概率很低，保持现状。

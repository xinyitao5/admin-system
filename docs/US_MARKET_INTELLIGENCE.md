# 美国市场每日热点监控中心

## 集成与入口

本模块接入现有 Vue 3 / FastAPI / SQLAlchemy / Alembic 架构，使用原登录 Cookie、CSRF、管理员校验、数据库和深色工作台。原用户、个人中心与云盘路由继续保留，原登录后的落地路径也保留。

- 首页：`/`，所有已登录用户可读。
- 美国市场热点管理：`/intelligence/admin`，仅管理员。
- 比赛详情：`/intelligence/games/{id}`，支持直接刷新。
- 后端统一前缀：`/api/intelligence`。

热点首页展示美国搜索 TOP 10 与中文 AI 日报。两栏在手机端上下排列，日期同时控制榜单和日报。日报先给出三条摘要，再展示 NFL/NBA 焦点、关注理由、可核实的美东与新加坡开赛时间、后续赛程以及原始来源。榜单按实际返回数量显示。离榜记录保留为历史观测。

## 数据库迁移

迁移 `0003_us_market_intelligence.py` 接续 `0002`，只新增本模块的12张表，不修改原账号和云盘表：

| 表 | 用途 |
| --- | --- |
| `us_trending_topics` | 美国搜索榜每日快照、中文翻译、分类 |
| `sports_games` | 比赛与比分、UTC 开赛时间、球员/球队技术统计 |
| `sports_teams` | 球队及每日排名快照 |
| `sports_players` | 球员及赛季累计统计快照 |
| `sports_news` | 授权新闻标题、链接及关联球队/球员 |
| `social_trending_content` | 社交榜单原始计数与每日快照 |
| `daily_market_reports` | 每日中文分析、输入哈希、证据快照 |
| `data_source_configs` | 非敏感开关、刷新间隔、连接状态、最后成功时间 |
| `data_collection_logs` | 逐来源执行日志，不保存令牌/响应正文 |
| `intelligence_settings` | 调度、分类和 AI 输出参数 |
| `intelligence_jobs` | 持久队列、去重键、重试次数和租约 |
| `intelligence_http_cache` | 有效期缓存，不保存请求头和明文密钥 |

观测表包含来源、数据日期、外部标识、状态、创建/更新时间、JSON 原始观测的标准化字段。日期、关键词、分类、联赛/开赛时间、任务状态及日志来源有索引。比赛按来源+供应商比赛 ID 唯一，改期更新原记录；球队/球员/热点按来源+外部 ID+日期保留快照；日报每天一篇。

```bash
python -m alembic upgrade head
python -m alembic check
```

本地隔离测试已验证 `0002 → 0003 → 0002 → 0003`，并核对原用户和云盘目录数据保留。**降级会删除新模块数据**，不应把降级当作生产回滚数据备份。

## 环境变量

沿用已有 `DATABASE_URL`、`COOKIE_SECURE`、`APP_ORIGINS` 和云盘配置。新增变量均列于 `.env.example`，不要把真实值提交到 Git。

| 变量 | 必需条件 |
| --- | --- |
| `INTELLIGENCE_WORKER` | 默认 `true`；应用进程中的调度器；设 `false` 可交给独立进程 |
| `OPENAI_API_KEY` | OpenAI 项目密钥 |
| `OPENAI_MODEL` | 该项目可用且支持 Responses 结构化输出的模型 ID；无强制默认模型 |
| `INTELLIGENCE_HTTPS_PROXY` | 可选服务器出站代理；不替代数据授权 |

管理页能修改 Google Trends 和 OpenAI 的开关、刷新间隔、任务时间、分类与 AI 最大输出 Token，显示环境变量名和配置是否存在。服务器环境变量应由管理员通过受控终端或云配置注入，修改后重启应用。

当前阿里云部署的环境文件为 `/etc/admin-system/app.env`。使用服务器编辑器填值，不要把密钥作为命令行参数或粘贴到聊天。环境文件应限制为部署管理员/服务运行所需的最小可读权限。

## 数据接入与准确性

### Google Trends

固定请求美国地区公开 RSS `https://trends.google.com/trending/rss?geo=US`。首页按 RSS 顺序展示当天滚动榜快照，最多 10 条。流量展示来源提供的近似区间。英文关键词保留原文，中文翻译和自动分类由 AI 日报生成。管理员可修订分类。

Google 官方 Trends API 需申请访问，本实现不使用非公开接口或绕过访问限制；后续取得授权可按统一适配器增加来源。[官方 API 说明](https://developers.google.com/search/blog/2025/07/trends-api)。

本地已真实连接 RSS，成功解析并持久化10条当次返回的关键词。该结果不代表未来每次固定返回10条，也不代表已验证阿里云生产网络可达性。

### 历史赛事与社交记录

SportsDataIO NBA/NFL、YouTube、TikTok 已退出主动采集和来源管理。旧比分任务会标记为已跳过。已有赛事和技术统计可以通过原来的比赛详情链接访问。已有 YouTube 记录及日报沿用当前 30 天留存窗口。

AI 日报如有已采集的赛事证据，可展示准确的开赛时间、赛事状态及供应商比分。时区转换使用 `America/New_York` 和 `Asia/Singapore`。只有明确关联 NFL/NBA 的 Google Trends 搜索时，日报可分析相关搜索关注，并标出缺少赛况资料。

### OpenAI 中文日报

使用 [Responses API / Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)，`store=false`。报告为固定十章，保留英文关键词；正文是明确标记的 AI 分析，原始观测通过独立证据索引展示。

模型只接收已入库且有来源的数据。新闻等外部文本被作为不可信内容传入，不提供工具或密钥。输出经结构、章节顺序、引用 ID 和数字核验：无来源实质结论、未知引用和无法在所引证据中找到的数字不会发布。此检查不能代替人工事实核查，AI 仍可能误解证据。

数据不足时明确说明，不要求凑满10/5条；无可用数据时不调用付费模型。每个美国数据日期只有一篇日报，相同数据/模型/参数哈希不重复生成；管理员手动更新或每日运行取得新事实后可以更新当日报告。失败保留上次已发布结果，页面同时显示 OpenAI 失败状态。

缺少 `OPENAI_API_KEY` / `OPENAI_MODEL` 或未启用来源时不调用 API，中文翻译显示待翻译。当前只完成结构化响应测试，真实模型调用待配置后验收。

## 自动任务

- 每日默认 **08:00 Asia/Singapore**；美国数据日期按实际执行时的 `America/New_York` 日历划分。界面可改时间。
- 顺序为 Google Trends 采集、清洗与入库，随后按 OpenAI 开关生成并保存日报，页面自动重读。
- Google Trends 每 30 分钟检查一次，按来源设置的最小间隔采集。普通刷新只更新榜单。
- 应用后台15秒检查队列，网页30秒重读、管理日志15秒重读。这些页面请求只读数据库，不直接消耗第三方配额。
- 队列唯一键避免重复调度；数据库锁与全局租约保证多个 worker 串行领取；30秒心跳、3分钟租约，宕机后恢复；失去租约的采集者不能发布结果。
- 429/5xx/网络错误最多3次请求重试，尊重有限的 Retry-After。任务最多3次尝试，间隔退避。权限/未配置清楚记录，不伪造成功时间。
- 缓存按端点设置。页面显示来源的最后成功时间。
- 服务中断后的过期滚动榜任务标记失败并记录原因，不用今天的榜单补造过去数据。运行中的应用才能执行任务；重启后恢复当前日期任务。

不需要配置系统 cron。需要独立 worker 时可设 Web 服务 `INTELLIGENCE_WORKER=false`，由受控进程周期执行 `python -m scripts.intelligence --worker-once`，并确保进程故障后可重启。

管理员终端工具（从仓库根目录，并先载入相同环境）：

```bash
python -m scripts.intelligence --check google_trends
python -m scripts.intelligence --enqueue
python -m scripts.intelligence --worker-once
```

`--check` 会真实访问所选来源并可能消耗该来源配额，只输出记录数量，不写业务观测表；HTTP 缓存会使用数据库。缺少配置直接提示并返回非零状态。不提供绕过登录的公网采集入口。

## 本地启动

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm ci --prefix frontend
cp .env.example .env
# 编辑本地 .env；已有项目不要覆盖现有环境配置。
python -m alembic upgrade head
# 仅全新安装时执行一次；已有管理员不要重建。
python -m scripts.init_admin
npm run build --prefix frontend
python -m uvicorn backend.app.preview:app --host 127.0.0.1 --port 8100 --workers 1
```

开发模式前后端分别运行：`python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8100 --reload` 与 `npm run dev --prefix frontend`。Windows 激活用 `.\.venv\Scripts\Activate.ps1`。只有 `.env.example` 可入库，真实 `.env` 不入库。

## 阿里云部署命令

本次完成的是开发分支与本地验收，**没有推送 GitHub，也没有修改生产服务器**。上线前将经过审查的提交同步到部署使用的分支。下面命令由具备服务器权限的管理员执行，使用现有安装路径，不创建第二套系统。

```bash
cd /opt/admin-system
# 先使用现有备份流程备份 /var/lib/admin-system/database/admin.sqlite3 与环境文件。
# 核对分支及工作区后，将已审查的提交快进到部署分支。
git status --short --branch
git pull --ff-only
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
export PATH=/opt/node-v24.23.0-linux-x64/bin:$PATH
npm ci --prefix frontend
npm run build --prefix frontend
# 使用编辑器向 /etc/admin-system/app.env 添加密钥；保持已有配置。
# 此文件由受信任管理员维护，以下 shell 加载方式适用于 shell 兼容的环境文件。
set -a
source /etc/admin-system/app.env
set +a
# 已有 systemd 的 ExecStartPre 会执行迁移；这里先显式运行，便于确认成功。
python -m alembic upgrade head
python -m alembic check
systemctl restart admin-system
systemctl status admin-system --no-pager
curl --fail http://127.0.0.1:8100/api/health
```

保持 `DATABASE_URL` 指向现有生产数据库和现有 HTTPS/Nginx 设置。若以 root 执行迁移，确认 SQLite 及其目录仍可由服务用户 `admin-system` 写入。新代码包含服务器出站 HTTPS 请求，需验证该服务器实际能访问已授权来源；阿里云生产出站网络和付费 API 覆盖本次尚未实测。

登录现有系统 → 点击“美国市场热点管理” → 核对环境变量状态 → 启用已授权来源 → 立即更新 → 检查日志 → 首页核对来源、美国数据日期和最后成功时间。没有需要购买域名才能使用的新增依赖。

## 测试与限制

测试使用隔离临时 SQLite、真实会话/CSRF、正式迁移和独立无头浏览器；人工夹具仅在测试数据库中使用，并明确标记测试内容。

```bash
python -m pip install -r backend/requirements-test.txt
python -m playwright install chromium
python -m pytest -q
```

使用系统 Edge/Chromium 时设置 `CHROMIUM_PATH`。测试中的 `INTELLIGENCE_WORKER=false` 防止接口回归访问外网，采集/队列另由注入响应测试及真实 RSS 检查覆盖。

覆盖内容：原认证/用户管理/云盘；无登录和普通用户权限；CSRF；密钥字段拒绝与非敏感配置；采集解析、缺失值、去重、HTTP 重试/缓存、失败保留历史成功时间；新加坡调度、美东夏令时、并发领取/租约恢复；完整任务、三次失败退避；AI 哈希复用、无证据数字/引用拒绝；迁移升降级及原业务数据保留；桌面/手机布局与赛事详情导航。

此前已验证 Google RSS 的网络、解析、持久化、队列与日志。本次通过隔离环境验收报告排版、来源过滤和旧比分任务的跳过行为。真实模型调用需在 OpenAI 可用且启用后验收。本次无需数据库迁移。

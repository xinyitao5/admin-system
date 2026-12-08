# 美国市场每日热点监控中心

## 集成与入口

本模块接入现有 Vue 3 / FastAPI / SQLAlchemy / Alembic 架构，使用原登录 Cookie、CSRF、管理员校验、数据库和深色工作台。原用户、个人中心与云盘路由继续保留，原登录后的落地路径也保留。

- 首页：`/`，所有已登录用户可读。
- 美国市场热点管理：`/intelligence/admin`，仅管理员。
- 比赛详情：`/intelligence/games/{id}`，支持直接刷新。
- 后端统一前缀：`/api/intelligence`。

首页第一屏为搜索 TOP 10、NBA 今日赛事、NFL 最新赛况、中文 AI 摘要。详细区域包含搜索 TOP 20、分类/日期/关键词筛选、14天真实排名轨迹、赛事状态/未来7天日历、球队与分区排名、赛季统计榜、本场球员和球队统计、授权新闻、社交内容及历史日报。数据不足不会补足榜单数量；没有两个采集日不画虚构趋势线。滚动榜刷新后，离榜记录保留为历史观测，不再混入当前排名。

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
| `YOUTUBE_API_KEY` | 启用 Google Cloud YouTube Data API v3 的服务器密钥 |
| `SPORTSDATAIO_NFL_KEY` | NFL 正式授权 API 密钥 |
| `SPORTSDATAIO_NBA_KEY` | NBA 正式授权 API 密钥 |
| `SPORTSDATAIO_PRODUCTION` | 必须为字面量 `true`，表示已确认正式、未扰动数据使用权 |
| `OPENAI_API_KEY` | OpenAI 项目密钥 |
| `OPENAI_MODEL` | 该项目可用且支持 Responses 结构化输出的模型 ID；无强制默认模型 |
| `TIKTOK_AUTHORIZED` | 有合法美国榜单使用权后才设 `true` |
| `TIKTOK_FEED_URL` | 授权连接器 HTTPS 地址，不能带凭据/查询串/片段 |
| `TIKTOK_FEED_TOKEN` | 仅在服务器用作 Bearer Token |
| `INTELLIGENCE_FEED_HOSTS` | 授权连接器域名白名单，逗号分隔；不能配置内网地址 |
| `INTELLIGENCE_HTTPS_PROXY` | 可选服务器出站代理；不替代数据授权 |

管理页能修改来源开关、刷新间隔、任务时间、实时比分开关、分类与 AI 最大输出 Token，显示环境变量名和配置是否存在。**不会通过浏览器接收密钥，不把密钥写入数据库，也不返回密钥值**。服务器环境变量应由管理员通过受控终端/云配置注入，修改后重启应用。

当前阿里云部署的环境文件为 `/etc/admin-system/app.env`。使用服务器编辑器填值，不要把密钥作为命令行参数或粘贴到聊天。环境文件应限制为部署管理员/服务运行所需的最小可读权限。

## 数据接入与准确性

### Google Trends

固定请求公开 RSS：`https://trends.google.com/trending/rss?geo=US`。这是滚动热门榜的采集日快照，榜单顺序来自 RSS；RSS 返回多少条就展示多少条，最多20条。近似流量区间按原始字符串展示，不能当作精确每日搜索量。RSS 未提供的增长率显示“来源未提供”；14天折线表示实际存档的榜单排名。英文关键词保留原文，中文翻译/自动分类由 AI 日报生成并标记 AI；管理员可以修订分类。

Google 官方 Trends API 需申请访问，本实现不使用非公开接口或绕过访问限制；后续取得授权可按统一适配器增加来源。[官方 API 说明](https://developers.google.com/search/blog/2025/07/trends-api)。

本地已真实连接 RSS，成功解析并持久化10条当次返回的关键词。该结果不代表未来每次固定返回10条，也不代表已验证阿里云生产网络可达性。

### NFL / NBA

使用 SportsDataIO 正式 API，以请求头 `Ocp-Apim-Subscription-Key` 传递密钥，不把密钥写进 URL。默认关闭。试用、扰动、回放数据不应作为实时数据启用。

采集路径按供应商当前文档核对：

- 比赛：NBA `scores/json/GamesByDate/{date}`；NFL `scores/json/ScoresByDate/{date}`。
- 元数据：`CurrentSeason`、`Teams`、`Standings/{season}`。
- 赛季球员统计：`stats/json/PlayerSeasonStats/{season}`。
- 本场统计：NBA `stats/json/BoxScore/{id}`；NFL `stats/json/BoxScoreByScoreIDV3/{id}`。
- 新闻：`news-rotoballer/json/RotoBallerPremiumNews`，需要对应附加授权。

比赛采集所选美国日期前7天到后7天，近期比赛采集本场技术统计。排名和球员榜为标注日期的赛季累计快照；球队/球员“热门”仅表示本系统当日授权新闻提及次数，不冒充全网热度。新闻或统计套餐不足时来源显示“部分数据缺失”，其他有效数据仍保存。

使用供应商 UTC 时间优先；只有供应商定义为美东时间的无偏移字段才按 `America/New_York` 解释。数据库保存 UTC，浏览器明确切换美东/新加坡显示，夏令时由时区数据库处理。没有确定开赛时间显示“待定”；未开赛/延期不把占位 `0:0` 显示成赛果。

[NBA 接口文档](https://sportsdata.io/developers/api-documentation/nba)、[NFL 接口文档](https://sportsdata.io/developers/api-documentation/nfl)。当前未取得真实付费密钥，已经使用明确测试夹具验证解析、持久化、详情和去重，实际套餐覆盖及数据可用性仍需配置后验证。

### YouTube

调用官方 `videos.list`，`chart=mostPopular`、`regionCode=US`，分别获取全站、体育、娱乐分类榜并按视频 ID 去重。播放/点赞直接显示 API 原值，未返回的字段显示缺失。

不从 API 播放/点赞统计构造热度评分、增长率等新指标；热度变化未提供时明确显示缺失。AI 仅接收榜单标题等内容信息做摘要，不接收播放/点赞计数来计算商业指标。每日快照的历史比较应理解为原始观测，不代表完整全网趋势。

考虑公开数据保存限制，队列清理30天窗口以外的数据（保守截止为当前日期减29天）；包含社交证据的每日分析统一使用相同保存窗口。HTTP 缓存只短时保存。**长期日报历史需要另外核对相应数据授权并调整保存策略，当前不承诺无限期保留。**

[官方 videos.list](https://developers.google.com/youtube/v3/docs/videos/list)、[开发者政策](https://developers.google.com/youtube/terms/developer-policies)。当前缺少服务器 Key，尚未做真实授权调用。

### TikTok

不使用抓取、模拟登录或绕过平台限制的方式。普通 Display API 授权不等于美国热门榜授权。取得合法榜单接口后，可以实现受控 HTTPS 连接器，固定响应契约如下（以下仅为字段结构，不作为首页实时数据）：

```json
{
  "region": "US",
  "data_date": "YYYY-MM-DD",
  "items": [
    {
      "id": "平台真实内容ID",
      "title": "平台返回的标题",
      "url": "https://www.tiktok.com/@账号/video/真实ID",
      "views": null,
      "likes": null,
      "published_at": "带明确时区偏移的ISO8601时间"
    }
  ]
}
```

连接器只允许环境白名单的公网 HTTPS 443，禁止重定向；令牌在请求头传递。连接器主机和运行环境必须由服务器管理员控制，不能让非可信用户修改 DNS 或环境配置。当前未提供授权接口，因此保持未接入。

### OpenAI 中文日报

使用 [Responses API / Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)，`store=false`。报告为固定十章，保留英文关键词；正文是明确标记的 AI 分析，原始观测通过独立证据索引展示。

模型只接收已入库且有来源的数据。新闻等外部文本被作为不可信内容传入，不提供工具或密钥。输出经结构、章节顺序、引用 ID 和数字核验：无来源实质结论、未知引用和无法在所引证据中找到的数字不会发布。此检查不能代替人工事实核查，AI 仍可能误解证据。

数据不足时明确说明，不要求凑满10/5条；无可用数据时不调用付费模型。每个美国数据日期只有一篇日报，相同数据/模型/参数哈希不重复生成；管理员手动更新或每日运行取得新事实后可以更新当日报告。失败保留上次已发布结果，页面同时显示 OpenAI 失败状态。

缺少 `OPENAI_API_KEY` / `OPENAI_MODEL` 或未启用来源时不调用 API，中文翻译显示待翻译。当前只完成结构化响应测试，真实模型调用待配置后验收。

## 自动任务

- 每日默认 **08:00 Asia/Singapore**；美国数据日期按实际执行时的 `America/New_York` 日历划分。界面可改时间。
- 顺序：Google Trends → NFL → NBA → YouTube → 可选授权 TikTok → 清洗/去重并提交数据 → AI 分析 → 日报持久化 → 页面自动重读。
- 普通来源每30分钟检查一次，按各来源间隔执行；默认搜索30分钟、体育/新闻/YouTube一小时。可调大间隔。不因普通刷新反复调用 AI。
- 实时比分默认关闭，可启用至少300秒的刷新间隔，只在已知临近开赛/进行中比赛窗口运行；比分任务只更新比分，详情统计由完整采集更新。
- 应用后台15秒检查队列，网页30秒重读、管理日志15秒重读。这些页面请求只读数据库，不直接消耗第三方配额。
- 队列唯一键避免重复调度；数据库锁与全局租约保证多个 worker 串行领取；30秒心跳、3分钟租约，宕机后恢复；失去租约的采集者不能发布结果。
- 429/5xx/网络错误最多3次请求重试，尊重有限的 Retry-After。任务最多3次尝试，间隔退避。权限/未配置清楚记录，不伪造成功时间。
- 缓存按端点设置。普通完整刷新与实时比分的成功时间分开维护，比分刷新不会误将过期排名视为已完整更新。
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

真实接入已验证 Google RSS 的网络、解析、持久化、队列与日志。YouTube、NFL/NBA、OpenAI 因缺少服务器密钥未做真实授权调用；TikTok 因没有合法榜单接口未接入。没有对生产库执行迁移，也未做生产回归。具体最终测试数量及文件清单见交付记录。

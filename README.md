# 后台管理系统

admin-system 是简体中文的后台管理系统。管理员可管理账号、角色和状态，普通用户可访问个人中心。项目使用 Vue 3 和 FastAPI，默认把数据保存在本机 SQLite 文件中。

## Linux 自动发布

GitHub Actions 在 `main` 上测试、构建并打包，通过独立 SSH 账户发布到版本目录。服务器初始化、Secrets、首次发布和回滚见 [Linux 自动发布](docs/DEPLOYMENT.md)。

## 运营数据填报

通过“运营数据填报”按项目、运营、日期填写 USD 营业额、广告消耗和订单。管理员可看全员总数据，设置保本 ROI 和美元兑人民币汇率；普通运营仅看本人。毛利预估按“营业额 − 广告消耗 × 保本 ROI”计算，零营业额时亏损等于广告消耗。报表同时显示美元和按当前设置折算的人民币。使用、迁移和部署见 [运营填报说明](docs/REPORTING.md)。

后台顶部栏可切换全站背景，默认温和白，另有浅灰和深色。

## 美国市场每日热点说明

热点首页展示 Google Trends 美国搜索 TOP 10 和中文 AI 日报。日报先概览，再展示 NFL/NBA 焦点及来源；赛事卡片使用数据库中的原始记录。管理员通过“美国市场热点管理”配置 Google Trends、OpenAI、调度和分类；密钥只存服务器环境。

安装、迁移、环境变量、真实数据来源、08:00 新加坡时间自动任务及部署说明见 [美国市场热点运维说明](docs/US_MARKET_INTELLIGENCE.md)。

## V1.1 云端文件说明

管理员可创建共享文件夹，按员工或用户组授权；员工可上传、预览、下载及管理获授权的资料。首次使用、升级和对象存储配置见 [云盘使用与运维](docs/DRIVE.md)。

## 首次安装

开发和验收使用 Python 3.12、Node.js 24 和 npm 11。推荐使用上述版本。以下命令从项目根目录执行，示例使用 Bash。

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm ci --prefix frontend
cp .env.example .env
python -m alembic upgrade head
python -m scripts.init_admin
```

最后一条命令在终端中隐藏输入，要求两次输入 6–128 位密码。管理员账号为 `admin`。Windows PowerShell 的激活命令为 `.\.venv\Scripts\Activate.ps1`，复制配置使用 `Copy-Item .env.example .env`。

云端验收可以用 `python -m scripts.init_admin --invite` 替代交互式初始化。命令输出以 `/activate#` 开头的路径，把它追加到可信 HTTPS 站点地址后，将链接私下交给管理员。若预览跳转或刷新后提示缺少邀请码，可在表单中粘贴原消息里的完整链接或其 `#` 后的邀请码。链接有效期为 24 小时，使用一次即失效。激活前可再次执行该命令换发，旧链接立即失效。账号激活后，初始化命令会拒绝重建。服务日志、Git 提交和工单中均应避开邀请链接。

## 开发启动

在第一个终端激活虚拟环境后启动后端。

```bash
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8100 --reload
```

在第二个终端，从项目根目录启动前端。

```bash
npm run dev --prefix frontend
```

浏览器访问 [本机开发入口](http://localhost:5173)。Vite 会把 `/api` 转发至后端。默认配置允许 localhost 和 127.0.0.1 的开发端口。

## 构建与同源预览

```bash
npm run build --prefix frontend
python -m uvicorn backend.app.preview:app --host 127.0.0.1 --port 3000
```

浏览器访问 [本机构建预览](http://localhost:3000)。预览入口加载 `frontend/dist`，同源提供静态页面、Vue Router 入口及后台接口。云环境使用 `--host 0.0.0.0` 并通过平台的私有 HTTP 预览访问。请将该预览的完整源地址写入 `APP_ORIGINS`，HTTPS 下设置 `COOKIE_SECURE=true`，然后重启后端。修改前端后重新构建即可。

| 配置 | 含义 |
| --- | --- |
| `DATABASE_URL` | 默认指向 `database/admin.sqlite3`。相对路径以服务启动目录为基准。 |
| `COOKIE_SECURE` | HTTPS 设为 `true`，本机 HTTP 开发设为 `false`。 |
| `APP_ORIGINS` | 允许写请求的浏览器源，用英文逗号分隔，包含协议和非默认端口，不带路径或末尾斜杠。 |

## 验收测试

```bash
python -m pip install -r backend/requirements-test.txt
python -m playwright install chromium
npm run build --prefix frontend
python -m pytest -q tests
python -m alembic check
```

已有系统 Chromium 时可跳过浏览器下载。通过环境变量 `CHROMIUM_PATH` 可指定可执行文件。Linux 缺少浏览器系统库时，可按 Playwright 的系统依赖提示安装。测试会为每个场景创建临时磁盘数据库、执行正式迁移、签发初始化邀请并启动独立服务。桌面和手机流程会输出截图到 pytest 临时目录。现场数据库与测试数据相互隔离。

## 换设备继续开发

已获得仓库访问权限的新设备可执行以下命令，然后按首次安装流程建立开发环境。

```bash
git clone https://github.com/xinyitao5/admin-system.git
cd admin-system
```

Git 只传递代码、迁移和文档。需要延续已有账号数据时，须单独备份并安全迁移数据库。新会话依次阅读 [开发规范](AGENTS.md)、[项目架构](PROJECT.md)、[进度](TODO.md) 和 [更新记录](CHANGELOG.md)。

如果持有本次交付的 Git bundle，可以在目标电脑恢复完整提交历史。

```bash
git clone -b main admin-system.bundle admin-system
cd admin-system
git remote -v
```

从 bundle 恢复后，将 origin 指向私有仓库并获取最新提交。

```bash
git remote set-url origin https://github.com/xinyitao5/admin-system.git
git fetch origin
git branch --set-upstream-to=origin/main main
git pull --ff-only
```

## 项目入口

- [项目架构与安全决策](PROJECT.md)
- [接口与前端路由](docs/API.md)
- [版本进度](TODO.md)

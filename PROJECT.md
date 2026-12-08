# 项目架构与技术决策

## V1.1 云盘架构

新增 drive 模块复用现有用户、Session、CSRF 和写事务。Alembic 0002 新建八张云盘元数据表。权限计算位于 policy.py，二进制数据交给 storage.py。浏览器界面接入原布局和路由守卫。设计、访问控制和运行限制见 [云盘说明](docs/DRIVE.md)。下文记录 V1.0 基础架构。

## 边界

后台管理系统 v1.0.0 提供账号认证、后台基础布局、用户管理和个人中心。两种角色固定为 `admin`、`user`。本阶段普通用户的授权范围为本人的个人中心和密码操作。后续增加业务模块时，按前端页面与后端路由分别扩展，继续复用认证依赖。

## 模块定位

| 路径 | 职责 |
| --- | --- |
| `frontend/src/router.ts`、`stores/auth.ts`、`api.ts` | 路由守卫、内存中的身份与 CSRF、统一请求与失效处理 |
| `frontend/src/views`、`components` | 登录、初始化、用户管理、个人中心、导航、表单 |
| `backend/app/main.py`、`web.py` | 应用装配、请求来源检查、安全响应头、响应格式 |
| `backend/app/security.py`、`routes` | 会话、权限、尝试次数、账号管理与密码操作 |
| `backend/app/db.py`、`models.py`、`schemas.py` | 连接、事务、数据模型与输入验证 |
| `backend/migrations` | 数据库版本，当前为 0001 |
| `backend/app/preview.py` | 同源提供生产构建产物，支持直接进入前端路由 |
| `scripts/init_admin.py` | 有终端权限的操作者一次性初始化管理员 |
| `database`、`tests` | 本地数据库存放目录、独立端到端验收 |

## 数据与并发

`users` 包含 id、username、password_hash、nickname、email、role、status、last_login_at、created_at、updated_at。账号统一转小写且具有唯一约束。昵称可修改，状态为 active 或 disabled。时间按 UTC 持久化，接口携带时区，前端按访问者设备的时区显示。

认证使用三个辅助表。auth_sessions 保存会话或首次设置密码凭证的 SHA-256 摘要、用户 ID 与过期时间。login_attempts 保存账号及来源地址的限流计数。auth_guard 的固定行用于关系数据库的身份变更并发锁，Alembic 负责建立该行。

SQLite 的身份写事务在读取权限前取得 BEGIN IMMEDIATE 写锁，PostgreSQL/MySQL 分支使用 READ COMMITTED 和固定行的 FOR UPDATE 锁。事务内同时检查其他有效管理员、更新角色或状态并吊销会话。该选择适用于小规模管理后台。账号搜索使用参数化 ORM 查询，按字面值处理通配符。

## 登录与浏览器安全

- 使用 Argon2id 和独立随机盐存储密码。CLI 初始化可以直接设置密码，或生成 256 位随机的一次性链接。邀请使用 URL fragment 传递，首次加载即从地址栏移除。页面刷新或跳转丢失 fragment 时，可粘贴原始链接恢复激活表单。服务验证摘要与期限，事务内设置密码并撤销邀请。
- 会话 ID 来自操作系统安全随机源。数据库只保存摘要。HttpOnly、SameSite=Lax、Path=/，HTTPS 启用 Secure 和 `__Host-` 前缀。普通登录的服务端上限为 8 小时，记住登录后为 14 天。前端只在内存中保存用户信息和 CSRF 值。
- 写请求须携带自定义请求头。浏览器提供 Origin 时必须与环境配置精确匹配。登录后的写请求额外校验与当前随机会话绑定的 CSRF 值。开发代理和构建预览均使用同源 API。
- Vue 默认文本转义、内容安全策略和响应头用于减少脚本注入风险。接口校验显式字段，响应排除密码摘要。业务响应与校验错误使用统一格式。
- 同一账号 15 分钟内失败 8 次、同一来源失败 60 次将触发限流。修改密码时的旧密码校验也计入限额。不存在或禁用的账号使用相同登录错误提示。部署在反向代理后，只应信任实际代理来源提供的客户端地址。
- 禁用、角色变更、管理员重置密码和本人改密均立即撤销该用户的全部会话。退出仅撤销当前会话。服务端每次重新核对身份及当前角色。

## 数据库与部署方向

SQLite 为本版已验收的数据库。切换 PostgreSQL 或 MySQL 可配置 SQLAlchemy URL 并安装 psycopg 或 PyMySQL。迁移时先在目标数据库运行 Alembic，在隔离环境验证约束、排序规则、并发和数据搬迁，再由用户确认切换。现有 SQLite 数据需要单独迁移。

前端构建与 API 代码分开，可在同一 HTTPS 源下通过反向代理组合部署。后续 Docker 化可复用构建命令、Uvicorn 入口、数据库卷和环境变量，迁移命令应在服务启动前执行。生产域名、备份周期和发布方式待部署阶段确认。

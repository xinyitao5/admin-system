# 更新记录

## v1.0.0 · 首次验收版

- 建立 Vue 3、Vite、TypeScript、Element Plus、Vue Router、Pinia 与 FastAPI、SQLAlchemy、Alembic 项目。
- 引入 SQLite 用户模型、会话摘要、登录尝试限额及并发保护。提供终端设置密码和限时邀请两种管理员初始化方式。
- 上线深色中文登录、响应式工作台、用户管理与个人中心。管理员可以筛选用户、维护账号和权限，普通用户可以查看本人资料和修改密码。
- 增加 Argon2id、HttpOnly Cookie、会话有效期、CSRF 校验、角色保护和最后管理员保护。
- 加入可复现的数据库与 Chromium 验收、同源预览及跨设备接续说明。GitHub 私有远端连接进度见 TODO.md。

验收结果：生产构建和 Alembic 模型一致性检查通过。8 个自动化测试通过，其中 6 个覆盖服务端与初始化流程，2 个通过 Chromium 验证桌面及手机交互。开发模式的 Vite 代理及构建预览的健康检查均返回成功。

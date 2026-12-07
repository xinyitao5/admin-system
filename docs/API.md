# 接口与页面

接口前缀为 `/api`。成功返回 `{"code":0,"message":"成功","data":...}`。失败使用对应 HTTP 状态码，同步写入 code，message 为中文提示，data 为 null。写请求携带 `X-Requested-With: admin-system`。已登录的写请求还须提供 `X-CSRF-Token`。登录、激活和读取当前会话会返回 user 与 csrf。

| 方法与路径 | 访问级别 | 操作 |
| --- | --- | --- |
| GET /health | 公开 | 验证服务与迁移后的数据库可访问 |
| POST /auth/activate | 一次性邀请 | 提交 token、password，激活预留管理员并登录 |
| POST /auth/login | 公开 | 提交 username、password、remember |
| GET /auth/me | 登录 | 当前用户与当前会话 CSRF 值 |
| POST /auth/logout | 登录 | 撤销当前会话 |
| POST /auth/password | 登录 | 提交 current_password、password；成功后重新登录 |
| GET /users | 管理员 | q、role、status、page、size；返回 items 和筛选后的 total |
| GET /users/stats | 管理员 | 全库 total、active、disabled、admins |
| POST /users | 管理员 | username、nickname、email、role、status、password；成功返回 201 |
| PUT /users/{id} | 管理员 | 更新 nickname、email、role、status |
| PUT /users/{id}/status | 管理员 | 查询参数 status 取 active 或 disabled |
| POST /users/{id}/password | 管理员 | 提交新 password，撤销目标用户所有会话 |

新账号长度为 3–48 位，可用英文字母、数字、点、下划线、横线。密码长度为 12–128 位，昵称长度为 1–64 位，邮箱可空。角色为 admin 或 user。分页默认每页 10 条，单次最多 100 条，以用户 ID 倒序返回。

未登录或会话失效返回 401，权限或请求来源验证失败返回 403，账号冲突和最后管理员保护返回 409，输入校验失败返回 422，限流返回 429。

页面包括登录 `/login`、首次激活 `/activate`、用户管理 `/users` 和个人中心 `/profile`。未登录访问后台跳转至登录页，普通用户访问用户管理跳转至个人中心。

# Linux 自动发布

## 项目扫描

| 检查项 | 识别结果 |
| --- | --- |
| 仓库 | `xinyitao5/admin-system`，生产分支为 `main`。依赖和业务代码分为 `frontend/`、`backend/`、`scripts/`、`tests/`。 |
| 前端 | Vue 3、TypeScript、Vite 7、Vue Router。用 `frontend/package-lock.json` 执行 `npm ci`，`npm run build --prefix frontend` 先类型检查，再输出到 `frontend/dist`。 |
| 后端 | 生产是 Python 3.11.13、FastAPI、Uvicorn，锁定依赖在 `backend/requirements.txt`。CI 对齐生产的 3.11。运行入口为 `backend.app.preview:app`，在同源提供 SPA、静态资源和 API。 |
| 数据 | SQLAlchemy、SQLite、Alembic。仓库有从 `0001` 到 `0005` 的迁移，应用健康接口实际查询数据库中的 `auth_guard`。 |
| 持久化 | 生产使用本机云盘 `/var/lib/admin-system/drive`，SQLite 位于 `/var/lib/admin-system/database/admin.sqlite3`，当前迁移为 `0005`。 |
| 生产运行 | Workbench 核实了 Alibaba Cloud Linux 3.2104 U14.1、x86_64、glibc 2.32、systemd 239。接管前从 `/opt/admin-system` 手动发布。现由 `admin-system` 账号通过 systemd socket activation 从 `/var/www/admin-system/current` 启动一个 Uvicorn worker，并继续读取 `app.env` 和热点代理的独立 EnvironmentFile。 |
| 容器与反向代理 | 仓库无 Docker、Compose 或 PM2 配置。生产 Nginx 把主站 HTTPS 转发至 `127.0.0.1:8100`，主站请求体上限为 16 MB。Nginx 另代理独立的 `/traffic-system/`，本次发布范围限定为后台管理系统。 |

GitHub Actions 负责构建和测试，通过 SSH 发送该提交对应的压缩包。服务器从依赖锁文件对应的只读缓存或压缩包安装 Python 3.11 的兼容 wheels，并在现有 SQLite 上核对迁移版本。生产路径固定为 `/var/www/admin-system`。

## 文件清单

| 文件 | 用途 |
| --- | --- |
| [deploy.yml](../.github/workflows/deploy.yml) | main 与手动触发、安装依赖、测试构建、wheelhouse、SSH 发布 |
| [deploy.sh](../deploy/deploy.sh)、[rollback.sh](../deploy/rollback.sh)、[health-check.sh](../deploy/health-check.sh) | 部署、回滚、健康检查 |
| [common.sh](../deploy/common.sh)、[ssh-entry.sh](../deploy/ssh-entry.sh) | 共享发布锁、版本状态、历史清理和 SSH 强制命令 |
| [artifact.py](../deploy/artifact.py)、[database.sh](../deploy/database.sh)、[database.py](../deploy/database.py) | 压缩包校验、备份和审批过的迁移 |
| [server.conf.example](../deploy/server.conf.example)、[admin-system-deploy.sudoers](../deploy/admin-system-deploy.sudoers) | 服务器公共配置与最小权限模板 |
| [admin-system.socket](../deploy/admin-system.socket)、[systemd-current.conf](../deploy/systemd-current.conf)、[nginx-assets.conf](../deploy/nginx-assets.conf) | systemd 接管及可选 Nginx 静态资源配置 |
| [test_deploy.py](../deploy/test_deploy.py) | 构建包、Linux 故障和继承监听套接字的测试 |
| `.gitattributes` 和后端依赖表 | 部署文件的 LF 换行，锁定生产现用 SOCKS 代理所需的 `socksio` |
| README、PROJECT、CHANGELOG、TODO | 更新开发入口、架构和验收记录 |

## 当前阿里云进度

已建立 `/var/www/admin-system`、独立的 `admin-deploy` 账号、生产数据映射和 `69b4650` 回滚基线。已完成 SQLite 在线备份、健康检查和 systemd 接管。部署账号使用仅允许发布的 SSH 公钥，sudo 规则限定本项目的服务重启和数据库运维命令。

当前服务器已启用 `main` 分支自动部署。首次正式发布因跨境链路上传完整依赖包超时，线上基线继续运行。服务器准备好只读依赖缓存并同步发布脚本后，`774cbc4` 通过 [GitHub Actions 正式发布](https://github.com/xinyitao5/admin-system/actions/runs/48770687033)。Workbench 复核了活动进程目录、首页与静态资源、API、SQLite 和 systemd 状态。

本地 45 项业务回归通过，包含桌面和移动端。阿里云上以 `nobody` 在独立目录完成 9 项部署测试，覆盖损坏包、构建缺失、锁冲突、未经批准的迁移、健康检查失败自动回滚、手动回滚、持久化、版本清理及真实 Uvicorn TCP socket 继承。GitHub Actions 还会测试精简包的依赖缓存校验。每次发布结果可在 GitHub Actions 的 `production` 任务和服务器发布日志中核对。

| 目录 | 用途 |
| --- | --- |
| `current` | 原子替换的正式版本软链接 |
| `releases/<完整 SHA>` | 每版独立代码、前端产物及虚拟环境 |
| `shared/.env` | 指向当前生产环境文件，继续由 systemd 读取 |
| `shared/database`、`shared/storage`、`shared/uploads` | 指向原有数据库或对象目录。uploads 为本机云盘目录的别名 |
| `shared/logs`、`logs` | 发布日志入口及实际目录 |
| `deploy`、`state` | root 安装的控制脚本、批准文件，以及发布锁和版本流水 |

## 首次初始化

在已复核的生产维护窗口执行以下步骤。先在测试机用同样方式演练。将下文的 **`SOURCE`** 改为实际审核副本路径。已有站点继续使用原服务账号和持久化目录。实际启用前核对目标的 Python 3.11、x86_64、glibc 版本至少 2.28，以及来自 GitHub runner 的 SSH 入站路径。

```bash
sudo systemctl show admin-system.service \
  -p User -p Group -p WorkingDirectory -p EnvironmentFiles -p FragmentPath -p DropInPaths
sudo ss -ltnp
sudo nginx -T 2>/dev/null | grep -E '^\s*(listen|location|root|alias|proxy_pass|client_max_body_size)\b'
uname -m
ldd --version | head -1
curl --fail --silent --show-error https://120.76.179.9/api/health
```

从正在运行的进程核对本机存储路径，仅显示与存储相关的非密钥字段。

```bash
sudo /opt/admin-system/.venv/bin/python - "$(systemctl show -p MainPID --value admin-system.service)" <<'PY'
import os
import sys
from pathlib import Path
pid = int(sys.argv[1])
assert pid > 0
values = dict(item.split(b"=", 1) for item in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0") if b"=" in item)
db = os.fsdecode(values.get(b"DATABASE_URL", b""))
assert db.startswith("sqlite:////"), "确认实际 SQLite 路径后再继续"
print(db)
print("DRIVE_PROVIDER=" + os.fsdecode(values.get(b"DRIVE_PROVIDER", b"local")))
print("DRIVE_ROOT=" + os.fsdecode(values.get(b"DRIVE_ROOT", b"/opt/admin-system/.drive-storage")))
PY
```

以下命令以 root 执行。`SOURCE` 是本次部署基础设施提交的审核副本。`LEGACY` 是正在使用的旧服务路径。若检测到已有同名账号或发布目录，先核对它们的现有权限再接续。S3 部署使用现有 S3 环境配置，并为本机备用映射选择已存在的持久化目录。

```bash
set -Eeuo pipefail
SOURCE=/路径/已审核的项目
LEGACY=/opt/admin-system
ROOT=/var/www/admin-system
DB=/var/lib/admin-system/database/admin.sqlite3
OBJECTS=/var/lib/admin-system/drive
PYTHON=$(readlink -f "$LEGACY/.venv/bin/python")
PUBLIC_HEALTH=https://120.76.179.9/api/health

test -f "$DB" && test -d "$OBJECTS" && test -s "$LEGACY/frontend/dist/index.html"
"$PYTHON" -c 'import sys; assert sys.version_info[:2]==(3,11); import ensurepip'
id admin-system
command -v flock curl sudo visudo getent
test ! -e "$ROOT" && test ! -L "$ROOT"
getent passwd admin-deploy >/dev/null ||
  useradd --user-group --create-home --home-dir /var/lib/admin-deploy --shell /bin/bash admin-deploy
DEPLOY_HOME=$(getent passwd admin-deploy | cut -d: -f6)
test "$DEPLOY_HOME" = /var/lib/admin-deploy
chown root:root "$DEPLOY_HOME"
chmod 0755 "$DEPLOY_HOME"
install -d -o root -g root -m 0755 "$DEPLOY_HOME/.ssh"

install -d -o root -g admin-deploy -m 1775 "$ROOT"
install -d -o root -g root -m 0755 "$ROOT/deploy" "$ROOT/shared" \
  "$ROOT/deploy/migrations" "$ROOT/deploy/rollback-schema"
install -d -o admin-deploy -g admin-deploy -m 0755 "$ROOT/releases" "$ROOT/state"
install -d -o admin-deploy -g admin-deploy -m 0750 "$ROOT/logs"
install -d -o admin-system -g admin-system -m 0700 /var/backups/admin-system-cicd
install -o root -g root -m 0755 "$SOURCE"/deploy/*.sh "$ROOT/deploy/"
install -o root -g root -m 0644 "$SOURCE"/deploy/{artifact,database}.py "$ROOT/deploy/"
printf 'DEPLOY_PYTHON=%q\nDATABASE_PATH=%q\nBACKUP_DIR=%q\nHEALTHCHECK_URL=%q\nAPP_USER=admin-system\n' \
  "$PYTHON" "$DB" /var/backups/admin-system-cicd "$PUBLIC_HEALTH" > "$ROOT/deploy/server.conf"
chmod 0644 "$ROOT/deploy/server.conf"

ln -s /etc/admin-system/app.env "$ROOT/shared/.env"
ln -s "$(dirname "$DB")" "$ROOT/shared/database"
ln -s "$OBJECTS" "$ROOT/shared/storage"
ln -s "$ROOT/shared/storage" "$ROOT/shared/uploads"
ln -s "$ROOT/logs" "$ROOT/shared/logs"
sudo -u admin-system test -r "$DB"
sudo -u admin-system test -w "$(dirname "$DB")"
sudo -u admin-system test -w "$OBJECTS"
sudo -u admin-system test -w /var/backups/admin-system-cicd

policy="$SOURCE/deploy/admin-system-deploy.sudoers"
visudo -cf "$policy"
install -o root -g root -m 0440 "$policy" /etc/sudoers.d/admin-system-deploy
```

初始化基线时，先确认旧目录的 Git 已提交代码与线上版本一致。下面只复制业务代码、迁移和构建产物，基线可复用原虚拟环境。保留 `/opt/admin-system` 直到基线退出回滚窗口。

```bash
old=$(git -C "$LEGACY" rev-parse HEAD)
[[ $old =~ ^[0-9a-f]{40}$ ]]
test -z "$(git -C "$LEGACY" status --porcelain --untracked-files=no)"
baseline="$ROOT/releases/$old"
sudo -u admin-deploy mkdir "$baseline"
git -C "$LEGACY" archive "$old" backend scripts alembic.ini |
  sudo -u admin-deploy tar -xf - -C "$baseline"
sudo -u admin-deploy mkdir "$baseline/frontend"
sudo -u admin-deploy cp -R "$LEGACY/frontend/dist" "$baseline/frontend/dist"
sudo -u admin-deploy ln -s "$LEGACY/.venv" "$baseline/.venv"
sudo -u admin-deploy ln -s "$ROOT/shared/database" "$baseline/database"
sudo -u admin-deploy ln -s "$ROOT/shared/storage" "$baseline/.drive-storage"
schema=$(sudo -u admin-deploy sudo -n -u admin-system -- "$ROOT/deploy/database.sh" inspect)
printf '{"sha":"%s","branch":"main","schema":"%s"}\n' "$old" "$schema" |
  sudo -u admin-deploy tee "$baseline/RELEASE.json" >/dev/null
sudo -u admin-deploy touch "$baseline/.ready"
sudo -u admin-deploy ln -s "$baseline" "$ROOT/current"
printf '%s\n' "$old" | sudo -u admin-deploy tee "$ROOT/state/successful" >/dev/null
sudo -u admin-deploy "$ROOT/deploy/health-check.sh" "$old"
sudo -u admin-deploy sudo -n -u admin-system -- "$ROOT/deploy/database.sh" backup
```

### 经批准的首次 systemd 接管

核对当前 unit 的 `ExecStartPre`。示例 drop-in 会清除旧的启动前 Alembic 自动迁移，流程由受审批的发布步骤接管。存在其他业务预启动指令时，先将其移入新 drop-in。确认 `/etc/admin-system` 中其余 EnvironmentFile 和环境配置照原路径加载。以下命令只操作本项目的 service 和 socket。Nginx 可以继续将站点代理到相同的 8100 端口。可选的 Nginx 静态资源配置在 [nginx-assets.conf](../deploy/nginx-assets.conf)，放入现有 HTTPS server 块前应审核并通过 `nginx -t`。

```bash
unit_dropin=/etc/systemd/system/admin-system.service.d/90-cicd.conf
socket_unit=/etc/systemd/system/admin-system.socket
test ! -e "$unit_dropin" && test ! -e "$socket_unit"
install -d -m 0755 /etc/systemd/system/admin-system.service.d
install -m 0644 "$SOURCE/deploy/systemd-current.conf" "$unit_dropin"
install -m 0644 "$SOURCE/deploy/admin-system.socket" "$socket_unit"
systemctl daemon-reload
systemd-analyze verify admin-system.socket admin-system.service

systemctl stop admin-system.service
if systemctl enable --now admin-system.socket &&
   systemctl start admin-system.service &&
   sudo -u admin-deploy "$ROOT/deploy/health-check.sh" "$old"; then
  printf '%s\n' '基线接管完成'
else
  systemctl stop admin-system.socket admin-system.service || true
  systemctl disable admin-system.socket || true
  rm -f -- "$unit_dropin" "$socket_unit"
  systemctl daemon-reload
  systemctl start admin-system.service
  exit 1
fi
```

## GitHub 配置

使用 GitHub Settings → Environments 新建 `production`，限制部署分支为 `main`。给 main 设置评审并对部署工作流和脚本的修改做审查。需要每天自动发布时为日常发布保留自动路径，迁移审批由服务器上的版本文件单独控制。环境保护规则受仓库可见性和 GitHub 套餐影响。 [GitHub 部署环境](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)

| 类型 | 名称 | 配置 |
| --- | --- | --- |
| 仓库 Variable | `DEPLOY_ENABLED` | 初始化和预发布演练期间填 `false`。维护窗口接管完成后改为 `true`。 |
| 仓库 Variable（可选） | `WHEELHOUSE_CACHE_SHA256` | 服务器已准备的 `backend/requirements.txt` 的 SHA-256。只有与本次版本的锁文件完全一致时，CI 才发送精简包。 |
| production Variable | `SERVER_HOST`、`SERVER_PORT` | runner 能访问的 SSH 地址和端口。 |
| production Variable | `SERVER_USER` | `admin-deploy`。 |
| production Variable | `DEPLOY_PATH` | `/var/www/admin-system`。 |
| production Variable | `HEALTHCHECK_URL` | `https://120.76.179.9/api/health`，与服务器 `server.conf` 一致。 |
| production Secret | `SSH_PRIVATE_KEY` | CI 专用 Ed25519 私钥，完整 OpenSSH 格式。 |
| production Secret | `SSH_KNOWN_HOSTS` | 管理员通过服务器控制台验证的 SSH 主机公钥记录。默认端口用主机名，其他端口用 `[主机]:端口`。 |

在受控设备运行 `ssh-keygen -t ed25519 -f ./admin-system-ci -C admin-system-ci`。使用无口令的专用密钥供任务自动读取。私钥直接写入 GitHub Secret，公钥文件通过管理员通道交给 Linux。下列示例从 Linux 上已核对的公钥文件生成单一受限的授权条目。

```bash
CI_PUB=/路径/已核对的/admin-system-ci.pub
test ! -e "$DEPLOY_HOME/.ssh/authorized_keys"
ssh-keygen -lf "$CI_PUB"
{ printf 'restrict,command="/var/www/admin-system/deploy/ssh-entry.sh" '; cat "$CI_PUB"; } \
  > "$DEPLOY_HOME/.ssh/authorized_keys"
chown root:root "$DEPLOY_HOME/.ssh/authorized_keys"
chmod 0644 "$DEPLOY_HOME/.ssh/authorized_keys"
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

从服务器控制台读取并核对主机公钥和指纹。在 GitHub Secret 中写入类似 `host ssh-ed25519 <服务器公钥正文>` 的记录。现有安全组若未向 runner 开放 SSH，应先规划受控入站路线。Actions 设置允许本工作流固定版本的 GitHub 官方 Actions 即可。

跨区域 SSH 较慢时，可用管理员账号一次下载锁定的 wheels 到 `shared/wheelhouse/<锁文件 SHA-256>`，并将缓存设为部署账户只读。使用生产的 Python 3.11 和经核对的锁文件执行 `python -m pip download --only-binary=:all: -r requirements.txt --dest <缓存目录>`。更新 GitHub 变量后，同一份锁文件的发布继续采用离线安装。锁文件发生变化时，CI 自动发送包含 wheels 的完整包。

生产 sshd 当前监听 22，并支持公钥认证。部署账号保留锁定的密码，授权文件由 root 管理。可用 `sshd -T -C user=admin-deploy,host=localhost,addr=127.0.0.1` 核对账号有效策略，然后使用专用密钥完成首次 SSH 验收。

## 首次发布验收

1. 在测试仓库的 `main` 使用独立测试机和独立的 `production` 环境完成一次 Push。验证 Build 通过、SSH 发布成功、`current` 指向该次提交。
2. 仍在测试机模拟构建文件缺失、错误 SSH 主机指纹和断流、后台健康检查失败与重叠发布，再查看旧版本、日志和持久化文件。测试代码在 `deploy/test_deploy.py`，真实 SSH 和 GitHub 触发须在该环境单独验证。
3. 上线时先核对基线健康检查，将生产仓库 `DEPLOY_ENABLED` 设为 `true`。通过 Actions → 构建并发布后台管理系统 → Run workflow → `main` 运行一次，或推送已审核提交。
4. 观察 CI 的构建、校验和远程发布结果，运行下方命令核对实际 SHA、数据库可用和服务状态。下一次测试仓库的 Push 用于确认自动触发。

```bash
readlink -f /var/www/admin-system/current
sudo -u admin-deploy /var/www/admin-system/deploy/health-check.sh
tail -n 20 /var/www/admin-system/logs/history.tsv
systemctl is-active admin-system.service admin-system.socket
```

GitHub 并发组串行发布，服务器锁覆盖备份、迁移、切换和人工回滚。发布前核对 main 的提交，较早运行不能覆盖已发布的新版本。发布日志按 SHA 和运行号保存，包含结果、耗时和失败阶段。保留最近 10 个成功版本，当前版本若更早也继续保留。失败版本有日志留痕。数据目录和 SQLite 备份的生命周期独立于发布清理。

## 数据库迁移及回滚

普通提交沿用现有数据库，发布前制作 SQLite 在线快照并执行完整性检查。已有 Alembic 迁移文件视为不可修改，新迁移以追加形式提交。每次发布核对数据库与制品中的 Alembic 目标版本。

对经审查的 **向前及向后兼容** 迁移，用 root 写入专用文件。内容依次为当前数据库版本、目标版本、当前线上完整 SHA。文件名是此次发布的完整 SHA。自动任务以应用账号执行原有 `alembic upgrade head`。失败时保持原代码链接，管理员检查 SQLite 变更和受保护的迁移日志。SQLite 可能存在部分 DDL 已提交的情况。备份文件在 `/var/backups/admin-system-cicd`。

```bash
# 在已完成测试机验证、审查过 SQL 之后，用实际值替换这四个变量。
next='待发布完整SHA'
current='现在线上完整SHA'
db_from='当前数据库版本'
db_to='待发布数据库版本'
[[ $next =~ ^[0-9a-f]{40}$ && $current =~ ^[0-9a-f]{40}$ ]]
printf '%s %s %s\n' "$db_from" "$db_to" "$current" > "/var/www/admin-system/deploy/migrations/$next"
chmod 0644 "/var/www/admin-system/deploy/migrations/$next"
```

不可逆迁移采用人工审批的维护流程，独立安排写停和经验证的恢复计划。代码回滚只切换 release 和服务，数据库保持当前版本。如果管理员确认旧代码可用当前 schema，可在 `deploy/rollback-schema/<目标完整SHA>` 写入精确的当前数据库版本后执行手动回滚。

```bash
sudo -u admin-deploy /var/www/admin-system/deploy/rollback.sh --list
sudo -u admin-deploy /var/www/admin-system/deploy/rollback.sh
rollback_sha='成功版本的完整SHA'
sudo -u admin-deploy /var/www/admin-system/deploy/rollback.sh "$rollback_sha"
```

## 剩余中断风险

首次由旧监听切换到 socket activation 时，8100 的监听会短暂交接。后续更新由 systemd 保持监听，新连接可排队。已有连接由 Uvicorn 限时收尾。大文件上传、长连接、队列积压、网络超时、TLS 或数据库故障仍可能导致请求失败。旧页面动态加载已退休的静态资源时可能需要刷新。SQLite 迁移会占写锁，应安排低峰期。代码回滚与故障恢复也会再次重启应用服务。

日常发布使用 GitHub Actions。线上版本和回滚历史以 `current` 与 `logs/history.tsv` 为准。

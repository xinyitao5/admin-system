#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPTS=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
ROOT=$(dirname -- "$SCRIPTS")
RELEASES=$ROOT/releases
SHARED=$ROOT/shared
STATE=$ROOT/state
LOGS=$ROOT/logs

# 仅加载管理员安装的部署配置，业务密钥由 systemd 加载。
[[ -f "$SCRIPTS/server.conf" && ! -L "$SCRIPTS/server.conf" ]] || {
  printf '%s\n' '缺少 server.conf，请完成服务器初始化。' >&2
  exit 1
}
# shellcheck source=/dev/null
source "$SCRIPTS/server.conf"
: "${DEPLOY_PYTHON:?}" "${DATABASE_PATH:?}" "${BACKUP_DIR:?}" "${HEALTHCHECK_URL:?}"
SYSTEMCTL=${SYSTEMCTL:-/usr/bin/systemctl}
SUDO=${SUDO:-/usr/bin/sudo}
APP_USER=${APP_USER:-admin-system}
UNIT=admin-system.service
KEEP_RELEASES=10

fail() {
  printf '%s\n' "$*" >&2
  exit 1
}

valid_sha() {
  [[ $1 =~ ^[0-9a-f]{40}$ ]]
}

current_release() {
  local path
  [[ -L "$ROOT/current" ]] || return 1
  path=$(realpath -e -- "$ROOT/current") || return 1
  [[ $(dirname -- "$path") == "$RELEASES" && -d $path ]] || return 1
  valid_sha "${path##*/}" || return 1
  printf '%s\n' "${path##*/}"
}

release_ready() {
  valid_sha "$1" && [[ -d "$RELEASES/$1" && ! -L "$RELEASES/$1" &&
    -f "$RELEASES/$1/.ready" && -x "$RELEASES/$1/.venv/bin/python" ]]
}

acquire_lock() {
  [[ -d "$RELEASES" && ! -L "$RELEASES" && -d "$STATE" && ! -L "$STATE" &&
    -d "$LOGS" && ! -L "$LOGS" ]] || fail '发布目录未初始化'
  exec 9>"$STATE/deploy.lock"
  flock -n 9 || fail '已有部署或回滚任务在运行'
}

record() {
  printf '%s\t%s\t%s\tmain\t%s\t%s\t%s\t%s\n' \
    "$(date -u +%FT%TZ)" "$1" "$2" "$3" "$((SECONDS - STARTED))" "$4" "$5" >> "$LOGS/history.tsv"
  printf '[%s] %s %s %s\n' "$(date -u +%FT%TZ)" "$1" "$2" "$3" || true
}

write_state() {
  local temporary
  temporary=$(mktemp "$STATE/.write.XXXXXXXX")
  printf '%s\n' "$2" > "$temporary"
  mv -Tf -- "$temporary" "$STATE/$1"
}

switch_current() {
  local temporary
  release_ready "$1" || return 1
  [[ ! -e "$ROOT/current" || -L "$ROOT/current" ]] || return 1
  temporary=$(mktemp -d "$ROOT/.switch.XXXXXXXX")
  ln -s -- "$RELEASES/$1" "$temporary/current" &&
    mv -Tf -- "$temporary/current" "$ROOT/current" && rmdir -- "$temporary"
}

check_health() {
  "$SCRIPTS/health-check.sh" "$1"
}

restart_service() {
  "$SUDO" -n -- "$SYSTEMCTL" restart "$UNIT"
}

# 文件只在切换前写入。即使进程断电，后续命令也可恢复旧版本。
recover_pending() {
  [[ -f "$STATE/pending" ]] || return 0
  local previous target extra live
  read -r previous target extra < "$STATE/pending"
  [[ -z $extra ]] && release_ready "$previous" && valid_sha "$target" || return 1
  live=$(current_release) || return 1
  [[ $live == "$target" || $live == "$previous" ]] || return 1
  if [[ $live == "$target" ]]; then
    switch_current "$previous" || return 1
  fi
  restart_service && check_health "$previous" || return 1
  rm -f -- "$STATE/pending"
  record recovery "$target" rolled_back "$previous" restored_previous
}

activate_release() {
  local target=$1 previous=$2
  write_state pending "$previous $target"
  switch_current "$target"
  restart_service
  check_health "$target"
}

db_command() {
  "$SUDO" -n -u "$APP_USER" -- "$SCRIPTS/database.sh" "$1"
}

rollback_schema_allowed() {
  local target=$1 schema actual
  schema=$("$DEPLOY_PYTHON" "$SCRIPTS/artifact.py" schema "$RELEASES/$target")
  actual=$(db_command inspect)
  if [[ $actual != "$schema" ]]; then
    [[ -f "$SCRIPTS/rollback-schema/$target" &&
      $(< "$SCRIPTS/rollback-schema/$target") == "$actual" ]]
  fi
}

remove_release() {
  local sha=$1 directory="$RELEASES/$1" active
  valid_sha "$sha" && [[ -d $directory && ! -L $directory &&
    $(realpath -e -- "$directory") == "$directory" ]] || return 1
  active=$(current_release) || return 1
  [[ $active != "$sha" ]] || return 1
  rm -rf --one-file-system -- "$directory"
}

prune_releases() {
  local sha live count=0
  local -a to_remove=()
  live=$(current_release) || return 1
  while IFS= read -r sha; do
    if release_ready "$sha"; then
      ((count+=1))
      if (( count > KEEP_RELEASES )) && [[ $sha != "$live" ]]; then
        to_remove+=("$sha")
      fi
    fi
  done < <(tac "$STATE/successful" | awk '!seen[$0]++')
  for sha in "${to_remove[@]}"; do
    remove_release "$sha" || return 1
  done
}

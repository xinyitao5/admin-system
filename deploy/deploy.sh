#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"
umask 022

STARTED=$SECONDS
sha=${1:-}
checksum=${2:-}
run=${3:-}
expected_url=${4:-}
[[ $# == 4 && $run =~ ^[1-9][0-9]{0,11}$ && $checksum =~ ^[a-f0-9]{64}$ ]] &&
  valid_sha "$sha" && [[ $expected_url == "$HEALTHCHECK_URL" ]] ||
  fail '用法：deploy.sh SHA SHA256 RUN_NUMBER HEALTHCHECK_URL < release.tar.gz'

acquire_lock
trap '' PIPE
exec > >(tee -p -a "$LOGS/deploy-$sha-$run.log") 2>&1
temp=
previous=-
phase=receive
prepared_by_this_run=0
finish() {
  local code=$?
  trap - EXIT HUP INT TERM
  set +e
  if (( code != 0 )); then
    record deploy "$sha" failed "$previous" "$phase"
    if [[ $phase == migration ]]; then
      rm -f -- "$STATE/migration-request"
    fi
    if ! recover_pending; then
      record recovery "$sha" failed "$previous" manual_recovery_required
    fi
    if (( prepared_by_this_run )) && [[ ! -f "$STATE/pending" ]]; then
      remove_release "$sha" || true
    fi
  fi
  if [[ -n $temp && $temp == "$RELEASES"/.upload.* && -d $temp && ! -L $temp ]]; then
    rm -rf --one-file-system -- "$temp"
  fi
  exit "$code"
}
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

recover_pending || fail '旧发布状态无法自动恢复，请核对服务和日志'
previous=$(current_release) || fail '缺少已验证的生产基线'
release_ready "$previous" || fail '生产基线缺少运行文件'
temp=$(mktemp -d "$RELEASES/.upload.XXXXXXXX")
timeout 1200 "$DEPLOY_PYTHON" "$SCRIPTS/artifact.py" receive "$temp/release.tar.gz" "$checksum"

phase=run_number
last=0
if [[ -f "$STATE/last-run" ]]; then
  last=$(< "$STATE/last-run")
fi
[[ $last =~ ^[0-9]{1,12}$ ]] || fail '发布序号记录损坏'
if [[ $previous == "$sha" ]]; then
  phase=duplicate_health
  check_health "$sha"
  if (( 10#$run > 10#$last )); then
    write_state last-run "$run"
  fi
  record deploy "$sha" skipped "$previous" already_current
  exit 0
fi
(( 10#$run > 10#$last )) || fail '该运行序号已过期，请从 main 启动新的运行'

phase=artifact
release=$RELEASES/$sha
if ! release_ready "$sha"; then
  if [[ -e $release || -L $release ]]; then
    remove_release "$sha" || fail '检测到不可安全清理的未完成版本'
  fi
  mkdir -m 0755 "$temp/app"
  "$DEPLOY_PYTHON" "$SCRIPTS/artifact.py" extract "$temp/release.tar.gz" "$temp/app" "$sha"
  mv -T -- "$temp/app" "$release"
  prepared_by_this_run=1
  phase=dependencies
  wheels=$release/wheelhouse
  if [[ ! -d $wheels ]]; then
    lock=$(sha256sum "$release/backend/requirements.txt")
    wheels=$SHARED/wheelhouse/${lock%% *}
    [[ -d $wheels && ! -L $wheels && ! -w $wheels &&
       ! -L "$SHARED/wheelhouse" && ! -w "$SHARED/wheelhouse" ]] ||
      fail '服务器缺少匹配的依赖缓存'
    printf '使用服务器依赖缓存 %s\n' "${lock%% *}"
  fi
  "$DEPLOY_PYTHON" -m venv "$release/.venv"
  timeout 240 "$release/.venv/bin/python" -m pip --isolated --disable-pip-version-check \
    install --no-index --only-binary=:all: --find-links "$wheels" -r "$release/backend/requirements.txt"
  [[ ( -d "$SHARED/database" || -L "$SHARED/database" ) &&
     ( -d "$SHARED/storage" || -L "$SHARED/storage" ) &&
     ( -f "$SHARED/.env" || -L "$SHARED/.env" ) ]] ||
    fail '共享数据映射缺失'
  ln -s -- "$SHARED/database" "$release/database"
  ln -s -- "$SHARED/storage" "$release/.drive-storage"
  touch -- "$release/.ready"
fi

phase=schema
for migration in "$RELEASES/$previous/backend/migrations/versions/"*.py; do
  [[ -f $migration ]] || continue
  cmp -s -- "$migration" "$release/backend/migrations/versions/${migration##*/}" ||
    fail '已经发布的 Alembic 迁移文件被修改或移除'
done
actual=$(db_command inspect)
expected=$("$DEPLOY_PYTHON" "$SCRIPTS/artifact.py" schema "$release")
if [[ $actual != "$expected" ]]; then
  [[ -f "$SCRIPTS/migrations/$sha" &&
    $(< "$SCRIPTS/migrations/$sha") == "$actual $expected $previous" ]] ||
    fail "数据库需要管理员批准迁移 ($actual → $expected)"
fi

phase=backup
db_command backup
if [[ $actual != "$expected" ]]; then
  phase=migration
  write_state migration-request "$sha $actual $expected $previous"
  db_command migrate
  [[ $(db_command inspect) == "$expected" ]] || fail '迁移后数据库版本不符'
  rm -f -- "$STATE/migration-request"
fi

phase=activate
activate_release "$sha" "$previous"
write_state last-run "$run"
printf '%s\n' "$sha" >> "$STATE/successful"
rm -f -- "$STATE/pending"
prepared_by_this_run=0
record deploy "$sha" success "$previous" healthy
prune_releases || record prune "$sha" warning "$previous" cleanup_incomplete

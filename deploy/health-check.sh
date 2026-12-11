#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

if [[ $# == 0 ]]; then
  sha=$(current_release) || fail '无法识别当前服务版本'
else
  [[ $# == 1 ]] || fail '用法：health-check.sh [SHA]'
  sha=$1
fi
release_ready "$sha" || fail '健康检查目标版本不可用'
[[ $HEALTHCHECK_URL =~ ^https://[A-Za-z0-9.:-]+/api/health$ ]] ||
  fail 'HEALTHCHECK_URL 必须是现有 HTTPS 入口的 /api/health'
release=$RELEASES/$sha
asset=$("$DEPLOY_PYTHON" "$SCRIPTS/artifact.py" asset "$release")
site=${HEALTHCHECK_URL%/api/health}
local_site=http://127.0.0.1:8100
temporary=$(mktemp -d)
trap 'rm -f -- "$temporary/index" "$temporary/asset" "$temporary/api"; rmdir -- "$temporary"' EXIT

request() {
  local code
  code=$(curl --silent --show-error --noproxy '*' --connect-timeout 2 --max-time 4 \
    --proto '=http,https' --output "$2" --write-out '%{http_code}' "$1") || return 1
  [[ $code == 200 ]]
}

http_checks() {
  local origin=$1
  request "$origin/" "$temporary/index" &&
    cmp -s -- "$release/frontend/dist/index.html" "$temporary/index" &&
    request "$origin$asset" "$temporary/asset" &&
    cmp -s -- "$release/frontend/dist$asset" "$temporary/asset" &&
    request "$origin/api/health" "$temporary/api" &&
    "$DEPLOY_PYTHON" -c 'import json, sys; d=json.load(open(sys.argv[1], encoding="utf-8")); sys.exit(0 if d.get("code") == 0 and d.get("data", {}).get("status") == "online" else 1)' "$temporary/api"
}

for ((attempt=1; attempt<=6; attempt++)); do
  if "$SYSTEMCTL" is-active --quiet "$UNIT" &&
    pid=$("$SYSTEMCTL" show --property=MainPID --value "$UNIT") &&
    [[ $pid =~ ^[1-9][0-9]*$ && -d /proc/$pid ]] &&
    http_checks "$local_site" && http_checks "$site"; then
    printf '首页、入口资源、API、数据库与 systemd 检查通过 %s\n' "$sha" || true
    exit 0
  fi
  printf '健康检查未通过（%s/6）\n' "$attempt" >&2
  if (( attempt < 6 )); then sleep 2; fi
done
exit 1

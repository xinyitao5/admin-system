#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

STARTED=$SECONDS
acquire_lock
recover_pending || fail '未完成的切换无法安全恢复'
previous=$(current_release) || fail '无法识别当前发布'
if [[ ${1:-} == --list && $# == 1 ]]; then
  printf '当前版本 %s\n' "$previous"
  while IFS= read -r sha; do
    if release_ready "$sha"; then printf '%s\n' "$sha"; fi
  done < <(tac "$STATE/successful" | awk '!seen[$0]++')
  exit 0
fi
(( $# <= 1 )) || fail '用法：rollback.sh [--list|SHA]'
target=${1:-}
if [[ -z $target ]]; then
  while IFS= read -r candidate; do
    if [[ $candidate != "$previous" ]] && release_ready "$candidate"; then
      target=$candidate
      break
    fi
  done < <(tac "$STATE/successful" | awk '!seen[$0]++')
fi
release_ready "$target" && grep -Fxq -- "$target" "$STATE/successful" ||
  fail '目标不是可用的成功版本'
[[ $target != "$previous" ]] || fail '目标已经在线'

phase=schema
trap '' PIPE
finish_rollback() {
  local code=$?
  trap - EXIT HUP INT TERM
  if (( code != 0 )); then
    set +e
    record rollback "$target" failed "$previous" "$phase"
    if ! recover_pending; then
      record recovery "$target" failed "$previous" manual_recovery_required
    fi
  fi
  exit "$code"
}
trap finish_rollback EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
rollback_schema_allowed "$target" || fail '现有数据库版本与回滚目标不符'
phase=activate
activate_release "$target" "$previous"
printf '%s\n' "$target" >> "$STATE/successful"
rm -f -- "$STATE/pending"
record rollback "$target" success "$previous" healthy

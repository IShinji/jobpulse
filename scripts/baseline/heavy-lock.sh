#!/bin/sh
# dev-baseline 两层测试锁：任何人（含主会话、每个 agent）跑全量测试 / 全量编译前都先拿锁，根治并发争抢导致的偶发失败。
#   第 1 层：每个项目一把锁（同项目多个 worktree 不同时跑全量）。
#   第 2 层：只有重任务（--heavy：编译、全量 nextest / gradle / xcodebuild、大量端口的网络测试）再占全局名额，
#            名额数 HEAVY_SLOTS（缺省 2）；轻测试（Python / shell 单测）不加 --heavy。
# 用法：heavy-lock.sh <项目名> [--heavy] -- <命令...>      命令的退出码原样带回；等锁时每 20 秒在 stderr 打一行。
# 环境变量：HEAVY_LOCK_DIR 锁目录（缺省 ~/.claude/state，与已有机器上的锁互通）；HEAVY_SLOTS 全局名额；HEAVY_STALE_MIN 陈旧分钟数（缺省 40）。
# 锁目录里记持有者 pid；pid 已不在、或目录超过 HEAVY_STALE_MIN 分钟视为陈旧，自动清掉。
# 退出码：命令的退出码；2 用法错误。
set -u
ST="${HEAVY_LOCK_DIR:-${HOME}/.claude/state}"
mkdir -p "${ST}" || { echo "heavy-lock: 建不了锁目录 ${ST}" >&2; exit 2; }
proj=${1:?用法：heavy-lock.sh <项目名> [--heavy] -- <命令...>}; shift
heavy=0
[ "${1:-}" = "--heavy" ] && { heavy=1; shift; }
[ "${1:-}" = "--" ] && shift
[ "$#" -gt 0 ] || { echo "heavy-lock: 缺命令" >&2; exit 2; }
slots=${HEAVY_SLOTS:-2}; stale_min=${HEAVY_STALE_MIN:-40}; poll=${HEAVY_POLL:-20}

stale() { # $1 目录：持有者 pid 不在、或超过陈旧时限 → 0
  pf="$1/pid"
  if [ -f "${pf}" ]; then kill -0 "$(cat "${pf}")" 2>/dev/null || return 0; fi
  [ -n "$(find "$1" -maxdepth 0 -mmin "+${stale_min}" 2>/dev/null)" ]
}
grab() { # $1 目录 → 拿到返回 0
  if mkdir "$1" 2>/dev/null; then echo "$$" > "$1/pid"; return 0; fi
  if stale "$1"; then rm -rf "$1"; mkdir "$1" 2>/dev/null && { echo "$$" > "$1/pid"; return 0; }; fi
  return 1
}

PL="${ST}/heavy.lock.${proj}"; SL=""
cleanup() { [ -n "${SL}" ] && rm -rf "${SL}"; rm -rf "${PL}"; }
trap cleanup EXIT INT TERM HUP
until grab "${PL}"; do echo "heavy-lock: 等项目锁 ${proj}" >&2; sleep "${poll}"; done
if [ "${heavy}" = 1 ]; then
  while :; do
    i=1
    while [ "${i}" -le "${slots}" ]; do
      if grab "${ST}/heavy.slot.${i}"; then SL="${ST}/heavy.slot.${i}"; break 2; fi
      i=$((i + 1))
    done
    echo "heavy-lock: 等全局重任务名额（共 ${slots} 个）" >&2; sleep "${poll}"
  done
fi
"$@"

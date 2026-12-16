#!/usr/bin/env bash
# dev-baseline 失败用例分诊：全量测试出现失败后，先看失败信息再决定要不要重跑，不无谓占用资源。
#   默认只单跑 1 次：全过 = 并发争抢，退出 0（汇报里如实写清单）；失败 = 真 bug，退出 1。
#   三档决策（每个用例各自判断）：
#     不重跑  失败信息是断言不符 / 值不对（AssertionError、expected/actual、diff）且不含环境特征 → 先读失败信息当真 bug 查，
#             重跑只会白占资源（本机若碰巧过了反而掩盖）；记为「待查」，计入失败。
#     跑 1 次  失败信息含环境特征（timeout、Address already in use、connection refused/reset、Too many open files、killed），
#             或没给失败信息 → 单跑一次确认。
#     不再跑  同一用例已在历史里记过 ≥2 次「争抢」（见 --history）→ 它自己就不稳，重跑没有信息量：判「改测试」，计入失败。
#   -n 可手动调大（只在怀疑某个用例时好时坏时用）；缺省 1。
# 用法：retest-failed.sh [-n 次数] [--history 文件] -- <参数1> [<参数2> ...]
#   每个参数是「只跑一个失败用例」的完整命令（sh -c 执行），可在后面用 '|||' 附上那次失败的信息摘要：
#   例：retest-failed.sh -- 'python3 -m unittest tests.x.T.test_a|||AssertionError: 3 != 4' 'cargo nextest run -E "test(b)"|||Address already in use'
#   --history 文件缺省 .retest-history（建议加进 .git/info/exclude）；每行一条「争抢」用例命令。
# 退出码：0 全是争抢；1 有真失败 / 待查 / 改测试；2 用法错误（没给命令也算 2，不空转放行）。
set -uo pipefail
n=1; hist=".retest-history"
while [ $# -gt 0 ]; do
  case "$1" in
    -n) n="${2:?-n 需要次数}"; shift 2 ;;
    --history) hist="${2:?--history 需要文件}"; shift 2 ;;
    --) shift; break ;;
    -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
    *) echo "未知参数: $1（命令要放在 -- 后面）" >&2; exit 2 ;;
  esac
done
[ "$#" -gt 0 ] || { echo "没有给失败用例命令（空转不放行）" >&2; exit 2; }
case "$n" in ''|*[!0-9]*|0) echo "次数必须是正整数" >&2; exit 2 ;; esac
ENV_RE='timed? ?out|timeout|Address already in use|EADDRINUSE|[Cc]onnection (refused|reset)|ECONNREFUSED|ECONNRESET|Too many open files|[Kk]illed|No space left|temporarily unavailable'
LOGIC_RE='AssertionError|assert(ion)? failed|expected|!=|mismatch|left:|right:|panicked at'
bad_total=0; flaky=0
for arg in "$@"; do
  cmd="${arg%%|||*}"; msg=""; case "$arg" in *'|||'*) msg="${arg#*|||}" ;; esac
  seen=0; [ -f "$hist" ] && seen=$(grep -cxF -- "$cmd" "$hist" || true)
  if [ "$seen" -ge 2 ]; then
    echo "改测试（已记 ${seen} 次争抢，它自己就不稳，不再重跑）：${cmd}"; bad_total=$((bad_total + 1)); continue
  fi
  if [ -n "$msg" ] && ! printf '%s' "$msg" | grep -Eq "$ENV_RE" && printf '%s' "$msg" | grep -Eq "$LOGIC_RE"; then
    echo "待查（失败信息是断言不符，不重跑，先读失败信息）：${cmd}"; bad_total=$((bad_total + 1)); continue
  fi
  bad=0; i=1
  while [ "$i" -le "$n" ]; do
    sh -c "$cmd" >/dev/null 2>&1 || bad=$((bad + 1))
    i=$((i + 1))
  done
  if [ "$bad" -gt 0 ]; then echo "真失败（${n} 次里 ${bad} 次失败）：${cmd}"; bad_total=$((bad_total + 1))
  else echo "争抢（单跑 ${n} 次全过）：${cmd}"; printf '%s\n' "$cmd" >> "$hist"; flaky=$((flaky + 1)); fi
done
echo "合计：需处理 ${bad_total}，争抢 ${flaky}"
[ "$bad_total" = 0 ]

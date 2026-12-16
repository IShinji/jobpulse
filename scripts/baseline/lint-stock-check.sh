#!/usr/bin/env bash
# dev-baseline: lint 存量棘轮——存量仓库接入严格 lint 时，在存量清零前代替「零违规」门禁。
# 规则（任一不满足即失败，退出码 1）：
#   1. 计数命令（各平台 lint 脚本的 count 模式）退出码必须为 0：count 模式在工具没跑完（编译失败、
#      无报告、输出不可解析）时以非零退出，这里据此报失败，而不是把 0 处违规当成通过（防假绿）。
#   2. --require 给出的正则必须出现在输出里（再加一道「工具确实跑了」的证据，如 'SwiftLint 违规总数'）。
#   3. 每条规则的当前数不超过登记数；登记文件里没有的规则（新规则）必须为 0。
#   4. 登记总数 > 0 而当前总数为 0：视为工具没跑（真清零时把登记文件清空即可）。
# 当前数少于登记数时只提示「请调低登记」，不失败。
#
# 用法：
#   lint-stock-check.sh --stock <登记文件> [--require <正则>]... -- <计数命令> [参数...]
#   例：scripts/baseline/lint-stock-check.sh --stock scripts/lint-stock/android.txt --require '== detekt:' -- android/scripts/lint-android.sh count
# 登记文件格式：每行「<数量> <规则名>」，# 开头为注释，行尾可带 # 注释。
# 计数输出中形如「<数量> <规则名>」的行都算规则计数（各平台 count 模式的输出格式）；同名规则累加。
set -euo pipefail

stock=""
requires=()
while [ $# -gt 0 ]; do
  case "$1" in
    --stock) stock="${2:?--stock 需要参数}"; shift 2 ;;
    --require) requires+=("${2:?--require 需要参数}"); shift 2 ;;
    --) shift; break ;;
    -h|--help) sed -n '2,17p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
  esac
done
[ -n "$stock" ] || { echo "需要 --stock <登记文件>" >&2; exit 2; }
[ -f "$stock" ] || { echo "登记文件不存在: $stock" >&2; exit 2; }
[ $# -gt 0 ] || { echo "需要在 -- 之后给出计数命令" >&2; exit 2; }

out="$(mktemp)"
trap 'rm -f "$out"' EXIT
rc=0
"$@" > "$out" 2>&1 || rc=$?
if [ "$rc" -ne 0 ]; then
  cat "$out"
  echo "计数命令退出码 ${rc}：工具没有完整运行（多为编译失败或无报告），不能据此判定存量" >&2
  exit 1
fi
if [ ${#requires[@]} -gt 0 ]; then
  for re in "${requires[@]}"; do
    if ! grep -qE -- "$re" "$out"; then
      cat "$out"
      echo "输出里没有「${re}」：工具没有输出计数，不能据此判定存量" >&2
      exit 1
    fi
  done
fi

awk -v stock_path="$stock" '
  function parse(line, arr,   f) {
    sub(/[ \t]*#.*$/, "", line)
    if (match(line, /^[ \t]*[0-9]+[ \t]+[A-Za-z][A-Za-z0-9_.:\/-]*[ \t]*$/)) {
      split(line, f, /[ \t]+/)
      if (f[1] == "") { arr[f[3]] += f[2] } else { arr[f[2]] += f[1] }
    }
  }
  FNR == NR { if ($0 !~ /^[ \t]*#/) parse($0, stock); next }
  { parse($0, now) }
  END {
    bad = 0; st = 0; nt = 0
    for (r in stock) st += stock[r]
    for (r in now) {
      nt += now[r]
      s = (r in stock) ? stock[r] : 0
      if (now[r] > s) {
        if (r in stock) printf "超出存量: %s 当前 %d > 登记 %d\n", r, now[r], s
        else printf "新规则: %s 当前 %d（登记里没有，必须为 0）\n", r, now[r]
        bad = 1
      }
    }
    for (r in stock) {
      n = (r in now) ? now[r] : 0
      if (n < stock[r]) printf "存量减少: %s %d -> %d（请调低 %s）\n", r, stock[r], n, stock_path
    }
    if (st > 0 && nt == 0) {
      printf "登记 %d 处而当前计数为 0：多为工具没跑或输出格式变了；真清零请清空 %s\n", st, stock_path
      bad = 1
    }
    if (bad) exit 1
    printf "lint 存量棘轮通过（当前 %d 处，登记 %d 处，无新增）\n", nt, st
  }
' "$stock" "$out" || { echo "--- 计数输出 ---"; cat "$out"; exit 1; }

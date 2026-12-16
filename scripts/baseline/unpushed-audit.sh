#!/usr/bin/env bash
# 未推送审计：本地领先远端的提交太多或太久，说明该推的没推（机器出问题就丢，评审也看不到）。
# 用法：bash unpushed-audit.sh [--base <ref>]（缺省：统计不在任何远端分支上的提交，推到集成分支即算已推） [--max-ahead 10] [--max-age-hours 4]
# 退出码：0 = 在阈值内；1 = 领先条数超限，或最老未推提交超龄；2 = 配置错误（基准不存在等）。
# 不做 git fetch（离线可跑）；调用方想要最新远端状态先自己 fetch。bash 3.2 兼容。
set -euo pipefail
base=""; max_ahead=10; max_hours=4
while [ $# -gt 0 ]; do
  case "$1" in
    --base) base="$2"; shift 2;;
    --max-ahead) max_ahead="$2"; shift 2;;
    --max-age-hours) max_hours="$2"; shift 2;;
    *) echo "未知参数: $1" >&2; exit 2;;
  esac
done
if [ -n "$base" ]; then
  git rev-parse --verify -q "$base" >/dev/null || { echo "基准不存在: $base" >&2; exit 2; }
  range=("$base"..HEAD); label="$base"
else
  git remote | grep -q . || { echo "没有配置远端" >&2; exit 2; }
  range=(HEAD --not --remotes); label="任何远端分支"
fi
ahead="$(git rev-list --count "${range[@]}")"
if [ "$ahead" -eq 0 ]; then echo "unpushed-audit: 与 ${label} 一致"; exit 0; fi
oldest="$(git log --reverse --format=%ct "${range[@]}" | head -1)"
age_h=$(( ( $(date +%s) - oldest ) / 3600 ))
rc=0
if [ "$ahead" -gt "$max_ahead" ]; then echo "未推送过多: 领先 ${label} ${ahead} 条（上限 ${max_ahead}）"; rc=1; fi
if [ "$age_h" -ge "$max_hours" ]; then echo "未推送过久: 最老的未推提交已 ${age_h} 小时（上限 ${max_hours}）"; rc=1; fi
if [ "$rc" -ne 0 ]; then
  echo "处理：把本地提交推到集成分支并开 PR（不直接推 main）；项目 AGENTS 里写明了「授权推集成分支」就直接推，不要只在汇报里写待决定。"
else
  echo "unpushed-audit: 领先 $ahead 条，最老 ${age_h} 小时，在阈值内"
fi
exit "$rc"

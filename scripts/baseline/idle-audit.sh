#!/usr/bin/env bash
# 空转审计：宣布「没有可执行任务 / 只剩需用户项」之前必须通过。
# 用法：bash idle-audit.sh [--ledger docs/planning/local-work-ledger.md] [--max-age-days 3] [--issues-json 文件]
# 台账每行（Markdown 表格）：| #编号 | doable / device-only / user | 剩余本地项或真机步骤 | 证据（file:line、命令或链接）| YYYY-MM-DD |
# 退出码：0 = 可以宣布空转；1 = 审计不完整（有未登记 / 过期 / 缺证据 / user 行缺分类的 Issue）；2 = 配置错误；3 = 还有 doable 项（不是空转，去做）；4 = 违规：同一 HEAD 且无 agent worktree 时连续第 2 次退出 3（状态文件 .git/idle-audit-streak，可用 IDLE_AUDIT_STATE 覆盖）。
# 依赖 jq；Issue 列表默认 gh issue list，--issues-json 供测试注入（格式同 gh --json number,labels）。bash 3.2 兼容。
set -euo pipefail
ledger="docs/planning/local-work-ledger.md"; max_age=3; issues_json=""; skip_labels="needs-user blocked"
while [ $# -gt 0 ]; do
  case "$1" in
    --ledger) ledger="$2"; shift 2;;
    --max-age-days) max_age="$2"; shift 2;;
    --issues-json) issues_json="$2"; shift 2;;
    *) echo "未知参数: $1" >&2; exit 2;;
  esac
done
command -v jq >/dev/null || { echo "缺少 jq" >&2; exit 2; }
[ -f "$ledger" ] || { echo "台账不存在: ${ledger}（空转前必须有逐 Issue 台账）" >&2; exit 2; }
if [ -n "$issues_json" ]; then json="$(cat "$issues_json")"
else json="$(gh issue list --state open --limit 500 --json number,labels)"; fi
open_nums="$(printf '%s\n' "$json" | jq -r --arg skip "$skip_labels" \
  '($skip|split(" ")) as $s | .[] | select([.labels[].name] | any(. as $l | $s | index($l)) | not) | .number')"
[ -n "$open_nums" ] || { echo "没有需要审计的 open Issue（全是 needs-user/blocked 或已关闭）"; }
today="$(date +%Y-%m-%d)"
to_days() { # YYYY-MM-DD -> 天数（BSD / GNU date 兼容）
  date -j -f %Y-%m-%d "$1" +%s 2>/dev/null || date -d "$1" +%s
}
today_s="$(to_days "$today")"
rc=0; doable=0
for n in $open_nums; do
  row="$(grep -E "^\| *#${n} *\|" "$ledger" | head -1 || true)"
  if [ -z "$row" ]; then echo "未审计: #$n 在台账里没有行"; rc=1; continue; fi
  kind="$(printf '%s' "$row" | awk -F'|' '{gsub(/ /,"",$3); print $3}')"
  what="$(printf '%s' "$row" | awk -F'|' '{gsub(/^ +| +$/,"",$4); print $4}')"
  ev="$(printf '%s' "$row" | awk -F'|' '{gsub(/^ +| +$/,"",$5); print $5}')"
  day="$(printf '%s' "$row" | awk -F'|' '{gsub(/ /,"",$6); print $6}')"
  case "$kind" in doable|device-only|user) ;; *) echo "类型非法: #$n「$kind」"; rc=1; continue;; esac
  [ -n "$what" ] || { echo "缺说明: #$n"; rc=1; }
  if [ "$kind" != "doable" ] && [ -z "$ev" ]; then echo "缺证据: #$n 声称 $kind 必须写出证据（具体哪一步只能真机 / 用户做、你读过的代码或命令）"; rc=1; fi
  if ! printf '%s' "$day" | grep -qE '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'; then echo "缺审计日期: #$n"; rc=1; continue; fi
  age=$(( (today_s - $(to_days "$day")) / 86400 ))
  if [ "$age" -gt "$max_age" ]; then echo "已过期: #$n 上次审计 ${day}（${age} 天前，上限 ${max_age}）"; rc=1; fi
  # 归类自检：非 doable 的行里若写着「未验证/未做/未测/未实现/待补」，说明把本地能做的事当成了限制，拆成 doable
  if [ "$kind" != "doable" ] && printf '%s' "$what" | grep -qE '未验证|未做|未测|未实现|待补|未演练'; then
    echo "归类可疑: #$n 标为 ${kind}，但说明里有「未验证/未做/未测/未实现/待补」——能本地做的拆成 doable 行（或新 Issue），${kind} 行只留真正做不了的那一步"; rc=1
  fi
  # 待用户决定只收四类（见 process/idle-audit.md）：说明里必须带分类标签；技术取舍 / 范围类用词报可疑
  if [ "$kind" = "user" ]; then
    if ! printf '%s' "$what" | grep -qE '【(凭据|付费|法律文本|推翻已定|用户素材)】'; then
      echo "待用户决定缺分类: #$n 标为 user，说明里要带【凭据】【付费】【法律文本】【推翻已定】【用户素材】之一，并写清「为什么我不能定」；技术取舍和功能范围自己定"; rc=1
    fi
    if printf '%s' "$what" | grep -qE '取舍|做不做|放哪|选哪|用哪个|是否做|范围'; then
      echo "归类可疑: #$n 标为 user，但说明里有「取舍/做不做/放哪/选哪/范围」——这类是自己定的事，定下来并在 Issue 写理由"; rc=1
    fi
  fi
  [ "$kind" = "doable" ] && { echo "可做: #$n $what"; doable=$((doable+1)); }
done
if [ "$rc" -ne 0 ]; then echo "空转审计不通过：先补审计，不得宣布空转" >&2; exit 1; fi
if [ "$doable" -gt 0 ]; then
  # 连续空转检测：同一个 HEAD、没有任何额外 worktree（没有 agent 在做事）、连续第 2 次仍退出 3 → 违规退出 4
  gd="$(git rev-parse --git-common-dir 2>/dev/null || true)"
  if [ -n "$gd" ]; then
    sf="${IDLE_AUDIT_STATE:-$gd/idle-audit-streak}"
    head_sha="$(git rev-parse HEAD 2>/dev/null || echo none)"; wt="$(git worktree list 2>/dev/null | wc -l | tr -d ' ')"
    prev_sha=""; prev_n=0
    [ -f "$sf" ] && { prev_sha="$(awk 'NR==1' "$sf")"; prev_n="$(awk 'NR==2' "$sf")"; }
    if [ "$prev_sha" = "$head_sha" ] && [ "$wt" -le 1 ]; then n=$((prev_n+1)); else n=1; fi
    printf '%s\n%s\n' "$head_sha" "$n" > "$sf"
    if [ "$n" -ge 2 ]; then
      echo "违规：idle-audit 已连续 ${n} 次退出 3，HEAD 没变、也没有 agent worktree 在做事——这是空转。立刻派出或亲自做一项「可做」，不得再回复「不派」；若真有不开的理由（同改一个文件 / 依赖未合入前置）先逐项写出并清掉本状态文件 ${sf}。" >&2; exit 4
    fi
  fi
fi
if [ "$doable" -gt 0 ]; then echo "还有 $doable 项可本地完成的工作：不是空转。本轮必须开工：从上面「可做」里取就绪项派 agent 或亲自做；不得以「没有独立任务 / 成本不低 / 待用户决定」收尾。唯一可不开的理由：与在跑 agent 同改一个文件，或依赖尚未合入的前置——回复里逐项写出文件或前置。" >&2; exit 3; fi
echo "空转审计通过：所有 open 且未标 needs-user/blocked 的 Issue 均已审计且无本地可做项"

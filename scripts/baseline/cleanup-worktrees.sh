#!/usr/bin/env bash
# 清理当前仓库已合并、干净的非主 worktree（基线约定放在 ../<项目>-wt/<名>/，也覆盖 .claude/worktrees/agent-* 等任何位置）。
# 默认干跑只列清单；--apply 才删除。在仓库任一 worktree 里运行均可，主 worktree 与当前所在 worktree 永不删除。
#
# 用法：scripts/baseline/cleanup-worktrees.sh [--apply] [--hours N]
#   --hours N  最近 N 小时（默认 2）内有文件修改的 worktree 跳过（可能有 agent 正在用）。环境变量 CLEANUP_WORKTREES_HOURS 同义。
#
# 判据（逐个非主 worktree）：
#   保留  有未提交改动（git status --porcelain 非空：改动、暂存、未跟踪；被 .gitignore 忽略的文件如 __pycache__ 不算），
#         或子模块有改动，或不满足下面任何一条「已合并」。
#   已合并（任一）：
#     a. HEAD 是 origin 默认分支（origin/HEAD，缺省 origin/main、origin/master）的祖先；
#     b. git cherry <默认分支> HEAD 没有 '+' 行（每个独有提交都有补丁等价的提交在默认分支上，如 cherry-pick / 单提交 squash）；
#     c. gh 可用（且未设 CLEANUP_WORKTREES_NO_GH=1）时，该分支的 PR 状态为 MERGED（多提交 squash 合并）。
#   删除  git worktree remove（含子模块且子模块全部干净时才加 --force），分支 git branch -d；
#         -d 拒绝时仅当判据 c 成立（PR 已 MERGED）才 git branch -D，否则保留分支并说明。
#   detached HEAD 的 worktree 只删目录，不涉及分支。
#   目录已不存在的 worktree：git worktree prune。
#   <主目录>-wt/ 下第一层的空目录（及空的 -wt 目录本身）：删除；不进入 worktree 内部。
# 退出码：0（有保留项也是 0，只是列出原因）；参数错误 2。
set -euo pipefail

apply=0
hours="${CLEANUP_WORKTREES_HOURS:-2}"
while [ $# -gt 0 ]; do
  case "$1" in
    --apply) apply=1; shift ;;
    --hours) hours="${2:?--hours 需要参数}"; shift 2 ;;
    -h|--help) sed -n '2,21p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
  esac
done
case "$hours" in ''|*[!0-9]*) echo "--hours 必须是非负整数: $hours" >&2; exit 2 ;; esac

git rev-parse --git-dir >/dev/null 2>&1 || { echo "不在 git 仓库里" >&2; exit 2; }
here="$(cd "$(git rev-parse --show-toplevel)" && pwd -P)"
main="$(git worktree list --porcelain | sed -n '1s/^worktree //p')"
main="$(cd "$main" 2>/dev/null && pwd -P || echo "$main")"

default_ref=""
if r="$(git symbolic-ref -q refs/remotes/origin/HEAD 2>/dev/null)"; then default_ref="$r"; fi
if [ -z "$default_ref" ]; then
  for c in refs/remotes/origin/main refs/remotes/origin/master; do
    git show-ref -q --verify "$c" && { default_ref="$c"; break; }
  done
fi
[ -n "$default_ref" ] || { echo "找不到 origin 默认分支（origin/HEAD、origin/main、origin/master），无法判断是否已合并" >&2; exit 2; }

use_gh=0
if [ "${CLEANUP_WORKTREES_NO_GH:-0}" != 1 ] && command -v gh >/dev/null 2>&1; then use_gh=1; fi
pr_merged() { # $1 分支名；gh 失败（无网络、非 GitHub 远端）一律当作未合并
  [ "$use_gh" -eq 1 ] || return 1
  local n
  n="$(gh pr list --head "$1" --state merged --json number --jq length 2>/dev/null || echo 0)"
  [ "${n:-0}" -gt 0 ] 2>/dev/null
}

say() { printf '%s\n' "$*"; }
removed=0; kept=0

wt_dirty() { # 输出原因；干净时无输出
  local d="$1" s
  s="$(git -C "$d" status --porcelain 2>/dev/null | head -3)"
  [ -n "$s" ] && { say "未提交改动：$(printf '%s' "$s" | tr '\n' ' ')"; return; }
  if [ -f "$d/.gitmodules" ]; then
    s="$(git -C "$d" submodule foreach --quiet --recursive 'git status --porcelain' 2>/dev/null | head -3)"
    [ -n "$s" ] && say "子模块有未提交改动"
  fi
  return 0
}

recent() { [ "$hours" -gt 0 ] && [ -n "$(find "$1" -mmin "-$((hours * 60))" -print 2>/dev/null | head -1)" ]; }

handle() { # $1 目录 $2 分支（refs/heads/x 或空）
  local d="$1" ref="$2" br="" why how="" ahead
  br="${ref#refs/heads/}"
  if [ ! -d "$d" ]; then
    if [ "$apply" -eq 1 ]; then say "已 prune（目录已不存在）: $d"; else say "待 prune（目录已不存在）: $d"; fi
    return
  fi
  if recent "$d"; then say "跳过（${hours} 小时内有修改，可能有 agent 在用）: $d"; kept=$((kept + 1)); return; fi
  why="$(wt_dirty "$d")"
  if [ -n "$why" ]; then say "保留 $d [$br]：$why"; kept=$((kept + 1)); return; fi
  if git merge-base --is-ancestor "$(git -C "$d" rev-parse HEAD)" "$default_ref" 2>/dev/null; then how="已进入 ${default_ref#refs/remotes/}"
  elif [ -z "$(git -C "$d" cherry "$default_ref" HEAD 2>/dev/null | grep '^+' || true)" ]; then how="独有提交均有补丁等价提交（cherry）"
  elif [ -n "$br" ] && pr_merged "$br"; then how="PR 已 MERGED"
  else
    ahead="$(git -C "$d" cherry "$default_ref" HEAD 2>/dev/null | grep -c '^+' || true)"
    say "保留 $d [$br]：有 ${ahead} 个未进入默认分支的独有提交（未推送或未合并）"; kept=$((kept + 1)); return
  fi
  if [ "$apply" -eq 0 ]; then say "可删除 $d [$br]：$how"; return; fi
  if [ -f "$d/.gitmodules" ]; then git worktree remove --force "$d"; else git worktree remove "$d"; fi
  removed=$((removed + 1))
  say "已删除 ${d}：$how"
  [ -n "$br" ] || return 0
  if git branch -d "$br" >/dev/null 2>&1; then say "  分支已删: $br"
  elif pr_merged "$br"; then git branch -D "$br" >/dev/null; say "  分支已强删（PR 已 MERGED，-d 因 squash 拒绝）: $br"
  else say "  分支保留: ${br}（git branch -d 拒绝且未查到 MERGED 的 PR；确认后手动 git branch -D）"; fi
}

cur="" curref=""
flush() {
  if [ -n "$cur" ]; then
    local c; c="$(cd "$cur" 2>/dev/null && pwd -P || echo "$cur")"
    if [ "$c" != "$main" ] && [ "$c" != "$here" ]; then handle "$cur" "$curref"; fi
  fi
  cur=""; curref=""
}
list="$(git worktree list --porcelain)"
while IFS= read -r line; do
  case "$line" in
    "worktree "*) flush; cur="${line#worktree }" ;;
    "branch "*) curref="${line#branch }" ;;
    "") flush ;;
  esac
done <<EOF
$list
EOF
flush
[ "$apply" -eq 1 ] && git worktree prune

wtroot="${main}-wt"
if [ -d "$wtroot" ]; then
  while IFS= read -r e; do
    [ -n "$e" ] || continue
    if [ "$apply" -eq 1 ]; then rmdir "$e" 2>/dev/null && say "已删除空目录: $e"; else say "空目录可删: $e"; fi
  done <<EOF
$(find "$wtroot" -mindepth 1 -maxdepth 1 -type d -empty 2>/dev/null)
EOF
  [ "$apply" -eq 1 ] && rmdir "$wtroot" 2>/dev/null && say "已删除空目录: $wtroot"
fi

if [ "$apply" -eq 1 ]; then say "完成：删除 ${removed} 个 worktree，保留 ${kept} 个"
else say "（干跑；加 --apply 删除。保留 ${kept} 个，原因见上）"; fi
exit 0

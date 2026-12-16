#!/usr/bin/env bash
# dev-baseline 部署来源守卫：要部署到线上 / 设备上的文件，必须与主分支（缺省 main）已提交的内容逐字节相同。
# 起因：某项目的路由器脚本有两个版本——线上在跑的是功能分支版（带缓存与提速），main 上是旧版；有人在 main 上改完直接推送，
#       会把线上的缓存与提速整个覆盖掉。规则：线上版本只能来自 main；功能分支先合并进 main，再部署。
#
# 用法：deploy-from-main-guard.sh [--root DIR] [--branch main] <文件>...        文件路径相对仓库根
#   退出码：0 全部一致；1 有文件与主分支不同（含工作区有未提交改动、当前在别的分支上改了它）；2 用法或环境错误
#   （没给文件、不是 git 仓库、主分支不存在、文件在主分支里不存在 —— 空转一律失败，不放行）。
# 在部署命令（install / push / scp）之前调用；CI 或 pre-push 里对「部署清单」里的每个文件调用一次。
# bash 3.2 兼容。
set -uo pipefail
root="."; branch="main"; files=()
while [ $# -gt 0 ]; do
  case "$1" in
    --root) root="${2:?--root 需要参数}"; shift 2 ;;
    --branch) branch="${2:?--branch 需要参数}"; shift 2 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    --) shift; while [ $# -gt 0 ]; do files+=("$1"); shift; done ;;
    -*) echo "未知参数: $1" >&2; exit 2 ;;
    *) files+=("$1"); shift ;;
  esac
done
[ "${#files[@]}" -gt 0 ] || { echo "没有给文件（空转不放行）" >&2; exit 2; }
git -C "$root" rev-parse --git-dir >/dev/null 2>&1 || { echo "不是 git 仓库: $root" >&2; exit 2; }
git -C "$root" rev-parse --verify -q "refs/heads/$branch" >/dev/null || { echo "主分支不存在: ${branch}" >&2; exit 2; }
rc=0
for f in "${files[@]}"; do
  if ! git -C "$root" cat-file -e "$branch:$f" 2>/dev/null; then
    echo "错误：${f} 在 ${branch} 里不存在" >&2; exit 2
  fi
  [ -f "$root/$f" ] || { echo "错误：工作区没有 ${f}" >&2; exit 2; }
  if ! git -C "$root" show "$branch:$f" | cmp -s - "$root/$f"; then
    cur="$(git -C "$root" rev-parse --abbrev-ref HEAD 2>/dev/null)"
    echo "拒绝部署：${f} 与 ${branch} 已提交的内容不同（当前分支 ${cur}）。线上版本只能来自 ${branch}：先把改动合并进 ${branch}，再从 ${branch} 部署。" >&2
    rc=1
  fi
done
[ "$rc" = 0 ] && echo "部署来源检查通过：${#files[@]} 个文件与 ${branch} 一致"
exit "$rc"

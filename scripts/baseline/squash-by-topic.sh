#!/usr/bin/env bash
# 按主题整理提交(不用 rebase):从基线切出新分支,按「提交信息 + 路径」分组逐组提交,最后校验树哈希与源分支相同。
# commit-shape-check.sh 报 FAIL 后用它自行整理,不要把「提交太多」留给用户去决定;只有推送 / 开 PR / 合并到远端才需要用户授权。
#
# 用法: tools/squash-by-topic.sh <仓库目录> <基线> <源分支> <新分支> <分组文件>
#   分组文件每行一组:  提交信息<TAB>路径1 路径2 ...   (路径是文件或目录,以空白分隔,路径里不能有空白;# 开头和空行忽略)
# 保证:
#   1. 工作区必须干净,新分支名不得已存在;源分支只读,留作备份。
#   2. 基线..源分支 改动的每个文件都必须被某一组的路径覆盖,否则列出遗漏并退出 1(不创建分支)。
#   3. 删除、新增、修改都按文件处理(删除用 git rm);不使用 git add -A / .。
#   4. 全部提交后校验 HEAD^{tree} == 源分支^{tree};不同则退出 1,新分支留着供检查。
#   5. 中间提交只保证内容分组,不保证单独能编译;终点与源分支内容完全一致,需再跑一遍项目的 verify-all。
# 退出码: 0 成功, 1 遗漏 / 树不一致, 2 用法错误(含工作区不干净、分支已存在)
set -u
[ $# -eq 5 ] || { echo "用法: squash-by-topic.sh <仓库目录> <基线> <源分支> <新分支> <分组文件>"; exit 2; }
D="$1"; BASE="$2"; SRC="$3"; NEW="$4"; SPEC="$5"
[ -e "$D/.git" ] || { echo "不是 git 仓库: $D"; exit 2; }
[ -f "$SPEC" ] || { echo "分组文件不存在: $SPEC"; exit 2; }
g() { git -C "$D" "$@"; }
g rev-parse --verify -q "$BASE^{commit}" >/dev/null || { echo "基线不存在: $BASE"; exit 2; }
g rev-parse --verify -q "$SRC^{commit}" >/dev/null || { echo "源分支不存在: $SRC"; exit 2; }
if g rev-parse --verify -q "refs/heads/$NEW" >/dev/null; then echo "新分支已存在: $NEW(换个名字,不覆盖)"; exit 2; fi
[ -z "$(g status --porcelain)" ] || { echo "工作区不干净,先提交或暂存"; exit 2; }

changed="$(g diff --no-renames --name-status "$BASE" "$SRC")"
[ -n "$changed" ] || { echo "基线与源分支内容相同,无需整理"; exit 2; }

# 覆盖检查:每个改动文件至少属于一组路径(路径等于文件,或是其目录前缀)。
covers() { # 文件 路径
  case "$1" in "$2"|"$2"/*) return 0 ;; esac; return 1
}
missing=""
while IFS="$(printf '\t')" read -r st file; do
  [ -n "$file" ] || continue
  hit=0
  while IFS= read -r line; do
    case "$line" in ''|'#'*) continue ;; esac
    paths="${line#*$(printf '\t')}"
    for p in $paths; do p="${p%/}"; if covers "$file" "$p"; then hit=1; break 2; fi; done
  done < "$SPEC"
  [ "$hit" = 1 ] || missing="$missing
  $st $file"
done <<EOF
$changed
EOF
if [ -n "$missing" ]; then echo "FAIL 这些改动文件没有被任何一组覆盖(未创建分支):$missing"; exit 1; fi

g switch -q -c "$NEW" "$BASE" || { echo "创建分支失败"; exit 2; }
n=0
while IFS= read -r line; do
  case "$line" in ''|'#'*) continue ;; esac
  msg="${line%%$(printf '\t')*}"
  paths="${line#*$(printf '\t')}"
  [ "$msg" != "$line" ] || { echo "分组行缺少 TAB 分隔: $line"; exit 2; }
  touched=0
  while IFS="$(printf '\t')" read -r st file; do
    [ -n "$file" ] || continue
    for p in $paths; do
      p="${p%/}"
      if covers "$file" "$p"; then
        if [ "$st" = D ]; then g rm -q --cached -- "$file" 2>/dev/null; rm -f "$D/$file"
        else g checkout "$SRC" -- "$file" || exit 2; fi
        touched=1; break
      fi
    done
  done <<EOF
$changed
EOF
  if [ "$touched" = 1 ] && ! g diff --cached --quiet; then
    g commit -q -m "$msg" || { echo "提交失败(可能是钩子拒绝): $msg"; exit 2; }
    n=$((n + 1)); echo "提交 $n: $msg"
  else
    echo "跳过空组: $msg"
  fi
done < "$SPEC"

a="$(g rev-parse 'HEAD^{tree}')"; b="$(g rev-parse "$SRC^{tree}")"
if [ "$a" = "$b" ]; then echo "OK   $n 个提交;HEAD^{tree} 与 $SRC 相同($a)"; exit 0; fi
echo "FAIL 树哈希不一致: 新分支 $a  源分支 $b(新分支 $NEW 留着供检查)"; exit 1

#!/usr/bin/env bash
# 提交整理检查(只读):推送 / 开 PR 前,一个需求的分支应是少量按主题分的提交,不是逐步修复历史。
# (2026-12-11 用户:只卡数量会逼出按路径机械分组的提交,所以改成「每个提交要成立」。)
# 用法: tools/commit-shape-check.sh <仓库目录> [基线分支]   (默认 origin/dev,没有则 origin/main)
#   检查当前检出的分支(HEAD)相对基线的提交。
# 规则: 1) 非合并提交 <= COMMIT_SHAPE_SOFT(默认 6);7..COMMIT_SHAPE_MAX 个要写理由:
#          COMMIT_SHAPE_REASON="理由"(非空即过,脚本打印 WARN;空则失败);> COMMIT_SHAPE_MAX(默认 12)硬失败
#       2) 不含合并提交  3) 无 fixup!/squash!/wip 开头的提交
#       4) fix 类提交占比 >50% 且总数 > MAX 时判定「审查修复历史没压缩」
#       5) 不允许「只有测试文件」的提交(路径含 test/ tests/ __tests__/ .test. .spec. _test.py test_*.py *_unit.py *_local_db.py);
#          确属独立的纯测试修复,提交信息里写 [tests-only-ok] 放行
#       6) 可选(默认关,慢): COMMIT_SHAPE_EACH=1 时每个提交在临时 worktree 里跑检查命令 COMMIT_SHAPE_EACH_CMD
#          (缺省: 有 package.json 用 npx tsc --noEmit -p . ;否则 python -m compileall -q src),node_modules 软链、用完删除
# 做法(不用 rebase): 新建 <分支>-squashed 从基线切出,按路径主题 git checkout <源分支> -- <路径> 分组提交,
#       最后校验两个分支 HEAD^{tree} 相同;原分支留作备份。需保留逐步历史的项目由其 AGENTS.md 写明例外。
# 退出码: 0 OK, 1 FAIL, 2 用法错误
set -u
D="${1:?用法: commit-shape-check.sh <仓库目录> [基线分支]}"
MAX="${COMMIT_SHAPE_MAX:-12}"
SOFT="${COMMIT_SHAPE_SOFT:-6}"
[ -e "$D/.git" ] || { echo "不是 git 仓库: $D"; exit 2; }
BASE="${2:-}"
if [ -z "$BASE" ]; then
  if git -C "$D" rev-parse --verify -q origin/dev >/dev/null; then BASE=origin/dev
  elif git -C "$D" rev-parse --verify -q origin/main >/dev/null; then BASE=origin/main
  else echo "找不到 origin/dev 或 origin/main,请传基线分支"; exit 2; fi
fi
git -C "$D" rev-parse --verify -q "$BASE" >/dev/null || { echo "基线不存在: $BASE"; exit 2; }
fail=0
total=$(git -C "$D" rev-list --no-merges --count "$BASE..HEAD")
merges=$(git -C "$D" rev-list --merges --count "$BASE..HEAD")
subjects=$(git -C "$D" log --no-merges --format=%s "$BASE..HEAD")
bad=$(printf '%s\n' "$subjects" | grep -ciE '^(fixup!|squash!|wip)' || true)
fixes=$(printf '%s\n' "$subjects" | grep -cE '^fix(\(|:|!)' || true)
echo "== [$D] HEAD 对 $BASE: 非合并提交 $total 个, 合并提交 $merges 个, fix 类 $fixes 个"
if [ "$total" -gt "$MAX" ]; then echo "FAIL 非合并提交 $total > $MAX(硬上限 COMMIT_SHAPE_MAX)"; fail=1
elif [ "$total" -gt "$SOFT" ]; then
  if [ -n "${COMMIT_SHAPE_REASON:-}" ]; then echo "WARN 非合并提交 $total > $SOFT(默认 6),理由: $COMMIT_SHAPE_REASON"
  else echo "FAIL 非合并提交 $total > $SOFT 且没有理由:设 COMMIT_SHAPE_REASON=\"为什么需要这么多提交\"(也可写进 PR 正文),或压缩到 $SOFT 个以内"; fail=1; fi
else echo "OK   非合并提交 $total <= $SOFT"; fi
if [ "$merges" = 0 ]; then echo "OK   无合并提交"
else echo "FAIL 含 $merges 个合并提交(压缩分支应基于最新基线、不含合并 dev 的合并提交)"; fail=1; fi
if [ "$bad" = 0 ]; then echo "OK   无 fixup!/squash!/wip 提交"
else echo "FAIL 有 $bad 个 fixup!/squash!/wip 开头的提交"; fail=1; fi
if [ "$total" -gt "$MAX" ] && [ $((fixes * 2)) -gt "$total" ]; then
  echo "FAIL fix 类提交 $fixes/$total 超过一半:审查修复历史没压缩"; fail=1
fi
# 规则 5: 只有测试文件的提交
TESTRE='(^|/)(test|tests|__tests__)/|\.test\.|\.spec\.|_test\.py$|(^|/)test_[^/]*\.py$|_unit\.py$|_local_db\.py$'
tonly=0
for c in $(git -C "$D" rev-list --no-merges "$BASE..HEAD"); do
  files=$(git -C "$D" diff-tree --no-commit-id --name-only -r --root "$c")
  [ -n "$files" ] || continue
  if [ -z "$(printf '%s\n' "$files" | grep -vE "$TESTRE")" ]; then
    subj=$(git -C "$D" log -1 --format=%s "$c")
    if git -C "$D" log -1 --format=%B "$c" | grep -qF '[tests-only-ok]'; then
      echo "OK   只有测试的提交 ${c:0:9} 带 [tests-only-ok],放行: $subj"
    else
      echo "FAIL 提交 ${c:0:9} 只改了测试文件: $subj(测试应跟随它验证的功能提交;确属独立的纯测试修复在提交信息里写 [tests-only-ok])"; fail=1; tonly=1
    fi
  fi
done
[ "$tonly" = 0 ] && echo "OK   没有未获放行的只有测试的提交"
# 规则 6: 每个提交单独过检查(默认关)
if [ "${COMMIT_SHAPE_EACH:-0}" = 1 ]; then
  CMD="${COMMIT_SHAPE_EACH_CMD:-}"
  if [ -z "$CMD" ]; then
    if [ -f "$D/package.json" ]; then CMD="npx tsc --noEmit -p ."; else CMD="python -m compileall -q src"; fi
  fi
  echo "== 逐提交检查(COMMIT_SHAPE_EACH=1,慢): $CMD"
  WT="$(mktemp -d)/wt"
  for c in $(git -C "$D" rev-list --reverse --no-merges "$BASE..HEAD"); do
    git -C "$D" worktree add -q --detach "$WT" "$c" >/dev/null 2>&1 || { echo "FAIL 无法建临时 worktree: ${c:0:9}"; fail=1; break; }
    [ -d "$D/node_modules" ] && ln -s "$D/node_modules" "$WT/node_modules"
    if (cd "$WT" && bash -c "$CMD" >/dev/null 2>&1); then echo "OK   ${c:0:9} 检查通过"
    else echo "FAIL ${c:0:9} 检查未过: $(git -C "$D" log -1 --format=%s "$c")"; fail=1; fi
    [ -L "$WT/node_modules" ] && rm "$WT/node_modules"
    git -C "$D" worktree remove --force "$WT" >/dev/null 2>&1
  done
  rmdir "$(dirname "$WT")" 2>/dev/null
fi
if [ "$fail" = 0 ]; then echo "== 结果:通过"; else echo "== 结果:FAIL。做法:新建 <分支>-squashed 从基线切出,按路径主题 git checkout <源分支> -- <路径> 分组提交,校验 HEAD^{tree} 相同(见项目 AGENTS.md「提交整理」;数量超 6 要 COMMIT_SHAPE_REASON)"; fi
exit $fail

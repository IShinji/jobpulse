#!/usr/bin/env bash
# dev-baseline: Web / TypeScript 静态检查入口：ESLint（--max-warnings 0）+ tsc --noEmit + 可选 Prettier。
#   check  (默认) 任一工具有问题即失败
#   fix            eslint --fix（+ prettier --write，若项目装了 prettier）
#   count          不失败，按规则打印 ESLint 违规计数（降序）
# 参数（环境变量）：WEB_DIR —— 前端包根目录，相对本脚本所在目录（默认 ..）；WEB_RUNNER —— 默认 bunx（前端统一用 bun 安装与运行，见 README「包管理器」）。
# check 模式还会拒绝非 bun 的锁文件（package-lock.json / pnpm-lock.yaml / yarn.lock）与缺失 bun.lock。
set -euo pipefail

mode="${1:-check}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$script_dir/${WEB_DIR:-..}"
runner="${WEB_RUNNER:-bunx}"
read -r -a run <<< "$runner"
has_prettier() { [ -x node_modules/.bin/prettier ]; }

case "$mode" in
  check)
    rc=0
    for lock in package-lock.json pnpm-lock.yaml yarn.lock; do
      if [ -f "$lock" ]; then echo "禁止的锁文件: ${lock}（前端统一用 bun，删掉它并 bun install 生成 bun.lock）" >&2; rc=1; fi
    done
    if [ -f package.json ] && [ ! -f bun.lock ] && [ ! -f bun.lockb ]; then echo "缺少 bun.lock（bun install 生成并提交）" >&2; rc=1; fi
    "${run[@]}" eslint . --max-warnings 0 || rc=1
    "${run[@]}" tsc --noEmit || rc=1
    if has_prettier; then "${run[@]}" prettier --check . || rc=1; fi
    exit $rc
    ;;
  fix)
    "${run[@]}" eslint . --fix || true
    if has_prettier; then "${run[@]}" prettier --write .; fi
    ;;
  count)
    out="$(mktemp)"
    trap 'rm -f "$out"' EXIT
    "${run[@]}" eslint . -f json -o "$out" || true
    python3 - "$out" <<'PY'
import collections, json, sys
c = collections.Counter()
for f in json.load(open(sys.argv[1])):
    for m in f.get("messages", []):
        c[m.get("ruleId") or "(parse)"] += 1
print(f"== ESLint: {sum(c.values())}")
for rule, n in c.most_common():
    print(f"{n:6d}  {rule}")
PY
    ;;
  *)
    echo "用法: $0 [check|fix|count]" >&2
    exit 2
    ;;
esac

#!/usr/bin/env bash
# 本地 CI：与 dev-baseline 门禁同口径。缺工具链明确打印「跳过」，不静默通过。
# 用法: bash scripts/verify-all.sh [--no-test]   （--no-test 只跑检查，不跑 pytest）
# 重测试请通过 heavy-lock 包一层：sh ~/.claude/state/heavy-lock.sh jobpulse -- bash scripts/verify-all.sh
set -uo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
run_tests=1
[ "${1:-}" = "--no-test" ] && run_tests=0

fails=()
skips=()
step() { printf '\n=== %s ===\n' "$1"; }
record() { # record <名称> <退出码>
  if [ "$2" -ne 0 ]; then fails+=("$1"); fi
}
have() { command -v "$1" > /dev/null 2>&1; }

step "baseline 副本校验 (sync.sh --check)"
bash scripts/baseline/sync.sh --check --target "$root"
record "sync --check" $?

step "压制守卫 (suppression-guard)"
bash scripts/baseline/suppression-guard.sh
record "suppression-guard" $?

# Python：目录 -> 是否有 pytest
py_dirs=(services/agent-py services/batch-spark services/ml-py services/simcore-cpp services/agent-temporal eval/retrieval)
if have uv; then
  for d in "${py_dirs[@]}"; do
    step "python lint: $d"
    PY_DIR="../../$d" bash scripts/baseline/lint-python.sh check
    record "lint-python $d" $?
  done
  # agent-py / batch-spark / simcore-cpp 已 extend 基线，上面的 check 即门禁（失败即失败）。
  # 存量（Issue #54）：scripts/import-jobwatch 的 INP001（目录名含连字符，不能加 __init__.py）；
  # ml-py 的 pyproject 仍是 select=E,F,I,B,UP 小集合，对照基线 select=ALL 还剩 8 条（S311、S603、PLR0915、NPY002，
  # 见 Issue #54 评论），只统计、不拦；清零后改 extend 基线并从这里移除。
  step "python 存量统计（不拦截，见 Issue #54）"
  PY_DIR="../../scripts/import-jobwatch" bash scripts/baseline/lint-python.sh count 2>&1 | tail -5 || true
  for d in services/ml-py; do
    echo "-- $d 对照基线 ruff.toml 的违规总数："
    uvx ruff@0.17.6 check --no-fix --config scripts/baseline/ruff.toml --statistics "$d" 2>&1 | grep -E "^Found|All checks" || true
  done
  if [ "$run_tests" = 1 ]; then
    for d in services/agent-py services/batch-spark services/ml-py services/simcore-cpp services/agent-temporal; do
      step "pytest: $d"
      (cd "$d" && uv run pytest -q)
      record "pytest $d" $?
    done
  fi
else
  skips+=("python（缺 uv）")
  echo "跳过：缺 uv"
fi

# Web：基线要求 bun；存量是 npm（package-lock.json），lint-web.sh 会因此失败，如实记录，不改包管理器
step "web lint (lint-web.sh)"
if have bun && [ -d services/web/node_modules ]; then
  WEB_DIR=. bash services/web/lint-web.sh check
  record "lint-web" $?
else
  skips+=("web（缺 bun 或未安装依赖 node_modules）")
  echo "跳过：缺 bun 或 services/web/node_modules 未安装（存量 package-lock.json 与基线的 bun 不符，见 Issue #54）"
fi

# Rust
step "rust lint (gateway-rs)"
if have cargo; then
  RUST_WORKSPACE_DIR=. bash services/gateway-rs/lint-rust.sh check
  record "lint-rust" $?
else
  skips+=("rust（缺 cargo）")
  echo "跳过：缺 cargo"
fi

printf '\n=== 汇总 ===\n'
for s in "${skips[@]+"${skips[@]}"}"; do echo "跳过: $s"; done
if [ "${#fails[@]}" -gt 0 ]; then
  for f in "${fails[@]}"; do echo "失败: $f"; done
  exit 1
fi
echo "verify-all 通过"

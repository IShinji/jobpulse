#!/usr/bin/env bash
# dev-baseline: Python 静态检查入口：Ruff 格式检查 + Ruff 静态分析（任何违规即失败，没有「仅警告」档）。
#   check  (默认) ruff format --check + ruff check
#   fix            机械修复：ruff check --fix + ruff format
#   count          不因违规失败，按规则打印违规计数（降序）与总数；ruff 没跑完 / 输出无法解析时退出码 3
# 用法: <放置目录>/lint-python.sh [check|fix|count]
# 参数（环境变量）：
#   PY_DIR      要检查的项目根，相对本脚本所在目录（默认 ..，即脚本放在 <项目>/scripts/baseline/ 时请设为 ../..）。
#   RUFF_CMD    ruff 命令（可含空格，如 "uvx ruff@0.17.6"）。默认 uvx ruff@<RUFF_VERSION_DEFAULT>，版本固定，升级走 Renovate / 基线版本。
# 配置：PY_DIR 下有 ruff.toml / .ruff.toml / pyproject.toml 时用项目自己的（它应 extend 基线副本）；否则回退到与本脚本同目录的 ruff.toml。
set -euo pipefail

RUFF_VERSION_DEFAULT="0.17.6"
mode="${1:-check}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$script_dir/${PY_DIR:-..}"

if [ -n "${RUFF_CMD:-}" ]; then
  read -r -a ruff <<< "$RUFF_CMD"
else
  ruff=(uvx "ruff@${RUFF_VERSION_DEFAULT}")
fi
cfg=()
if [ ! -f ruff.toml ] && [ ! -f .ruff.toml ] && [ ! -f pyproject.toml ]; then
  cfg=(--config "$script_dir/ruff.toml")
fi

case "$mode" in
  check)
    rc=0
    "${ruff[@]}" format ${cfg[@]+"${cfg[@]}"} --check . || rc=1
    "${ruff[@]}" check ${cfg[@]+"${cfg[@]}"} --no-fix . || rc=1
    exit $rc
    ;;
  fix)
    "${ruff[@]}" check ${cfg[@]+"${cfg[@]}"} --fix . || true
    "${ruff[@]}" format ${cfg[@]+"${cfg[@]}"} .
    ;;
  count)
    # ruff check 有违规时退出码为 1，属于正常；其他退出码（2 = 配置 / 内部错误）说明没有完整运行。
    out="$(mktemp)"
    trap 'rm -f "$out"' EXIT
    rc=0
    "${ruff[@]}" check ${cfg[@]+"${cfg[@]}"} --no-fix --output-format json . > "$out" || rc=$?
    if [ "$rc" -gt 1 ]; then
      echo "ruff 退出码 ${rc}：没有完整运行（多为配置错误），不输出计数" >&2
      exit 3
    fi
    python3 - "$out" <<'PY2' || exit 3
import collections
import json
import sys

try:
    with open(sys.argv[1], encoding="utf-8") as fh:
        items = json.load(fh)
except ValueError as exc:
    print(f"ruff 输出不是合法 JSON：{exc}", file=sys.stderr)
    sys.exit(1)
counts = collections.Counter(item.get("code") or "ruff::syntax-error" for item in items)
for rule, n in counts.most_common():
    print(f"{n:6d}  {rule}")
print(f"ruff 违规总数: {sum(counts.values())}")
PY2
    ;;
  *)
    echo "用法: $0 [check|fix|count]" >&2
    exit 2
    ;;
esac

#!/usr/bin/env bash
# dev-baseline: Rust 静态检查入口：rustfmt（格式）+ clippy（-D warnings，警告即失败）。
#   check  (默认) cargo fmt --check + cargo clippy --all-targets --all-features -- -D warnings
#   fix            机械修复：cargo fmt + cargo clippy --fix（只改 clippy 能安全修的部分）
#   count          不因违规失败，按 lint 名打印 clippy 违规计数（降序）与总数；clippy 没跑完时退出码 3
# 用法: <放置目录>/lint-rust.sh [check|fix|count]
# 参数（环境变量）：RUST_WORKSPACE_DIR —— Cargo 工作区根，相对本脚本所在目录（默认 ..，即脚本放在 <工作区>/scripts/）。
# 工具链版本由 rust-toolchain.toml 锁定；clippy 规则来自 clippy.toml 与 Cargo.toml 的 [lints]（见 README.md）。
set -euo pipefail

mode="${1:-check}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$script_dir/${RUST_WORKSPACE_DIR:-..}"

case "$mode" in
  check)
    rc=0
    cargo fmt --all -- --check || rc=1
    cargo clippy --workspace --all-targets --all-features -- -D warnings || rc=1
    exit $rc
    ;;
  fix)
    cargo fmt --all
    cargo clippy --workspace --all-targets --all-features --fix --allow-dirty --allow-staged
    cargo fmt --all
    ;;
  count)
    # 用 JSON 消息取 lint 名：short 格式只在每条 lint 第一次出现时附带 #[warn(...)] 说明，逐条解析不出名字。
    # clippy 本身没跑完（编译失败等）时打印计数后以退出码 3 结束，供存量棘轮判定为失败而不是 0 处违规。
    out="$(mktemp)"
    trap 'rm -f "$out"' EXIT
    rc=0
    cargo clippy --workspace --all-targets --all-features --message-format=json > "$out" || rc=$?
    python3 - "$out" <<'PY2'
import collections
import json
import sys

counts = collections.Counter()
errors = 0
seen = set()  # --all-targets 下同一文件会被 bin 与 test 各编译一次，按位置去重
for line in open(sys.argv[1], encoding="utf-8"):
    try:
        msg = json.loads(line)
    except ValueError:
        continue
    if msg.get("reason") != "compiler-message":
        continue
    m = msg.get("message") or {}
    level = m.get("level")
    if level not in ("warning", "error"):
        continue
    code = (m.get("code") or {}).get("code")
    if not code:
        # 汇总行（"N warnings emitted"）没有 code；无 code 的 error 记为编译错误
        if level == "error" and not m.get("message", "").startswith("aborting due to"):
            errors += 1
        continue
    span = next((x for x in m.get("spans") or [] if x.get("is_primary")), {})
    key = (code, span.get("file_name"), span.get("line_start"), span.get("column_start"))
    if key in seen:
        continue
    seen.add(key)
    if code[:1] == "E" and code[1:].isdigit():
        code = "rustc::" + code  # 编译错误码（E0425 等）
    counts[code] += 1
for rule, n in counts.most_common():
    print(f"{n:6d}  {rule}")
if errors:
    print(f"{errors:6d}  rustc::error")
print(f"clippy 违规总数: {sum(counts.values()) + errors}")
PY2
    if [ "$rc" -ne 0 ]; then
      echo "cargo clippy 退出码 ${rc}：没有完整运行（多为编译失败），上面的计数不完整" >&2
      exit 3
    fi
    ;;
  *)
    echo "用法: $0 [check|fix|count]" >&2
    exit 2
    ;;
esac

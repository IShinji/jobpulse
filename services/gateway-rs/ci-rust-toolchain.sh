#!/usr/bin/env bash
# dev-baseline: CI 安装 rust-toolchain.toml 钉住的 Rust 工具链（含 rustfmt / clippy），可附加交叉编译 target。
#   <放置目录>/ci-rust-toolchain.sh [target...]
# 为什么不用 dtolnay/rust-toolchain@stable 之类「装 stable」的步骤：工作区里的 rust-toolchain.toml 会覆盖默认工具链，
#   装在 stable 上的组件 / target 对钉住的版本无效，lint 与格式结果也会随 stable 漂移。
# RUSTUP_TOOLCHAIN 环境变量优先级高于 rust-toolchain.toml（runner 镜像或上游步骤可能设置它），这里先 unset；
#   后续步骤若仍带着它，同样会绕过钉住的版本，workflow 里不要设置它。
# 读取与本脚本同目录的 rust-toolchain.toml（sync 时两者落在同一目录）。
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
toml="$script_dir/rust-toolchain.toml"
[ -f "$toml" ] || { echo "找不到 $toml" >&2; exit 1; }
channel="$(sed -nE 's/^channel *= *"([^"]+)".*/\1/p' "$toml")"
[ -n "$channel" ] || { echo "rust-toolchain.toml 里没有 channel" >&2; exit 1; }
unset RUSTUP_TOOLCHAIN
rustup toolchain install "$channel" --profile minimal --component rustfmt --component clippy
if [ "$#" -gt 0 ]; then rustup target add --toolchain "$channel" "$@"; fi
cd "$script_dir"
rustup show active-toolchain

#!/usr/bin/env bash
# dev-baseline 压制守卫：人写的代码里禁止 lint / 分析器的 baseline 与压制，违规只能改代码。
#
# 用法：
#   suppression-guard.sh [--root DIR] [--since REF] [--max-allowed N] [--exclude PREFIX]...
#     --root DIR        要扫描的仓库根（默认当前目录）
#     --since REF       只看相对 REF 新增的行与新增的文件（存量仓库渐进接入用；CI 推荐对 PR 的 base 用）
#     --max-allowed N   带理由白名单注释的总数上限（默认 3；超过即失败）
#     --exclude PREFIX  额外排除的路径前缀（只用于第三方 vendored 代码目录，如 vendor/；不得用来排除自己写的代码）
#   退出码：0 通过；1 有违规；2 用法错误。
#
# 规则（按文件类型）：
#   Swift        swiftlint:disable、swift-format-ignore
#   Kotlin       @Suppress / @SuppressLint / @file:Suppress、detekt: 注释、ktlint-disable
#   Gradle       *.kts / *.gradle 里的 baseline 配置（detekt baseline、lint baseline）
#   Android XML  tools:ignore
#   C#           #pragma warning disable、SuppressMessage、GlobalSuppressions.cs 文件
#   MSBuild      *.csproj / *.props / *.targets 里的 NoWarn、WarningsNotAsErrors（XML 注释不算）
#   Rust         #[allow(...)]、#![allow(...)]、#[expect(...)]、cfg_attr(..., allow(...))；Cargo.toml 里 = "allow"
#   JS / TS      eslint-disable（含 -next-line / -line）、@ts-ignore、@ts-nocheck、@ts-expect-error
#   Python       # noqa、# ruff: noqa、# type: ignore、# pyright: / # mypy: / # pylint: / # flake8: 指令、# fmt: off|skip、# isort: skip
#   Ruff 配置    ruff.toml / .ruff.toml（pyproject.toml 只看 [tool.ruff*] 段）里的 ignore、extend-ignore、per-file-ignores、
#                extend-per-file-ignores、exclude、extend-exclude、force-exclude（含 dev-baseline-managed 标记的基线副本除外）
#   SwiftLint    .swiftlint.yml 里的 baseline: 键
#   baseline 文件  lint-baseline.xml、detekt-baseline.xml、baseline.xml、*.swiftlint-baseline.json、
#                 .eslint-baseline*、clippy-baseline*：文件存在即违规（不接受白名单）
#
# 类别豁免（不是逐文件白名单）：生成代码与构建产物 —— 路径含 /gen/ /Gen/ /generated/ /build/ /obj/ /bin/
#   /.build/ /target/ /dist/ /node_modules/ /DerivedData/ /Pods/ /.gradle/ /.venv/ /venv/ /site-packages/ /__pycache__/，或文件名为 *.pb.swift *.connect.swift
#   *.g.cs *.g.i.cs *.Designer.cs *_pb.ts *_pb.js *_connect.ts。
#
# 白名单（极少数、带理由）：在违规行本行或紧邻上一行写
#     baseline-allow(#<Issue 编号>): <理由，至少 8 个非空白字符>
#   例：// baseline-allow(#123): 上游 SDK 的回调签名固定，无法去掉未用参数
#   要求：必须有 Issue 编号（以便追踪何时去掉），理由写清为什么改不了代码；全仓总数受 --max-allowed 限制。
#   格式不完整（缺编号或理由太短）的标记不算白名单，原违规照报。baseline 文件不接受白名单。
set -euo pipefail

root="."
since=""
max_allowed=3
excludes=""

while [ $# -gt 0 ]; do
  case "$1" in
    --root) root="${2:?--root 需要参数}"; shift 2 ;;
    --since) since="${2:?--since 需要参数}"; shift 2 ;;
    --max-allowed) max_allowed="${2:?--max-allowed 需要参数}"; shift 2 ;;
    --exclude) excludes="$excludes ${2:?--exclude 需要参数}"; shift 2 ;;
    -h|--help) sed -n '2,35p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
  esac
done
case "$max_allowed" in ''|*[!0-9]*) echo "--max-allowed 必须是非负整数" >&2; exit 2 ;; esac

cd "$root"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

is_exempt() {
  local p="/$1" base
  base="${1##*/}"
  case "$p" in
    */gen/*|*/Gen/*|*/generated/*|*/build/*|*/obj/*|*/bin/*|*/.build/*|*/target/*|*/dist/*|*/node_modules/*|*/DerivedData/*|*/Pods/*|*/.gradle/*|*/.git/*|*/.venv/*|*/venv/*|*/site-packages/*|*/__pycache__/*|*/.ruff_cache/*) return 0 ;;
  esac
  case "$base" in
    *.pb.swift|*.connect.swift|*.g.cs|*.g.i.cs|*.Designer.cs|*_pb.ts|*_pb.js|*_connect.ts) return 0 ;;
  esac
  local ex
  for ex in $excludes; do
    case "$1" in "$ex"*) return 0 ;; esac
  done
  return 1
}

# 输出：文件类型（空 = 不扫描）
kind_of() {
  local base="${1##*/}"
  case "$base" in
    lint-baseline.xml|detekt-baseline.xml|baseline.xml|*.swiftlint-baseline.json|swiftlint-baseline.json|.eslint-baseline*|clippy-baseline*) echo baselinefile; return ;;
    .swiftlint.yml|.swiftlint.yaml) echo swiftlintcfg; return ;;
    Cargo.toml) echo cargo; return ;;
    ruff.toml|.ruff.toml) echo ruffcfg; return ;;
    pyproject.toml) echo pyproject; return ;;
  esac
  case "$base" in
    *.swift) echo swift ;;
    *.kts|*.gradle) echo gradle ;;
    *.kt) echo kotlin ;;
    *.xml) case "/$1" in */res/*|*/AndroidManifest.xml) echo androidxml ;; *) echo "" ;; esac ;;
    *.cs) echo csharp ;;
    *.csproj|*.props|*.targets) echo msbuild ;;
    *.rs) echo rust ;;
    *.py|*.pyi) echo python ;;
    *.ts|*.tsx|*.js|*.jsx|*.mjs|*.cjs|*.mts|*.cts|*.vue|*.svelte) echo js ;;
    *) echo "" ;;
  esac
}

# 文件列表：git 仓库用 git ls-files（含未跟踪但未忽略的），否则 find
list_files() {
  if [ -n "$since" ]; then
    git diff --name-only --diff-filter=AMR "$since" -- . 2>/dev/null
    git ls-files --others --exclude-standard
  elif git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git ls-files --cached --others --exclude-standard
  else
    find . -type f | sed 's#^\./##'
  fi
}

# --since 时：输出某文件新增行号（每行一个）；新文件 / 未跟踪文件输出 ALL
added_lines() {
  if ! git cat-file -e "${since}:$1" 2>/dev/null; then
    echo ALL
    return
  fi
  git diff -U0 "$since" -- "$1" | awk '
    /^@@/ {
      s = $3; sub(/^\+/, "", s); n = split(s, a, ","); start = a[1] + 0; cnt = (n > 1) ? a[2] + 0 : 1
      for (i = 0; i < cnt; i++) print start + i
    }'
}

viol="$work/violations"
allowed="$work/allowed"
: > "$viol"
: > "$allowed"

scan_file() {
  local f="$1" kind="$2" lines_file="$3"
  awk -v kind="$kind" -v file="$f" -v linesfile="$lines_file" -v viol="$viol" -v allowed="$allowed" '
    BEGIN {
      only = 0
      if (linesfile != "") {
        while ((getline l < linesfile) > 0) { if (l == "ALL") { only = 0; break } want[l] = 1; only = 1 }
      }
      n = 0
      if (kind == "swift") { r[++n] = "swiftlint:disable"; m[n] = "swiftlint:disable"; r[++n] = "swift-format-ignore"; m[n] = "swift-format-ignore" }
      if (kind == "kotlin" || kind == "gradle") {
        r[++n] = "@(file:)?Suppress"; m[n] = "@Suppress / @SuppressLint / @file:Suppress"
        r[++n] = "(^|[^A-Za-z0-9_])detekt:"; m[n] = "detekt: 注释压制"
        r[++n] = "ktlint-disable"; m[n] = "ktlint-disable"
      }
      if (kind == "gradle") {
        r[++n] = "(^|[^A-Za-z0-9_])baseline[ \t]*(=|\\.set[ \t]*\\(|\\()"; m[n] = "Gradle 里的 lint / detekt baseline 配置"
        r[++n] = "baselineFile"; m[n] = "Gradle 里的 baselineFile"
      }
      if (kind == "androidxml") { r[++n] = "tools:ignore"; m[n] = "tools:ignore" }
      if (kind == "csharp") {
        r[++n] = "#[ \t]*pragma[ \t]+warning[ \t]+disable"; m[n] = "#pragma warning disable"
        r[++n] = "SuppressMessage"; m[n] = "SuppressMessage"
      }
      if (kind == "msbuild") {
        r[++n] = "(^|[^A-Za-z0-9_])NoWarn([^A-Za-z0-9_]|$)"; m[n] = "NoWarn"
        r[++n] = "WarningsNotAsErrors"; m[n] = "WarningsNotAsErrors"
      }
      if (kind == "rust") {
        r[++n] = "#!?\\[[ \t]*(allow|expect)[ \t]*\\("; m[n] = "#[allow] / #![allow] / #[expect]"
        r[++n] = "cfg_attr[ \t]*\\(.*(allow|expect)[ \t]*\\("; m[n] = "cfg_attr(..., allow)"
      }
      if (kind == "cargo") { r[++n] = "=[ \t]*\"allow\"|level[ \t]*=[ \t]*\"allow\""; m[n] = "Cargo.toml [lints] 设为 allow" }
      if (kind == "js") {
        r[++n] = "eslint-disable"; m[n] = "eslint-disable"
        r[++n] = "@ts-(ignore|nocheck|expect-error)"; m[n] = "@ts-ignore / @ts-nocheck / @ts-expect-error"
      }
      if (kind == "python") {
        r[++n] = "#[ \t]*(ruff:[ \t]*)?noqa([^A-Za-z0-9_-]|$)"; m[n] = "# noqa / # ruff: noqa"
        r[++n] = "#[ \t]*type:[ \t]*ignore"; m[n] = "# type: ignore"
        r[++n] = "#[ \t]*(pyright|mypy|pylint|flake8|pytype|pyre-ignore|pyre-fixme)[ \t]*:"; m[n] = "类型检查器 / linter 的注释指令"
        r[++n] = "#[ \t]*(fmt|yapf|isort):[ \t]*(off|skip|disable)"; m[n] = "# fmt: off|skip / # isort: skip"
      }
      if (kind == "ruffcfg" || kind == "pyproject") {
        r[++n] = "per-file-ignores"; m[n] = "Ruff per-file-ignores"
        r[++n] = "^[ \t]*(extend-|force-)?(ignore|exclude)[ \t]*="; m[n] = "Ruff ignore / exclude 配置"
      }
      insec = (kind == "ruffcfg")
      if (kind == "swiftlintcfg") { r[++n] = "^[ \t]*baseline[ \t]*:"; m[n] = "SwiftLint baseline:" }
      inxml = 0
      prevallow = 0
    }
    function is_allow(s) {
      return match(s, /baseline-allow\(#[0-9]+\):[ \t]*/) && length(substr(s, RSTART + RLENGTH)) > 0 && reason_ok(substr(s, RSTART + RLENGTH))
    }
    function reason_ok(t,  u) { u = t; gsub(/[ \t\r]|-->|\*\//, "", u); return length(u) >= 8 }
    {
      line = $0
      raw = $0
      # XML 类：去掉注释内容（保留行号），注释里解释「为什么不用 NoWarn」不算违规
      if (kind == "msbuild" || kind == "androidxml") {
        out = ""
        while (length(line) > 0) {
          if (inxml) {
            p = index(line, "-->"); if (p == 0) { line = ""; break }
            line = substr(line, p + 3); inxml = 0
          } else {
            p = index(line, "<!--"); if (p == 0) { out = out line; line = ""; break }
            out = out substr(line, 1, p - 1); line = substr(line, p + 4); inxml = 1
          }
        }
        line = out
      }
      thisallow = is_allow(raw)
      if (kind == "pyproject" && line ~ /^[ \t]*\[/) insec = (line ~ /^[ \t]*\[+tool\.ruff/)
      if ((!only || (FNR in want)) && (kind != "pyproject" || insec)) {
        for (i = 1; i <= n; i++) {
          if (line ~ r[i]) {
            if (thisallow || prevallow) print file ":" FNR ": " m[i] >> allowed
            else print file ":" FNR ": " m[i] >> viol
          }
        }
      }
      # 白名单标记独占一行时作用于下一行
      prevallow = thisallow
    }
  ' "$f"
}

list_files | sort -u > "$work/files"
while IFS= read -r f; do
  [ -n "$f" ] || continue
  [ -f "$f" ] || continue
  if is_exempt "$f"; then continue; fi
  kind="$(kind_of "$f")"
  [ -n "$kind" ] || continue
  # 基线同步的 ruff.toml 自带理由化的 ignore，由 sync.sh --check 校验未被改动，守卫不再扫
  if [ "$kind" = ruffcfg ] && grep -q 'dev-baseline-managed' "$f"; then continue; fi
  if [ "$kind" = baselinefile ]; then
    echo "$f:1: baseline 文件（不接受白名单，删掉并修复违规）" >> "$viol"
    continue
  fi
  lines_file=""
  if [ -n "$since" ]; then
    lines_file="$work/lines"
    added_lines "$f" > "$lines_file"
    [ -s "$lines_file" ] || continue
  fi
  scan_file "$f" "$kind" "$lines_file"
done < "$work/files"

n_viol="$(wc -l < "$viol" | tr -d ' ')"
n_allow="$(wc -l < "$allowed" | tr -d ' ')"
rc=0
if [ "$n_allow" -gt 0 ]; then
  echo "白名单压制 ${n_allow} 处（上限 ${max_allowed}）："
  sed 's/^/  - /' "$allowed"
  if [ "$n_allow" -gt "$max_allowed" ]; then
    echo "suppression guard failed: 白名单压制 ${n_allow} 处，超过上限 ${max_allowed}" >&2
    rc=1
  fi
fi
if [ "$n_viol" -gt 0 ]; then
  echo "suppression guard failed: ${n_viol} 处 lint / 分析器压制或 baseline" >&2
  echo "（生成码与构建产物已按类别豁免；请直接修复违规代码，不要压制）" >&2
  sed 's/^/  - /' "$viol" >&2
  rc=1
fi
if [ "$rc" -eq 0 ]; then
  echo "suppression guard passed: 无未授权的 lint 压制或 baseline。"
fi
exit $rc

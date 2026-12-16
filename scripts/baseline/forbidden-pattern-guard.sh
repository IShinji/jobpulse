#!/usr/bin/env bash
# dev-baseline: 禁用写法守卫——把「出现过的缺陷类别」变成项目自己的机械规则（事故必配守卫，见 CHECKLIST 第 9 节）。
# 读项目的配置文件（默认 scripts/guards/forbidden-patterns.conf），对每条规则扫描匹配的文件，
# 出现「禁止的正则」且文件不在白名单内即失败（退出码 1），输出「文件:行号: 内容」与规则的提示。
#
# 配置格式（行式；# 开头为注释；键值用 = 分隔，值首尾空白去掉）：
#   [规则名称]
#   glob    = apple/**/*.swift        # 扫描的文件，可写多行；* 可跨目录（case 通配，** 等同 *；「**/」也可匹配零层目录）
#   exclude = **/Tests/**             # 可选，可多行：从扫描范围里排除
#   pattern = as\? Wrapped            # 禁止的正则（grep -E 语法），一条规则一个
#   allow   = path/to/unwrap.swift    # 可选，可多行：允许出现的文件（精确路径或通配）
#   message = 为什么不行、应该用什么    # 违规时的提示
#
# 防「守卫空转」与「白名单变旧」：
#   - 配置缺失、0 条规则、规则缺 glob / pattern / message、正则非法：配置错误（退出码 2）。
#   - 某条规则的 glob 一个文件都没匹配到：失败（退出码 1，多半是路径改了、规则已不起作用）。
#   - allow 里写了、但没有任何命中（文件不存在或已不含该写法）：打印警告到 stderr，不失败；清理即可。
# 扫描文件列表：在 git 仓库里用 git ls-files（含未跟踪、不含 .gitignore 的），否则 find。
#
# 用法：forbidden-pattern-guard.sh [--config <文件>] [--root <目录>]
set -uo pipefail

config="scripts/guards/forbidden-patterns.conf"
root="."
while [ $# -gt 0 ]; do
  case "$1" in
    --config) config="${2:?--config 需要参数}"; shift 2 ;;
    --root) root="${2:?--root 需要参数}"; shift 2 ;;
    -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
  esac
done
cd "$root" || { echo "目录不存在: $root" >&2; exit 2; }
if [ ! -f "$config" ]; then
  echo "配置缺失: ${config}（没有配置的禁用写法守卫等于空转，请创建并至少写一条规则）" >&2
  exit 2
fi

filelist="$(mktemp)"
trap 'rm -f "$filelist"' EXIT
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git ls-files -co --exclude-standard > "$filelist"
else
  find . -type f ! -path './.git/*' | sed 's#^\./##' > "$filelist"
fi

violations=0
cfgerr=0
nrules=0
warns=0

name=""; pattern=""; message=""; rule_line=0
globs=(); excludes=(); allows=()

cfg_error() { echo "配置错误 ${config}:$1: $2" >&2; cfgerr=1; }

glob_match() { # $1=文件 $2=通配；「**/」也可匹配零层目录
  local f="$1" g="$2" g0
  g0="${g//\*\*\//}"
  # shellcheck disable=SC2254
  case "$f" in $g|$g0) return 0 ;; esac
  return 1
}
matches_any() { # $1=文件 其余=通配
  local f="$1" g
  shift
  for g in "$@"; do
    glob_match "$f" "$g" && return 0
  done
  return 1
}

finish_rule() {
  [ -n "$name" ] || return 0
  nrules=$((nrules + 1))
  local bad=0
  [ "${#globs[@]}" -gt 0 ] || { cfg_error "$rule_line" "规则「${name}」缺 glob"; bad=1; }
  [ -n "$pattern" ] || { cfg_error "$rule_line" "规则「${name}」缺 pattern"; bad=1; }
  [ -n "$message" ] || { cfg_error "$rule_line" "规则「${name}」缺 message（要写为什么不行、该用什么）"; bad=1; }
  if [ -n "$pattern" ]; then
    local prc=0
    printf 'x\n' | grep -E -e "$pattern" >/dev/null 2>&1 || prc=$?
    if [ "$prc" -eq 2 ]; then cfg_error "$rule_line" "规则「${name}」的 pattern 不是合法的 grep -E 正则: $pattern"; bad=1; fi
  fi
  if [ "$bad" -eq 0 ]; then
    local scanned=0 f hits i hit_in_allowed used=()
    i=0
    while [ "$i" -lt "${#allows[@]}" ]; do used[$i]=0; i=$((i + 1)); done
    while IFS= read -r f; do
      matches_any "$f" "${globs[@]}" || continue
      if [ "${#excludes[@]}" -gt 0 ] && matches_any "$f" "${excludes[@]}"; then continue; fi
      [ -f "$f" ] || continue
      scanned=$((scanned + 1))
      hits="$(grep -nE -e "$pattern" -- "$f" 2>/dev/null || true)"
      [ -n "$hits" ] || continue
      hit_in_allowed=0
      i=0
      while [ "$i" -lt "${#allows[@]}" ]; do
        if glob_match "$f" "${allows[$i]}"; then used[$i]=1; hit_in_allowed=1; fi
        i=$((i + 1))
      done
      [ "$hit_in_allowed" -eq 1 ] && continue
      violations=$((violations + 1))
      printf '%s\n' "$hits" | while IFS= read -r line; do
        echo "${f}:${line%%:*}: [${name}] ${line#*:}" >&2
      done
      echo "  -> ${message}" >&2
    done < "$filelist"
    if [ "$scanned" -eq 0 ]; then
      echo "规则「${name}」没有匹配到任何文件（glob 过期或写错，守卫空转）: ${globs[*]}" >&2
      violations=$((violations + 1))
    fi
    i=0
    while [ "$i" -lt "${#allows[@]}" ]; do
      if [ "${used[$i]}" -eq 0 ]; then
        echo "警告 [${name}]: 白名单「${allows[$i]}」没有任何命中（文件已不存在或已不含该写法），请清理" >&2
        warns=$((warns + 1))
      fi
      i=$((i + 1))
    done
  fi
  name=""; pattern=""; message=""; globs=(); excludes=(); allows=()
}

lineno=0
while IFS= read -r raw || [ -n "$raw" ]; do
  lineno=$((lineno + 1))
  line="${raw#"${raw%%[![:space:]]*}"}"
  line="${line%"${line##*[![:space:]]}"}"
  case "$line" in
    ""|"#"*) continue ;;
    "["*"]")
      finish_rule
      name="${line#\[}"; name="${name%\]}"; rule_line=$lineno
      [ -n "$name" ] || { cfg_error "$lineno" "规则名称为空"; name="(未命名)"; }
      continue ;;
  esac
  key="${line%%=*}"; val="${line#*=}"
  if [ "$key" = "$line" ]; then cfg_error "$lineno" "无法解析（需要 键 = 值）: $line"; continue; fi
  key="${key%"${key##*[![:space:]]}"}"
  val="${val#"${val%%[![:space:]]*}"}"
  if [ -z "$name" ]; then cfg_error "$lineno" "键 ${key} 出现在任何 [规则名称] 之前"; continue; fi
  case "$key" in
    glob) globs+=("$val") ;;
    exclude) excludes+=("$val") ;;
    allow) allows+=("$val") ;;
    pattern) pattern="$val" ;;
    message) message="$val" ;;
    *) cfg_error "$lineno" "未知键: ${key}（可用 glob / exclude / pattern / allow / message）" ;;
  esac
done < "$config"
finish_rule

if [ "$nrules" -eq 0 ]; then
  echo "配置里 0 条规则: ${config}（守卫空转）" >&2
  exit 2
fi
if [ "$cfgerr" -ne 0 ]; then echo "forbidden-pattern-guard: 配置有误" >&2; exit 2; fi
if [ "$violations" -gt 0 ]; then
  echo "forbidden-pattern-guard 失败: ${violations} 处违规（${nrules} 条规则）" >&2
  exit 1
fi
echo "forbidden-pattern-guard passed: ${nrules} 条规则，无违规（${warns} 条警告）"

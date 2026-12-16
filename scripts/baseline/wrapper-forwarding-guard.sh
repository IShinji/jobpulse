#!/usr/bin/env bash
# dev-baseline: Swift 包装类转发守卫——包装类（实现某协议并转发给同协议的被包装对象）必须对协议里声明的
# 每个成员（方法、属性）有显式实现；漏写的成员会静默落到协议扩展的默认实现，行为错误且编译器不报
# （事故必配守卫，见 CHECKLIST 第 9 节）。
#
# 配置（默认 scripts/guards/wrapper-forwarding.conf；行式，# 开头为注释）：
#   [规则名]
#   protocol_file = path/Proto.swift     # 协议声明所在文件
#   protocol      = Proto                # 协议名（只看协议自身声明的成员，不含继承的）
#   wrapper_file  = path/Guard.swift     # 包装类所在文件
#   wrapper       = GuardedProto         # 包装类名（struct / class / actor，含同文件里它的 extension）
#   exempt        = 成员键 | 理由         # 可选，可多行：确实故意走默认实现的成员，理由必填
#   [discover]                           # 可选：自动发现「未登记的包装类」
#   glob    = apple/**/*.swift           # 可多行；* 可跨目录
#   exclude = **/Tests/**                # 可选，可多行
# 成员键：方法写 名字(标签1:标签2:)，无参数写 名字()，`_` 标签照写；属性直接写名字。例：posterURL(for:)、serverId。
# 发现规则：某类型声明遵循协议 P，且类型体内有类型为 P 的存储属性（let/var x: P），即视为包装类，必须有对应规则。
#
# 防空转：配置缺失 / 0 条规则 / 缺字段 / exempt 缺理由 / 协议里解析不到任何成员 / 找不到协议或包装类：退出 2；
# exempt 写了但不是协议成员、或该成员其实已显式实现（豁免变旧）：退出 1。
# 用法：wrapper-forwarding-guard.sh [--config <文件>] [--root <目录>]    （bash 3.2 兼容，需要 awk）
set -uo pipefail
export LC_ALL=C  # BSD awk 遇到非法多字节会报错；按字节处理即可

config="scripts/guards/wrapper-forwarding.conf"
root="."
while [ $# -gt 0 ]; do
  case "$1" in
    --config) config="${2:?--config 需要参数}"; shift 2 ;;
    --root) root="${2:?--root 需要参数}"; shift 2 ;;
    -h|--help) sed -n '2,23p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
  esac
done
cd "$root" || { echo "目录不存在: $root" >&2; exit 2; }
[ -f "$config" ] || { echo "配置缺失: ${config}（没有配置的转发守卫等于空转）" >&2; exit 2; }

awkprog="$(mktemp)"
tmpdir="$(mktemp -d)"
trap 'rm -rf "$awkprog" "$tmpdir"' EXIT

# mode=members：输出名为 name 的协议（kind=protocol）或类型（kind=type）体里一层深度的成员键；
# mode=wrappers：输出 类型名<TAB>协议名
cat > "$awkprog" <<'AWK'
function isid(c) { return c ~ /[A-Za-z0-9_]/ }
function readword(   w) { w = ""; while (i <= n && isid(substr(t, i, 1))) { w = w substr(t, i, 1); i++ } return w }
function skipws() { while (i <= n && substr(t, i, 1) ~ /[ \t\n]/) i++ }
function trim(s) { gsub(/^[ \t\n]+|[ \t\n]+$/, "", s); return s }
# 读取 ( ... ) 参数表，返回标签串 l1:l2:
function params(   d, buf, c, parts, k, np, lab, out, cur, dd) {
  d = 0; buf = ""
  while (i <= n) {
    c = substr(t, i, 1)
    if (c == "(" || c == "[" || c == "<") d++
    else if (c == ")" || c == "]" || c == ">") d--
    i++
    if (d == 0) break
    if (!(d == 1 && c == "(" && buf == "")) buf = buf c
  }
  out = ""; cur = ""; dd = 0; np = 0
  for (k = 1; k <= length(buf); k++) {
    c = substr(buf, k, 1)
    if (c == "(" || c == "[" || c == "<") dd++
    if (c == ")" || c == "]" || c == ">") dd--
    if (c == "," && dd == 0) { parts[++np] = cur; cur = "" } else cur = cur c
  }
  if (trim(cur) != "") parts[++np] = cur
  for (k = 1; k <= np; k++) {
    lab = trim(parts[k]); sub(/[ \t\n:].*/, "", lab)
    out = out lab ":"
  }
  return out
}
BEGIN { RS = "\001" }
{
  t = $0
  gsub(/\/\/[^\n]*/, "", t)
  gsub(/->/, "~~", t)
  n = length(t); i = 1; depth = 0; pending = 0; active = 0; hdrname = ""; hdrconf = ""
  while (i <= n) {
    c = substr(t, i, 1)
    if (c == "{") {
      if (depth == 0 && pending) { active = 1; pending = 0; curtype = hdrname; curconf = hdrconf }
      else if (depth == 0) pending = 0
      depth++; i++; continue
    }
    if (c == "}") { depth--; i++; if (depth == 0) { active = 0; curtype = "" } continue }
    if (!isid(c)) { i++; continue }
    if (i > 1 && isid(substr(t, i - 1, 1))) { readword(); continue }
    w = readword()
    if (depth == 0) {
      if (w == "protocol" || w == "struct" || w == "class" || w == "actor" || w == "extension" || w == "enum") {
        skipws(); nm = readword()
        j = i; hc = ""
        while (j <= n && substr(t, j, 1) != "{") { hc = hc substr(t, j, 1); j++ }
        hdrname = nm; hdrconf = hc
        if (mode == "members") {
          if ((kind == "protocol" && w == "protocol" && nm == name) || (kind == "type" && w != "protocol" && nm == name)) pending = 1
        } else if (w != "protocol" && w != "extension" && w != "enum") pending = 1
      }
    } else if (depth == 1 && active) {
      if (mode == "members") {
        if (w == "func") {
          skipws(); fn = readword()
          if (fn == "") continue
          skipws()
          if (substr(t, i, 1) == "<") { dd = 0; while (i <= n) { cc = substr(t, i, 1); if (cc == "<") dd++; if (cc == ">") dd--; i++; if (dd == 0) break } skipws() }
          if (substr(t, i, 1) == "(") print fn "(" params() ")"
        } else if (w == "var" || w == "let") {
          skipws(); vn = readword()
          if (vn != "") print vn
        }
      } else if (w == "let" || w == "var") {
        skipws(); vn = readword(); skipws()
        if (substr(t, i, 1) == ":") {
          i++; skipws(); ty = readword()
          if (ty != "" && index(" " curconf " ", ty) > 0 && match(" " curconf " ", "[^A-Za-z0-9_]" ty "[^A-Za-z0-9_]")) print curtype "\t" ty
        }
      }
    }
  }
}
AWK

members() { # $1=文件 $2=protocol|type $3=名
  awk -v mode=members -v kind="$2" -v name="$3" -f "$awkprog" "$1" | sort -u
}

glob_match() { # 与 forbidden-pattern-guard 同口径
  local f="$1" g="$2" g0
  g0="${g//\*\*\//}"
  # shellcheck disable=SC2254
  case "$f" in $g|$g0) return 0 ;; esac
  return 1
}

rc=0
nrules=0
cfgerr=0
names=(); pfiles=(); protos=(); wfiles=(); wraps=()
dglobs=(); dexcl=()
cur=-1; in_discover=0; lineno=0
cfg_error() { echo "配置错误 ${config}:$1: $2" >&2; cfgerr=1; }

while IFS= read -r raw || [ -n "$raw" ]; do
  lineno=$((lineno + 1))
  line="${raw#"${raw%%[![:space:]]*}"}"; line="${line%"${line##*[![:space:]]}"}"
  case "$line" in
    ""|"#"*) continue ;;
    "[discover]") in_discover=1; cur=-1; continue ;;
    "["*"]")
      in_discover=0; cur=$((cur + 1)); nrules=$((nrules + 1))
      nm="${line#\[}"; names[$cur]="${nm%\]}"; pfiles[$cur]=""; protos[$cur]=""; wfiles[$cur]=""; wraps[$cur]=""
      : > "$tmpdir/exempt.$cur"
      continue ;;
  esac
  key="${line%%=*}"; val="${line#*=}"
  [ "$key" != "$line" ] || { cfg_error "$lineno" "无法解析（需要 键 = 值）: $line"; continue; }
  key="${key%"${key##*[![:space:]]}"}"; val="${val#"${val%%[![:space:]]*}"}"
  if [ "$in_discover" -eq 1 ]; then
    case "$key" in glob) dglobs+=("$val") ;; exclude) dexcl+=("$val") ;; *) cfg_error "$lineno" "[discover] 未知键: $key" ;; esac
    continue
  fi
  [ "$cur" -ge 0 ] || { cfg_error "$lineno" "键出现在任何 [规则] 之前"; continue; }
  case "$key" in
    protocol_file) pfiles[$cur]="$val" ;;
    protocol) protos[$cur]="$val" ;;
    wrapper_file) wfiles[$cur]="$val" ;;
    wrapper) wraps[$cur]="$val" ;;
    exempt)
      case "$val" in
        *"|"*) ek="${val%%|*}"; er="${val#*|}"
               ek="${ek%"${ek##*[![:space:]]}"}"; er="${er#"${er%%[![:space:]]*}"}"
               if [ -z "$er" ]; then cfg_error "$lineno" "exempt 的理由不能为空: $val"; else printf '%s\t%s\n' "$ek" "$er" >> "$tmpdir/exempt.$cur"; fi ;;
        *) cfg_error "$lineno" "exempt 要写成「成员键 | 理由」: $val" ;;
      esac ;;
    *) cfg_error "$lineno" "未知键: $key" ;;
  esac
done < "$config"

[ "$nrules" -gt 0 ] || { echo "配置错误 ${config}: 0 条规则（守卫空转）" >&2; exit 2; }
k=0
while [ "$k" -lt "$nrules" ]; do
  if [ -z "${pfiles[$k]}" ] || [ -z "${protos[$k]}" ] || [ -z "${wfiles[$k]}" ] || [ -z "${wraps[$k]}" ]; then
    cfg_error 0 "规则「${names[$k]}」缺 protocol_file / protocol / wrapper_file / wrapper"
  fi
  k=$((k + 1))
done
[ "$cfgerr" -eq 0 ] || exit 2

k=0
while [ "$k" -lt "$nrules" ]; do
  n="${names[$k]}"; pf="${pfiles[$k]}"; p="${protos[$k]}"; wf="${wfiles[$k]}"; w="${wraps[$k]}"
  [ -f "$pf" ] || { echo "规则「${n}」: 协议文件不存在: $pf" >&2; exit 2; }
  [ -f "$wf" ] || { echo "规则「${n}」: 包装类文件不存在: $wf" >&2; exit 2; }
  members "$pf" protocol "$p" > "$tmpdir/proto.$k"
  members "$wf" type "$w" > "$tmpdir/impl.$k"
  [ -s "$tmpdir/proto.$k" ] || { echo "规则「${n}」: 在 ${pf} 里没解析到协议 ${p} 的任何成员（名字写错或解析失效，守卫空转）" >&2; exit 2; }
  [ -s "$tmpdir/impl.$k" ] || { echo "规则「${n}」: 在 ${wf} 里没找到包装类 ${w} 的任何成员（名字写错？）" >&2; exit 2; }
  cut -f1 "$tmpdir/exempt.$k" | sort -u > "$tmpdir/exkeys.$k"
  while IFS= read -r m; do
    [ -n "$m" ] || continue
    if grep -Fxq -- "$m" "$tmpdir/exkeys.$k"; then continue; fi
    if ! grep -Fxq -- "$m" "$tmpdir/impl.$k"; then
      echo "违规 [${n}]: ${w} 没有显式实现 ${p}.${m}（${wf}）——会静默落到协议扩展的默认实现；补上转发，或在配置里 exempt 并写理由" >&2
      rc=1
    fi
  done < "$tmpdir/proto.$k"
  while IFS= read -r m; do
    [ -n "$m" ] || continue
    if ! grep -Fxq -- "$m" "$tmpdir/proto.$k"; then
      echo "违规 [${n}]: exempt「${m}」不是 ${p} 的成员（过期条目，请清理；成员键格式见脚本头）" >&2; rc=1
    elif grep -Fxq -- "$m" "$tmpdir/impl.$k"; then
      echo "违规 [${n}]: exempt「${m}」其实已在 ${w} 里显式实现（豁免变旧，请清理）" >&2; rc=1
    fi
  done < "$tmpdir/exkeys.$k"
  k=$((k + 1))
done

# 自动发现未登记的包装类
if [ "${#dglobs[@]}" -gt 0 ]; then
  if command -v git >/dev/null 2>&1 && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git ls-files -co --exclude-standard > "$tmpdir/files"
  else
    find . -type f ! -path './.git/*' | sed 's#^\./##' > "$tmpdir/files"
  fi
  scanned=0
  : > "$tmpdir/discover_bad"
  while IFS= read -r f; do
    hit=0; for g in "${dglobs[@]}"; do glob_match "$f" "$g" && hit=1; done
    [ "$hit" -eq 1 ] || continue
    skip=0; if [ "${#dexcl[@]}" -gt 0 ]; then for g in "${dexcl[@]}"; do glob_match "$f" "$g" && skip=1; done; fi
    [ "$skip" -eq 0 ] || continue
    [ -f "$f" ] || continue
    scanned=$((scanned + 1))
    awk -v mode=wrappers -f "$awkprog" "$f" | sort -u > "$tmpdir/cands"
    while IFS="$(printf '\t')" read -r ty pr; do
      [ -n "$ty" ] || continue
      found=0; j=0
      while [ "$j" -lt "$nrules" ]; do
        if [ "${wraps[$j]}" = "$ty" ] && [ "${protos[$j]}" = "$pr" ]; then found=1; fi
        j=$((j + 1))
      done
      if [ "$found" -eq 0 ]; then
        echo "违规 [discover]: ${f} 里的 ${ty} 遵循 ${pr} 并持有 ${pr} 类型的属性（像包装类），配置里没有对应规则；请登记到 ${config}" >&2
        echo x >> "$tmpdir/discover_bad"
      fi
    done < "$tmpdir/cands"
  done < "$tmpdir/files"
  [ "$scanned" -gt 0 ] || { echo "[discover] 的 glob 没有匹配到任何文件（守卫空转）" >&2; rc=1; }
  [ -s "$tmpdir/discover_bad" ] && rc=1
fi

if [ "$rc" -eq 0 ]; then echo "wrapper-forwarding-guard passed（${nrules} 个包装类）"; fi
exit $rc

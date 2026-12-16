#!/usr/bin/env bash
# dev-baseline 同步脚本：把选定平台的基线文件拷进目标项目，并在项目根写 .baseline-version。
#
# 同步（在 dev-baseline 仓库里跑）：
#   tools/sync.sh --target <项目目录> <平台>=<项目内目录> [<平台>=<项目内目录>...] [--tools-dest DIR]
#     平台：android apple windows rust web python guards
#     例：tools/sync.sh --target ../MyApp android=android apple=apple rust=core guards=scripts/baseline
#   每次同步都会把本脚本拷到项目的 <tools-dest>/sync.sh（默认 scripts/baseline），供项目 CI 做 --check；
#   同时拷 <tools-dest>/cleanup-worktrees.sh（清理已合并的 worktree，默认干跑）。
#   以及 <tools-dest>/commit-shape-check.sh（推送前检查提交整理：数量、合并提交、fixup、fix 占比）和 <tools-dest>/squash-by-topic.sh（检查不过时按主题自动整理成 <分支>-squashed 并校验树哈希相同）。
#   重复同步时，未在命令行给出的平台沿用 .baseline-version 里记录的映射（不给任何平台 = 按记录全部重同步）。
#
# 流程模板（在 dev-baseline 仓库里跑）：
#   tools/sync.sh --target <项目目录> --process [--force] [平台映射...]
#     把 process/ 下的流程模板拷进项目：AGENTS.md、CLAUDE.md、docs/planning/tasks-template.md、
#     docs/process/{loop.md,agents-brief-template.md}、docs/roles/*.md、<tools-dest>/setup-labels.sh。
#     已存在的文件不覆盖（打印「跳过」），--force 才覆盖。模板拷进去后归项目所有、要填空修改，
#     因此不记入 .baseline-version、不参与 --check。只给 --process 不给平台时只拷模板（不重同步平台）。
#
# 校验（在项目 CI 里跑，不需要 dev-baseline 仓库）：
#   scripts/baseline/sync.sh --check [--target <项目目录>]
#     按 .baseline-version 里记录的 sha256 逐个比对项目副本；有文件被改、缺失即失败（退出码 1）。
#     规则：项目不得直接改基线副本；需要不同口径时先改 dev-baseline，再同步（见 README）。
#
# 落后检查（在 dev-baseline 仓库里跑）：
#   tools/sync.sh --check --against-baseline --target <项目目录>
#     额外与当前基线比对，列出基线已更新而项目未同步的文件（退出码 1）。
#
# .baseline-version 格式（行式，便于 diff）：
#   baseline_version=<VERSION 文件内容>
#   baseline_commit=<基线 commit，工作区有未提交改动时带 -dirty>
#   synced_at=<YYYY-MM-DD>
#   map=<平台>:<项目内目录>
#   file=<sha256>  <项目内路径>
set -euo pipefail

self="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
target=""
check=0
against=0
tools_dest="scripts/baseline"
tools_dest_given=0
process=0
force=0
maps=""
platforms_all="android apple windows rust web python guards"

usage() { sed -n '2,34p' "$self"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --target) target="${2:?--target 需要参数}"; shift 2 ;;
    --check) check=1; shift ;;
    --against-baseline) against=1; shift ;;
    --process) process=1; shift ;;
    --force) force=1; shift ;;
    --tools-dest) tools_dest="${2:?--tools-dest 需要参数}"; tools_dest_given=1; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *=*) maps="$maps $1"; shift ;;
    *) echo "未知参数: $1（平台写成 <平台>=<项目内目录>）" >&2; exit 2 ;;
  esac
done

sha256() {
  if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | awk '{print $1}'
  else sha256sum "$1" | awk '{print $1}'; fi
}

# 基线仓库根：本脚本在 <基线>/tools/sync.sh 时成立；拷进项目后的副本不是基线仓库
baseline_root="$(cd "$(dirname "$self")/.." && pwd)"
is_baseline_repo() { [ -f "$baseline_root/VERSION" ] && [ -d "$baseline_root/platforms" ] && [ -f "$baseline_root/guards/suppression-guard.sh" ]; }

if [ -z "$target" ]; then
  if [ "$check" -eq 1 ] && ! is_baseline_repo; then
    # 项目内副本：默认项目根 = 向上找 .baseline-version
    d="$(dirname "$self")"
    while [ "$d" != "/" ] && [ ! -f "$d/.baseline-version" ]; do d="$(dirname "$d")"; done
    target="$d"
  else
    echo "需要 --target <项目目录>" >&2; exit 2
  fi
fi
[ -d "$target" ] || { echo "目标目录不存在: $target" >&2; exit 2; }
target="$(cd "$target" && pwd)"
record="$target/.baseline-version"

# 平台源目录 → 输出相对路径列表（平台 README.md 只留在基线里，不拷）
platform_files() {
  local src="$baseline_root/$1"
  (cd "$src" && find . -type f ! -name README.md ! -name '.DS_Store' ! -path './tests/*' | sed 's#^\./##' | sort)
}
platform_src() {
  case "$1" in
    guards) echo guards ;;
    android|apple|windows|rust|web|python) echo "platforms/$1" ;;
    *) return 1 ;;
  esac
}

check_mode() {
  [ -f "$record" ] || { echo "缺少 ${record}：项目还没同步过基线" >&2; exit 1; }
  local bad=0 n=0 sum rel actual
  while IFS= read -r line; do
    case "$line" in
      file=*)
        sum="${line#file=}"; rel="${sum#*  }"; sum="${sum%%  *}"
        n=$((n + 1))
        if [ ! -f "$target/$rel" ]; then
          echo "缺失: $rel"; bad=1
        else
          actual="$(sha256 "$target/$rel")"
          if [ "$actual" != "$sum" ]; then echo "已被改动: ${rel}（先改 dev-baseline 再同步，不要改项目副本）"; bad=1; fi
        fi
        ;;
    esac
  done < "$record"
  if [ "$against" -eq 1 ]; then
    is_baseline_repo || { echo "--against-baseline 需要在 dev-baseline 仓库里运行" >&2; exit 2; }
    local p dest src f
    while IFS= read -r line; do
      case "$line" in
        map=*)
          p="${line#map=}"; dest="${p#*:}"; p="${p%%:*}"
          src="$(platform_src "$p")" || { echo "记录里有未知平台: $p" >&2; bad=1; continue; }
          for f in $(platform_files "$src"); do
            if [ ! -f "$target/$dest/$f" ]; then echo "基线新增未同步: $dest/$f"; bad=1
            elif ! cmp -s "$baseline_root/$src/$f" "$target/$dest/$f"; then echo "落后于基线: $dest/$f"; bad=1; fi
          done
          ;;
      esac
    done < "$record"
    for t in sync.sh cleanup-worktrees.sh commit-shape-check.sh squash-by-topic.sh idle-audit.sh unpushed-audit.sh heavy-lock.sh retest-failed.sh; do
      if ! cmp -s "$baseline_root/tools/$t" "$target/$(sed -n 's/^tools_dest=//p' "$record")/$t"; then
        echo "落后于基线: $t"; bad=1
      fi
    done
  fi
  if [ "$bad" -eq 0 ]; then
    echo "baseline check passed: ${n} 个文件与 .baseline-version 记录一致（$(sed -n 's/^baseline_version=//p' "$record") @ $(sed -n 's/^baseline_commit=//p' "$record" | cut -c1-12)）"
  else
    echo "baseline check failed" >&2
  fi
  return $bad
}

if [ "$check" -eq 1 ]; then
  check_mode
  exit $?
fi

is_baseline_repo || { echo "同步只能在 dev-baseline 仓库里运行（$baseline_root 不是基线仓库）" >&2; exit 2; }

if [ -f "$record" ] && [ "$tools_dest_given" -eq 0 ]; then
  rec_tools="$(sed -n 's/^tools_dest=//p' "$record")"
  [ -n "$rec_tools" ] && tools_dest="$rec_tools"
fi
case "$tools_dest" in /*|*..*) echo "--tools-dest 必须是相对路径且不含 ..: $tools_dest" >&2; exit 2 ;; esac

# 流程模板：源（相对基线根）→ 目的（相对项目根）
process_pairs() {
  echo "process/AGENTS.template.md AGENTS.md"
  echo "process/CLAUDE.template.md CLAUDE.md"
  echo "process/tasks-template.md docs/planning/tasks-template.md"
  echo "process/loop.md docs/process/loop.md"
  echo "process/agents-brief-template.md docs/process/agents-brief-template.md"
  (cd "$baseline_root/process/roles" && find . -type f -name '*.md' | sed 's#^\./##' | sort) | while IFS= read -r r; do
    echo "process/roles/$r docs/roles/$r"
  done
  echo "tools/setup-labels.sh $tools_dest/setup-labels.sh"
}
if [ "$process" -eq 1 ]; then
  process_pairs | while read -r src dst; do
    if [ -e "$target/$dst" ] && [ "$force" -eq 0 ]; then
      echo "跳过（已存在，--force 才覆盖）: $dst"
    else
      mkdir -p "$(dirname "$target/$dst")"
      cp -p "$baseline_root/$src" "$target/$dst"
      echo "流程模板: $dst"
    fi
  done
  if [ -z "${maps// /}" ]; then
    echo "已拷流程模板（基线 $(tr -d '[:space:]' < "$baseline_root/VERSION")）；按 docs/process 与 AGENTS.md 里的 <占位> 填空"
    exit 0
  fi
fi

# 合并映射：命令行优先，其余沿用记录
if [ -f "$record" ]; then
  while IFS= read -r line; do
    case "$line" in
      map=*)
        p="${line#map=}"; p="${p%%:*}"
        case " $maps " in *" $p="*) ;; *) maps="$maps $p=${line#map=$p:}" ;; esac
        ;;
    esac
  done < "$record"
fi
[ -n "${maps// /}" ] || { echo "没有要同步的平台：至少给一个 <平台>=<项目内目录>（可选：${platforms_all}）" >&2; exit 2; }

commit="$(git -C "$baseline_root" rev-parse --verify -q HEAD 2>/dev/null || echo unknown)"
if [ -n "$(git -C "$baseline_root" status --porcelain 2>/dev/null)" ]; then commit="${commit}-dirty"; fi

tmp_record="$(mktemp)"
trap 'rm -f "$tmp_record"' EXIT
{
  echo "# 由 dev-baseline tools/sync.sh 生成，勿手改；改基线副本会让 sync.sh --check 失败"
  echo "baseline_version=$(tr -d '[:space:]' < "$baseline_root/VERSION")"
  echo "baseline_commit=$commit"
  echo "synced_at=$(date +%Y-%m-%d)"
  echo "tools_dest=$tools_dest"
} > "$tmp_record"

seen=""
for m in $maps; do
  p="${m%%=*}"; dest="${m#*=}"
  case " $seen " in *" $p "*) continue ;; esac
  seen="$seen $p"
  case "$dest" in /*|*..*) echo "项目内目录必须是相对路径且不含 ..: $dest" >&2; exit 2 ;; esac
  src="$(platform_src "$p")" || { echo "未知平台: ${p}（可选：${platforms_all}）" >&2; exit 2; }
  dest="${dest%/}"; [ -n "$dest" ] || dest="."
  echo "map=$p:$dest" >> "$tmp_record"
  for f in $(platform_files "$src"); do
    mkdir -p "$(dirname "$target/$dest/$f")"
    cp -p "$baseline_root/$src/$f" "$target/$dest/$f"
    rel="$dest/$f"; rel="${rel#./}"
    echo "file=$(sha256 "$target/$dest/$f")  $rel" >> "$tmp_record"
    echo "同步 $p: $rel"
  done
done

mkdir -p "$target/$tools_dest"
for t in sync.sh cleanup-worktrees.sh commit-shape-check.sh squash-by-topic.sh idle-audit.sh unpushed-audit.sh heavy-lock.sh retest-failed.sh; do
  cp -p "$baseline_root/tools/$t" "$target/$tools_dest/$t"
  rel="$tools_dest/$t"; rel="${rel#./}"
  echo "file=$(sha256 "$target/$tools_dest/$t")  $rel" >> "$tmp_record"
done
cp "$tmp_record" "$record"
echo "已写 .baseline-version（$(sed -n 's/^baseline_version=//p' "$record") @ $(echo "$commit" | cut -c1-12)）"

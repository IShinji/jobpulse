#!/usr/bin/env bash
# dev-baseline: Windows / .NET C# 严格门禁（对标 web 的 eslint / Rust 的 clippy -D warnings）。
# 参数（环境变量，路径相对本脚本上一级目录）：
#   WIN_SOLUTION  解决方案文件（.sln / .slnx），必填
#   WIN_CORE      跨平台核心工程 csproj（macOS / Linux 可编译），必填
#   WIN_TESTS     单测工程 csproj，必填
#   WIN_APP       WinUI / 只能在 Windows 编译的 App 工程 csproj，可空
#
#   scripts/lint-windows.sh check      门禁（macOS / Linux / Windows 均可跑）：Core + 单测严格构建 +
#                                      dotnet format --verify-no-changes（whitespace / style / analyzers；
#                                      Core 与单测按 --severity info 强制，info 及以上已清零）
#   scripts/lint-windows.sh check-app  门禁的 App 部分（**仅 Windows**：WinUI 的 style / analyzers 要能编译工程；
#                                      whitespace 一档由 check 对全解决方案校验，理由见该分支注释）
#   scripts/lint-windows.sh report     只读报告：All 档（高于门禁档 Recommended）的剩余诊断计数（提档评估清单，不阻断）
#   scripts/lint-windows.sh count      同 report（与其他端的 count 模式同名）
#   scripts/lint-windows.sh fix        机械修复：dotnet format 的 autofix（不改行为、不改公开 API）
#
# 严格档来自 Directory.Build.props（基线 platforms/windows/Directory.Build.props），对**所有配置**（Debug / Release / AOT 发布）生效：
#   Nullable=enable、TreatWarningsAsErrors=true、EnforceCodeStyleInBuild=true、AnalysisMode=Recommended、
#   AOT / trim / single-file 分析器（IL2xxx / IL3xxx）同样致命。
# 不使用 baseline / NoWarn / WarningsNotAsErrors / SuppressMessage / pragma：违规只能改代码。
# App 的构建与 AOT 发布本身由 CI 的 Windows 作业跑（`dotnet build` / `dotnet publish` 同样带严格档）。
set -uo pipefail
cd "$(dirname "$0")/.."
mode="${1:-check}"
: "${WIN_SOLUTION:?需要 WIN_SOLUTION（解决方案文件）}"
: "${WIN_CORE:?需要 WIN_CORE（核心工程 csproj）}"
: "${WIN_TESTS:?需要 WIN_TESTS（单测工程 csproj）}"
solution="$WIN_SOLUTION"
core="$WIN_CORE"
tests="$WIN_TESTS"
app="${WIN_APP:-}"
pattern='^([^ ]+\([0-9]+,[0-9]+\):|CSC :) (warning|error) [A-Za-z]+[0-9]+'

# 根因守卫：csproj 求值晚于 Directory.Build.props，任何 csproj 在自己的 PropertyGroup 里写
# <TreatWarningsAsErrors>false</TreatWarningsAsErrors> 都会让 Release / AOT 发布里的告警变成非致命（来源项目实际发生过）。
# 这里（Debug / Release 两档都查）断言「配置真的生效」而非「看起来生效」。
assert_warnings_fatal() {
  rc=0
  for proj in "$@"; do
    for cfg in Debug Release; do
      value="$(dotnet msbuild "$proj" -getProperty:TreatWarningsAsErrors -p:Configuration="$cfg" 2>/dev/null | tail -n 1 | tr -d '[:space:]')"
      if [ "$value" != "true" ]; then
        # 变量一律写 ${proj} / ${cfg}：紧跟全角括号时，非 UTF-8 locale 下 bash 会把括号字节并进变量名（set -u 会直接报错）。
        echo "❌ ${proj}（${cfg}）: TreatWarningsAsErrors=${value}，应为 true —— csproj 不得覆盖 Directory.Build.props"
        rc=1
      else
        echo "✅ ${proj}（${cfg}）: TreatWarningsAsErrors=true"
      fi
    done
  done
  return $rc
}

case "$mode" in
  check)
    rc=0
    # App 的属性断言也放在这里（`dotnet msbuild -getProperty` 不需要编译 WinUI，macOS / Linux 上一样能评估）。
    if [ -n "$app" ]; then
      assert_warnings_fatal "$core" "$tests" "$app" || rc=1
    else
      assert_warnings_fatal "$core" "$tests" || rc=1
    fi
    # 严格构建：Directory.Build.props 已把警告即错误打开，不传任何覆盖参数（传了就等于把门禁关掉）。
    dotnet build "$tests" --no-incremental || rc=1
    # dotnet format 的 whitespace 覆盖整个解决方案（含 App 的 .cs / .xaml 换行与缩进，不需要编译工程）。
    dotnet format whitespace "$solution" --verify-no-changes || rc=1
    # Core / 单测的 style + analyzers 按 info 及以上强制（--severity info）——本机已清零；
    # 这一档不依赖 WinUI 编译，macOS / 容器池可完整校验。App 侧的严重度见 check-app 分支说明。
    for proj in "$core" "$tests"; do
      dotnet format "$proj" --verify-no-changes --severity info || { echo "❌ dotnet format（info 及以上）仍有待修复项: $proj"; rc=1; }
    done
    exit $rc
    ;;
  check-app)
    if [ -z "$app" ]; then
      echo "⏭️  未设置 WIN_APP，跳过 check-app"
      exit 0
    fi
    case "$(uname -s 2>/dev/null)" in
      MINGW*|MSYS*|CYGWIN*) ;; # Git Bash / MSYS：Windows
      *)
        # WinUI 工程的分析器 / 格式化需要能编译 net11.0-windows 目标；macOS / Linux 上无法完成，交给 CI 的 Windows 作业。
        echo "⏭️  check-app 只在 Windows 上运行（macOS / Linux 无法编译 WinUI 工程）；由 CI 的 Windows 作业执行。"
        exit 0
        ;;
    esac
    rc=0
    assert_warnings_fatal "$app" || rc=1
    # 只跑 style + analyzers（这两档要能编译工程，只能在 Windows 上做）。
    # 严重度保持默认（warn 及以上）：App 工程在 macOS / Linux 无法编译，info 档能否清零在这里无法验证，
    # 因此不设未经校验的门槛（--severity info 只对可验证的 Core / 单测生效）。
    # whitespace（含 .editorconfig 的 end_of_line=lf / 缩进）**在 `check` 里对全解决方案校验**：Windows 主机
    # 的检出习惯（Git for Windows 默认 core.autocrlf=true，且自托管 runner 复用工作区、actions/checkout 不会
    # 重写本轮未改动的路径）会让工作区里的 *.cs 是 CRLF，dotnet format 会逐行报 ENDOFLINE
    # ——那报的是主机检出习惯而不是仓库内容，所以 whitespace 一档统一放在行尾与仓库一致的 macOS / 容器池上跑，
    # 这里不重复、也没有任何规则被压掉：whitespace 仍由 check 强制。
    dotnet format style "$app" --verify-no-changes || { echo "❌ dotnet format（style）仍有待修复项: $app"; rc=1; }
    dotnet format analyzers "$app" --verify-no-changes || { echo "❌ dotnet format（analyzers）仍有待修复项: $app"; rc=1; }
    exit $rc
    ;;
  report|count)
    # 只读清单：关掉警告即错误只为「一次看全」，不改变门禁口径（check 才是门禁）。
    # Recommended 档已是门禁（Directory.Build.props）、Core / 单测的 info 档由 check 以 --severity info 强制；
    # 这里列出 Recommended 与 All 的剩余计数（Recommended 应为 0；All 是更高一档的提档评估清单，未在门禁内）。
    # 注意：.editorconfig 里已按规则取舍把 tests 的 CA1707、IDE0046 / IDE0005 / IDE0055 调为 none / silent，不在计数里。
    for analysis_mode in Recommended All; do
      log="$(mktemp)"
      dotnet build "$tests" --no-incremental -p:TreatWarningsAsErrors=false -p:AnalysisMode="$analysis_mode" > "$log" 2>&1
      echo "== AnalysisMode=$analysis_mode 剩余诊断（按 文件:行:列:ID 去重，降序）"
      grep -oE "$pattern" "$log" | sort -u | awk '{print $NF}' | sort | uniq -c | sort -rn
      echo "== AnalysisMode=$analysis_mode 剩余总数: $(grep -oE "$pattern" "$log" | sort -u | wc -l | tr -d ' ')"
      rm -f "$log"
    done
    for proj in "$core" "$tests"; do
      echo "== dotnet format --severity info 仍有待修复项: $proj"
      dotnet format "$proj" --verify-no-changes --severity info || true
    done
    ;;
  fix)
    # 只做「不改行为 / 不改公开 API」的机械修复。以下自动修复被明确排除（实测会改坏代码，必须人工处理）：
    #   IDE0010 / IDE0072  补 switch 分支：fixer 写入 `throw new NotImplementedException()`
    #   IDE0290            改主构造函数：与既有「带参构造 + this 初始化」冲突，产生 CS8862
    #   IDE0042            解构声明：fixer 生成 PascalCase 局部变量名（Doc / Changed），不符合命名惯例
    #   IDE0130            按文件夹改命名空间：fixer 会改文档属性，dotnet format 直接崩溃
    #   CA1822             成员改 static：破坏实例调用点，也会破坏 XAML 的 x:Bind 实例路径
    #   CA1032 / CA2007    补异常构造函数 / 给 `await using` 追加 ConfigureAwait：改公开 API / 产生编译错误
    # 这些排除只影响 autofix 的「自动改写范围」，不影响门禁：check 仍会把这些规则作为告警拦下。
    dotnet format whitespace "$solution"
    for proj in "$core" "$tests"; do
      dotnet format style "$proj" --severity info --exclude-diagnostics IDE0010 IDE0072 IDE0290 IDE0130 IDE0042
      dotnet format analyzers "$proj" --severity info --diagnostics CA1861 CA1862 CA1826 CA1875 CA1816
    done
    ;;
  *)
    echo "用法: $0 check|check-app|report|count|fix" >&2
    exit 2
    ;;
esac

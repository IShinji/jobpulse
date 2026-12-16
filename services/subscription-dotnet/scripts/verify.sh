#!/usr/bin/env bash
# subscription-dotnet 本地门禁：基线 lint（严格构建 + dotnet format）+ Api 工程 format + 测试（需要 Docker）。
# 需要 .NET SDK 11.0.101（global.json 固定）；本机默认 SDK 不是它时先设 PATH / DOTNET_ROOT。
# 本机 OrbStack 且 /var/run/docker.sock 指向别处时：DOCKER_HOST=unix://$HOME/.orbstack/run/docker.sock TESTCONTAINERS_HOST_OVERRIDE=localhost
set -euo pipefail
cd "$(dirname "$0")/.."
export WIN_SOLUTION=JobPulse.Subscription.slnx
export WIN_CORE=src/JobPulse.Subscription.Core/JobPulse.Subscription.Core.csproj
export WIN_TESTS=tests/JobPulse.Subscription.Tests/JobPulse.Subscription.Tests.csproj
bash scripts/lint-windows.sh check
# lint-windows.sh 只对 Core / 单测跑 style + analyzers；Api 工程在这里补上同样的 info 档校验。
for cfg in Debug Release; do
  value="$(dotnet msbuild src/JobPulse.Subscription.Api/JobPulse.Subscription.Api.csproj -getProperty:TreatWarningsAsErrors -p:Configuration="$cfg" | tail -n 1 | tr -d '[:space:]')"
  [ "$value" = true ] || { echo "Api ($cfg): TreatWarningsAsErrors=$value"; exit 1; }
done
dotnet format src/JobPulse.Subscription.Api/JobPulse.Subscription.Api.csproj --verify-no-changes --severity info
dotnet test --project "$WIN_TESTS"

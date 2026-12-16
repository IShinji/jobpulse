#!/usr/bin/env bash
# 数「同一四步流程」两种实现的有效代码行（去掉空行与纯注释行、docstring 不单独处理）。
set -euo pipefail
cd "$(dirname "$0")/.."
count() { grep -v -E '^\s*(#|$)' "$@" | wc -l | tr -d ' '; }
echo "Temporal 业务代码(src/jobpulse_temporal): $(count src/jobpulse_temporal/*.py)"
echo "  其中 workflow.py: $(count src/jobpulse_temporal/workflow.py)"
echo "LangGraph 业务代码(compare/langgraph_flow.py): $(count compare/langgraph_flow.py)"

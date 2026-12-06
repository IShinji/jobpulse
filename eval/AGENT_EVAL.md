# Agent Eval 报告

由 `eval/agent/run_eval.py` 生成（勿手改）。
模型回合为脚本回放，工具在测试 PG 上真实执行；
token 为字符数 / 4 的估算，不是计费口径；延迟为本机单次运行，不参与回归判定。
因为模型决策固定，本报告衡量主循环、工具与护栏，不衡量真实模型的规划能力（未测）。

| 指标 | 本次 | 基线 |
|---|---|---|
| tasks | 13 | 13 |
| success_rate | 1 | 1 |
| tool_accuracy | 1 | 1 |
| avg_steps | 2.23 | 2.23 |
| avg_tokens_est | 615 | 615 |
| avg_latency_ms | 0.91 | 不比较 |

回归：无

| 任务 | 类别 | 成功 | 工具 | 步数 | token | 停止原因 |
|---|---|---|---|---|---|---|
| search-go | 搜岗位 | ✓ | 1/1 | 2 | 505 | done |
| search-city | 搜岗位 | ✓ | 1/1 | 2 | 560 | done |
| search-source | 搜岗位 | ✓ | 1/1 | 2 | 517 | done |
| read-jd | 读 JD | ✓ | 1/1 | 2 | 532 | done |
| read-jd-missing | 读 JD | ✓ | 1/1 | 2 | 457 | done |
| trends | 技能趋势 | ✓ | 1/1 | 2 | 487 | done |
| trends-source | 技能趋势 | ✓ | 1/1 | 2 | 491 | done |
| multi-search-read | 多步 | ✓ | 2/2 | 3 | 1022 | done |
| multi-parallel | 多步 | ✓ | 3/3 | 3 | 1044 | done |
| recover-unknown-tool | 错误恢复 | ✓ | 2/2 | 3 | 824 | done |
| recover-bad-args | 错误恢复 | ✓ | 2/2 | 3 | 867 | done |
| write-confirm | 写操作确认 | ✓ | 1/1 | 2 | 479 | done |
| budget-stop | token 预算 | ✓ | 0/0 | 1 | 209 | token_budget |

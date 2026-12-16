# services/agent-temporal

agent 长任务（收集岗位 -> 摘要 -> 人工审批 -> 发布报告）的 Temporal 可恢复工作流。Issue #44（部分完成，见末尾「未做」）。

## 设计
- `workflow.py` `ReportWorkflow`：四步，每步一个活动，结果落进 Temporal 历史；`approve` / `reject` 两个 signal，`step` query；等审批有超时（超时 = `expired`，不发布）。
- 重试：活动用指数退避（初始间隔、系数 2、`max_attempts`）；`start_to_close` 超时同样触发重试。
- 幂等：发布的幂等键 = `<workflow_id>:publish`，重试、重放都不变；下游（`ports.Sink`）必须按键去重（`InMemorySink` 是参考实现）。
- 崩溃恢复：worker 消失后，别的 worker 靠历史重放接手，已完成的活动不重跑。
- 依赖外部能力走 `ports.py` 的协议；本目录没有接真实岗位库或真实下游。

## 故障注入测试（`tests/test_workflow.py`，10 条）
| 故障 | 期望 | 对照（去掉保护必须失败） |
|---|---|---|
| 工具前 2 次抛错 | 重试后成功，共 3 次调用 | `max_attempts=1` -> 工作流失败 |
| 工具首次调用超过 start_to_close | 超时后重试成功 | - |
| 发布回执丢失（副作用已发生后抛错） | 重试后仅 1 次副作用 | `use_idempotency_key=False` -> 2 次副作用 |
| worker 在等审批时退出，换新 worker | 不重跑 collect，只发布 1 次 | - |
| 重复 approve signal | 只发布 1 次 | - |
| 驳回 / 审批超时 | 不发布 | - |

对照测试断言的是「去掉保护后故障确实造成破坏」，所以保护失效时对应的正向测试会红。

## 运行
```bash
uv sync
uv run pytest -q          # 用 temporalio 的 WorkflowEnvironment.start_time_skipping，首次会下载测试服务器
PY_DIR=../../services/agent-temporal bash ../../scripts/baseline/lint-python.sh check   # 在仓库根目录跑
```
实测（2026-12-15，本机 macOS arm64，Python 3.14）：`10 passed in 1.95s`。

## 版本
`temporalio` 1.38.0（2026-12-15 `uv sync` 解析到的最新稳定版）；pytest 9.2.0；pytest-asyncio 1.5.0。

## 未做 / 未验证
- 没有真杀进程：测试里「崩溃」是 worker 退出并换新 worker（`max_cached_workflows=0`，只能靠重放），不是 `kill -9`。
- 没有接本机 Docker 的 Temporal 开发服务器，只用时间跳跃测试环境。
- LangGraph 对照版本未做。
- 没有设计性能数字，README 不含基准。

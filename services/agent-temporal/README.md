# services/agent-temporal

agent 长任务（收集岗位 -> 摘要 -> 人工审批 -> 发布报告）的 Temporal 可恢复工作流。Issue #44（部分完成，见末尾「未做」）。

## 设计
- `workflow.py` `ReportWorkflow`：四步，每步一个活动，结果落进 Temporal 历史；`approve` / `reject` 两个 signal，`step` query；等审批有超时（超时 = `expired`，不发布）。
- 重试：活动用指数退避（初始间隔、系数 2、`max_attempts`）；`start_to_close` 超时同样触发重试。
- 幂等：发布的幂等键 = `<workflow_id>:publish`，重试、重放都不变；下游（`ports.Sink`）必须按键去重（`InMemorySink` 是参考实现）。
- 崩溃恢复（时间跳跃测试 + 真实 kill -9 测试都覆盖）：worker 消失后，别的 worker 靠历史重放接手，已完成的活动不重跑。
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

## 真实进程 kill 测试（`tests/e2e/`，3 条）
独立于时间跳跃环境：`WorkflowEnvironment.start_local(port=3441)` 拉起真实 `temporal server start-dev`（temporalio 自动下载，本机实测 `temporal version 1.10.2 (Server 1.32.3, UI 2.56.4)`，arm64），worker 是 `multiprocessing` spawn 出的独立 OS 进程，用 `os.kill(pid, SIGKILL)` 杀。副作用写文件，进程死后仍在。
| 场景 | 期望 | 对照 |
|---|---|---|
| 等审批时 kill -9 worker，另起新 worker 后 approve | collect 1 次、publish 1 次 | - |
| 发布副作用已落盘、回执前 kill -9（`start_to_close`=3s，新 worker 重试） | publish 1 次 | `use_idempotency_key=False` -> publish 2 次 |
```bash
uv run pytest -q tests/e2e        # 单独跑，约 85 秒（含首次下载与 3 秒超时）；默认 `uv run pytest` 也会跑
uv run pytest -q -m "not e2e"     # 只跑时间跳跃的快测试
```
实测（2026-12-15）：`3 passed in 84.16s`；全量 `13 passed in 42.14s`（二次运行，已缓存 dev server）。端口可用环境变量 `E2E_TEMPORAL_PORT` 改。

## LangGraph 对照（`compare/`）
版本：langgraph 1.3.3、langgraph-checkpoint-sqlite 3.2.0（2026-12-15 `uv add --group compare` 解析到的最新稳定版）。同一流程的实现 `compare/langgraph_flow.py`，实验 `uv run --group compare python -m compare.run_experiment`，行数 `bash compare/count_loc.sh`。

实验结果（2026-12-15，本机）：
| 场景 | collect 次数 | publish 次数 |
|---|---|---|
| A 审批暂停后进程退出，新进程用同一 thread_id 恢复 | 1 | 1 |
| B 发布副作用落盘后 kill -9，再恢复，自建幂等键 | 1 | 1 |
| B 同上，无幂等键（对照） | 1 | 2 |

| 维度 | Temporal（本目录） | LangGraph + SQLite checkpointer |
|---|---|---|
| 恢复语义 | 事件历史重放，已完成的活动不重跑；崩溃的活动按重试策略自动再派发，无需人工触发 | 每个 super-step 结束写 checkpoint；崩溃后需要调用方自己用同一 thread_id 再调用 `invoke` 才会继续，从最后一个完整 checkpoint 起，未完成的节点整个重跑（实验 B 即如此） |
| 幂等 | 要自己保证（下游按键去重），键用 workflow_id；实验证明去掉键会发 2 次 | 同样要自己保证；框架不提供（实验 B 对照也是 2 次），且「重跑节点」是常态 |
| 人工审批 | signal + `wait_condition`（带超时），等待期间不占进程、可跨 worker | `interrupt()` + `Command(resume=...)`，invoke 返回后进程可直接退出；超时要自己在调用方外部实现（实验里未做） |
| 重试 / 超时 | 活动级 RetryPolicy 与 start_to_close，实测在本目录 10 条测试里 | 节点 `RetryPolicy` 实验里配置了但未测故障；`add_node(timeout=...)` / `step_timeout` 存在，未实测 |
| 运维依赖 | 需要 Temporal 服务（开发用 `start-dev`，生产需集群与持久化）加 worker | 只有一个 SQLite 文件（或 Postgres），无独立服务；但没有内置的调度、可见性 UI |
| 代码量 | 业务代码 121 行有效行（workflow 60），含审批超时、signal、query、选项 | langgraph_flow.py 66 行有效行，不含审批超时、signal/query（`compare/count_loc.sh`，去掉空行与纯注释） |

代码量不是等价功能下的对比（LangGraph 版没有审批超时、重试故障测试），仅作规模参考。

## 未做 / 未验证
- 没有接真实岗位库或真实下游（Issue #44 的「接真实数据源」仍未做）。
- 实验 B 的 LangGraph 对照只跑单次；未做重复次数统计。LangGraph 的重试、节点超时、审批超时未做故障注入。
- 真实 kill 测试在 macOS arm64 本机跑；Linux 未跑。
- 没有设计性能数字，README 不含基准。

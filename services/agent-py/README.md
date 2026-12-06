# services/agent-py

M5 求职 Agent（Python 3.12，uv）。本阶段（Issue #4）：function calling 主循环、MCP 工具、关键词 RAG。

## 结构
- `src/jobpulse_agent/tools.py`：三个工具，直接查 `jobs` 表（`migrations/0001_jobs.sql`），只看 `online` 岗位。
  - `search_jobs(query, source?, city?, limit?)`：关键词检索版 RAG——`to_tsvector('simple', 标题+职责+要求)` 全文检索按 `ts_rank` 排序，`ILIKE` 兜底前缀/符号类查询。
  - `read_jd(key)`：读 JD 全文。
  - `skill_trends(skills, source?)`：每个技能词按词边界（大小写不敏感）匹配的在线岗位数，降序。
- `src/jobpulse_agent/mcp_server.py`：用官方 `mcp` Python SDK（2.x，`MCPServer`）以 stdio 暴露上述工具。
- `src/jobpulse_agent/llm.py`：`LLMClient` 协议（与供应商无关的消息格式）+ 默认 `AnthropicLLM`。
- `src/jobpulse_agent/agent.py`：`Agent.run(question)`：调 LLM → 执行工具 → 回灌结果，直到不再调用工具或达到 `max_steps`；回答末尾附「引用」：回答里提到的岗位 key + url（没提到时附检索到的前 5 个）。

## 环境变量
| 变量 | 说明 |
|---|---|
| `JOBPULSE_PG_DSN` | Postgres 连接串（例：`postgresql://jobpulse:jobpulse-dev@localhost:5432/jobpulse`） |
| `JOBPULSE_AGENT_MODEL` | 模型 id，默认 `claude-sonnet-5-5` |
| `ANTHROPIC_API_KEY` | 由 Anthropic SDK 自己读取；本仓库代码与测试都不读它 |

## 运行
```bash
uv sync
JOBPULSE_PG_DSN=... uv run jobpulse-agent-mcp   # stdio MCP server
```

## 测试
```bash
uv run ruff check . && uv run ruff format --check .
JOBPULSE_PG_DSN=... uv run pytest -q   # 没设 DSN 时数据库相关用例 skip
```
测试里 LLM 全部是脚本化 mock，不调用真实 API。`tests/test_e2e.py` 是多步任务端到端：mock LLM 依次 搜岗位 → 读 JD → 查技能趋势 → 汇总，跑在真实 Postgres 上（本地用 `make up` 的 compose PG，CI 用 postgres service）。

## 检索模式（Issue #7）
`tools.search_jobs(conn, query, mode=...)`：`keyword`（默认，行为不变）/ `vector` / `hybrid`（关键词与向量各取 max(5×limit, 50) 条候选，RRF k=60 融合）。
vector / hybrid 需要传 `embedder`：`retrieval.E5Embedder()` 默认加载 `intfloat/multilingual-e5-small`（CPU，384 维），需 `uv sync --extra ml`；权重进 HuggingFace 缓存，不进仓库。
向量存 `job_embeddings`（`migrations/0004_job_embeddings.sql`，需要 pgvector，compose 已改用 `pgvector/pgvector:pg16`），`retrieval.index_jobs()` 幂等，JD 变了按 md5 重算。
MCP 工具目前仍只暴露关键词模式。评测见 `eval/RETRIEVAL.md`。

## 未做（后续 Issue）
重排、MCP 暴露向量模式、简历匹配、创建订阅（需用户确认）、eval harness、tracing、token 预算与限流。

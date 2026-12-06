# AGENTS.md：JobPulse 开发流程

> 参考 SuperCard 的流程：GitHub Issue 是唯一的任务状态源，agent 按优先级自动循环取任务。

## 任务状态源：GitHub Issues
- 每个任务一个 Issue，标签 `phase:P*` + `area:*`。总进度看 #20（tracking）。
- 状态语义：open 且没有 `needs-user` / `blocked` = 可执行；closed = 已完成。
  - `needs-user`：等用户决策或用户侧操作（机器访问、提交外部 PR）。
  - `blocked`：等仓库内的依赖（比如阶段 1 依赖阶段 0）。
- 本地文档只写目标、范围、验收标准，**不记进度**（不维护 checkbox）。
- 新任务先建 Issue，再动手。

## 分支与合并
- 分支 `issue-<N>-<简称>`，一个 Issue 一个 PR，PR 正文独立成行写 `Closes #<N>`（数字后面不加括号或说明）。
- squash 合并时，合并提交信息里也要有这一行；**合并后核对 Issue 是否已关闭**；没自动关闭时不要手动关，在 Issue 里评论收口 PR 并告诉用户。只完成一部分时用 `Refs #<N>`，在 Issue 里评论剩余项，保持 open。
- `git add <文件名>`，禁止 `git add -A` / `git add .` / `git commit -a`。提交信息用中文，例如「feat: …」「fix: …」「docs: …」。

## 自动循环（Progress Loop）
1. 取下一个可执行 Issue：先按阶段（P0 → P6），同阶段按依赖顺序；跨仓库的作品集任务（SuperCard / Nerv / Mira / Thermoptic）和本仓库任务互不阻塞，可以并行。
2. 先写失败测试，再做最小安全改动。
3. 开发中只跑相关测试；收尾跑一次该服务的全量检查（lint、类型、测试）。重测试先拿锁：`until mkdir ~/.claude/state/heavy.lock 2>/dev/null; do sleep 20; done; trap 'rmdir ~/.claude/state/heavy.lock' EXIT; <命令>`。
4. 提交 → 推送分支 → 开 PR（`Closes #N`）→ CI 绿 → 合并 → 核对 Issue 已关闭。
5. 在 Issue 里评论：做了什么、验证证据（命令 + 结果）、没验证的部分。
6. 自动进入下一个 Issue。阶段完成不是停止条件；只有全部 Issue 都是 `needs-user` / `blocked` 或已关闭时才停。

## 停止条件（只有这些情况才找用户）
- 需要线上操作（目标机部署、改 DNS、开端口）：先出脚本 + 回滚方案，标 `needs-user`。
- 需要凭据、付费、或以用户身份对外提交（外部开源 PR）。
- 需求有歧义且影响架构。

## 并行规则
- 互不重叠的服务目录可以并行（每个 agent 一个 worktree，放在 `../jobpulse-wt/<名>`）。
- `contracts/` 改动串行：先冻结契约，再并行实现各服务。
- 每个 agent 用不同端口段；后台进程只停自己的（按 PID），不用 pkill / killall，结束前确认端口已释放。

## 质量与数据规则
- 仓库内不出现真实 IP、域名、令牌（示例用 example.org / 203.0.113.x）；配置走环境变量 / Secret。
- tt-job-watch 的备份只读使用，数据文件不进仓库。
- README 与简历里的数字只能来自 `bench/`、`eval/` 里可复现的脚本输出；没测过的写“未测”。
- 所有镜像必须支持 linux/arm64。

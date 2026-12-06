# 并行任务队列

> 就绪的任务按顺序派发；同一仓库同一批文件同时只给一个 agent。完成后勾选并写上分支/提交。

## JobPulse（本仓库）
- [ ] 阶段 0：仓库骨架 + 事件契约 + 本地 compose（Kafka/Postgres/Redis/MinIO）+ CI 骨架 + tt-job-watch 备份导入脚本（进行中）
- [ ] 阶段 1.1 Go 采集调度 + worker（依赖阶段 0）
- [ ] 阶段 1.2 Java 订阅/通知服务（依赖阶段 0）
- [ ] 阶段 1.3 Agent 基础（Python，依赖阶段 0）
- [ ] 阶段 1.4 前端骨架（依赖阶段 0）

## 其他仓库（彼此独立，可与 JobPulse 并行）
- [ ] C Nerv：接入 nerv-retrieval-proto 作记忆层 + agent eval 集
- [ ] B SuperCard：威胁模型文档、审计日志、测试/迁移/代码量精确统计
- [ ] D Mira：首帧时间、卡顿率、内存指标的自动化测量
- [ ] E Thermoptic：parity 覆盖率数字 + Go vs Rust 基准（可选）
- [ ] 开源：刷新 PR 状态；PyTorch addbmm MPS 的 issue/PR 准备好交用户提交

## 用户负责
- [ ] Oracle 机器恢复访问（部署前）

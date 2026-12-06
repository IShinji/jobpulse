# 贡献约定

## 分支与 PR
- 一个任务 = 一个 Issue = 一个分支 `issue-<编号>-<简称>` = 一个 PR，正文写 `Closes #N`；只完成一部分写 `Refs #N`。
- 不直接往 `main` 推功能改动；合并后删分支。

## 开发流程
1. **先写失败测试**，确认它红，再写实现让它绿。
2. 只跑与改动相关的测试；全量测试在收尾时跑一次。
3. 提交前看 `git status --short` 与 `git diff --cached --stat`。

## 提交
- 一律 `git add <文件名>` 逐个添加，**禁止** `git add -A`、`git add .`、`git commit -a`。
- 提交信息用中文，格式 `<类型>: <说明>`，类型如 `feat` / `fix` / `docs` / `test` / `chore` / `ci`。

## 安全
- 仓库内不出现真实 IP、域名、令牌、UUID；示例用 `example.org`、`203.0.113.x`。
- 配置走环境变量 / Secret；数据文件（SQLite 备份等）不入库。

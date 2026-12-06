# subscription-java 安全与隐私

范围：简历 PII 脱敏、敏感字段应用层加密、敏感数据访问审计（Issue #17）。

## 威胁模型（简表）

| 威胁 | 场景 | 缓解 | 残余风险 |
|---|---|---|---|
| 数据库泄露 / 备份外流 | 拿到 `resumes` 表或 dump | 简历以 AES-256-GCM 密文落库（`v1:<keyId>:<iv+ct>`），密钥不在库里 | 密钥和库同时泄露则无效 |
| 落库内容本身含 PII | 用户粘贴的简历带邮箱/电话/地址 | 落库前 `PiiRedactor` 脱敏，原文不保存 | 正则启发式，可能漏报（见限制） |
| 日志泄露 PII | 日志被集中收集、多人可读 | logback 全局把 `%m/%msg/%message` 换成 `MaskingConverter` | 异常堆栈（`%wEx`）和 MDC 不经过脱敏 |
| 越权读取他人数据 | 改 URL 里的用户 id | 简历/审计接口固定 `/api/me/*`，只用 JWT `sub`，没有可传入的用户 id | JWT 密钥泄露可伪造任意用户 |
| 篡改密文或 key id | 直接改库 | GCM 认证标签 + key id 进 AAD，解密失败即报错 | 能整行替换为同一用户自己的旧密文（无版本绑定） |
| 抹掉访问痕迹 | 有库写权限的人删审计 | `access_audit` 触发器拒绝 UPDATE/DELETE/TRUNCATE | 表 owner/超级用户可删触发器；需库权限分离 |

## 密钥管理

- `FIELD_KEYS`：`id:base64(32 字节),id2:base64(...)`；`FIELD_ACTIVE_KEY_ID`：新写入用哪把。由环境变量 / Secret 注入，不进仓库。
- `application.yml` 里的默认值是公开的开发假密钥（解码为 `dev-only-field-key-not-secret-00`），**部署必须覆盖**。
- 生成：`openssl rand -base64 32`。
- 轮换：① 追加新密钥 `k2`，`FIELD_ACTIVE_KEY_ID=k2`，旧 `k1` 保留；② 新写入自动用 k2，旧数据仍可读；③ 需要全部换新时，逐行读出再写回（`FieldCipher.needsRotation` 判断）；④ 确认没有 `v1:k1:` 前缀后再移除 k1。批量重加密脚本尚未提供。
- 启动校验：密钥非 32 字节、active id 不存在、格式错误都会启动失败。

## 访问审计

- 表 `access_audit`（`migrations/0006_privacy.sql`）：actor、subject、action（READ/WRITE/DELETE）、resource、时间。只追加。
- 写入点：`PUT /api/me/resume`（WRITE）、`GET /api/me/resume`（READ）。
- 查询：`GET /api/me/audit` 只返回 subject 是本人的记录（最近 500 条）。

## 已知限制

- **邮箱未加密**：`users.email` 用于登录查询且有唯一约束，随机 IV 的 GCM 密文无法等值查询；要加密需加 HMAC 盲索引列，未做。
- 脱敏是正则启发式：覆盖常见邮箱、中国大陆手机/座机、北美电话、带“省/市…路/街…号”的中文地址、英文门牌街道地址；不覆盖姓名、身份证号、只有小区名的地址、其他国家号码格式。
- 脱敏不可逆：用户拿回的是脱敏后的文本，这是有意的数据最小化。
- 审计与业务写入在同一事务；读取审计（`GET /api/me/audit`）本身不记审计。
- 订阅的 `target`（webhook URL / 邮箱）未加密、未脱敏。
- 没有删除简历接口（审计 action 预留 DELETE）。

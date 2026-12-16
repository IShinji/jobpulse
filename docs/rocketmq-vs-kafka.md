# 通知出站：RocketMQ 与 Kafka 对照（Issue #48）

范围：只替换「通知 outbox → 出站 → 投递」这条链；`job_changed` 入站仍是 Kafka。切换：`SPRING_PROFILES_ACTIVE=rocketmq`，并设 `ROCKETMQ_NAMESRV`（默认 `localhost:9876`）。默认（不带 profile）完全是原 Kafka 路径。

## 实现位置（services/subscription-java/src/main/java/dev/jobpulse/subscription）
- `outbox/OutboxPublisher`：出站接口；`outbox/KafkaOutboxPublisher`（`!rocketmq`）与 `rocketmq/RocketMqOutboxPublisher`（`rocketmq`）。`OutboxRelay` 只依赖接口，仍是「FOR UPDATE SKIP LOCKED 取行 → 发送确认 → 标记 published_at」，outbox 语义不变。
- 投递：Kafka 为 `delivery/NotificationDeliveryListener`（`!rocketmq`）；RocketMQ 为 `rocketmq/RocketMqDeliveryConsumer`。两者共用 `NotificationDeliveryService`（已 SENT 则跳过 = 幂等；attempts、last_error、markFailed 同一套）。

## 对照
| 维度 | Kafka（现有） | RocketMQ（本实现） |
|---|---|---|
| 语义 | at-least-once（outbox 至少一次 + 手动按记录提交） | 同：同步发送要求 SEND_OK，失败整批回滚下轮重发；消费端按 notification_id 幂等 |
| 顺序 | 同键同分区有序（键=通知 id） | 发送时按 key 哈希选队列（MessageQueueSelector），同 key 同队列；消费用并发模式，不保证有序（通知之间无顺序依赖）。要严格有序需改 MessageListenerOrderly，会降低吞吐且失败时阻塞该队列 |
| 重试 | DefaultErrorHandler，FixedBackOff，间隔可配（`retry.backoff-ms`） | 返回 RECONSUME_LATER 由 broker 按延迟级别重投；本实现固定延迟级别 1（1 秒），间隔不可任意配，只能取 broker 的延迟级别表（默认 1s/5s/10s/30s…） |
| 死信 | 应用侧发到 `<topic>.DLT`，保留键和异常头 | 应用侧发到 `<topic>_DLT`（主题名不能含点，故 `.`→`_`），异常信息放 user property。RocketMQ 自带 `%DLQ%<group>`（超过 maxReconsumeTimes 自动进入），本实现没用它，原因：要在进死信的同时把通知标 FAILED，应用侧处理更直接，也与 Kafka 路径对称 |
| 不可重试错误 | 解析失败、IllegalArgument 直接进死信 | 同 |
| 事务消息 | 无（靠 outbox 保证 DB 与消息一致；Kafka 事务用于 consume-transform-produce） | 有半事务消息 + 回查，可替代 outbox 表；本实现不用，保持 outbox 语义可对照（只做了文档对照，未实现） |
| 主题管理 | KafkaAdmin.NewTopics 启动时建 | 应用不建主题，需预建业务主题、`_DLT` 和重试主题 `%RETRY%<消费组>`（`mqadmin updateTopic`）。消费者订阅不存在的主题拿不到路由，重试主题不预建则首次重试要等路由刷新（见下「时间问题」） |
| 运维 | KRaft broker（测试用 apache/kafka:3.9.0） | NameServer + Broker 两个进程；客户端需能连到 broker 通告的地址（brokerIP1），容器化时要固定端口映射；测试里 broker 监听 3481 并通告 127.0.0.1:3481 |

## 版本（2026-12-15 查询）
- 客户端 `org.apache.rocketmq:rocketmq-client:5.5.1`（Maven Central 最新稳定版），使用 remoting 客户端（DefaultMQProducer / DefaultMQPushConsumer），不是 gRPC 的 rocketmq-client-java。
- 测试镜像 `apache/rocketmq:5.5.0`（`docker manifest inspect` 含 linux/arm64 与 amd64；5.5.1 镜像当天不存在）。

## 测试与验证
测试：`RocketMqDeliveryIT`（Testcontainers：NameServer + Broker + Postgres + Kafka，`@ActiveProfiles("rocketmq")`）。
命令：`DOCKER_HOST=unix://$HOME/.orbstack/run/docker.sock TESTCONTAINERS_HOST_OVERRIDE=localhost ./gradlew cleanTest test --tests '*RocketMqDeliveryIT'`
- 端到端（Kafka 事件 → 通知 → outbox → RocketMQ → SENT，只发送一次）
- 重复投递幂等（同一通知再发两次，发送器仍只调用 1 次、attempts=1）
- 失败重试 3 次后标 FAILED 并进 `_DLT`
- 不可解析消息直接进 `_DLT`

对照实验（红灯检查，临时改动已还原）：
- 去掉 `NotificationDeliveryService.deliver` 里「已 SENT 则跳过」→ `redeliveredMessageIsIdempotent` 失败。
- 把 RECONSUME_LATER 重试改成立刻进死信 → `failingDeliveryIsRetriedThenMarkedFailedAndDeadLettered` 失败（attempts 不是 3）。

## 测试里两个耗时/失败现象的根因（已查明，2026-12-15 本机）
1. 「TBW102 自动建主题不可用」：不是配置问题（`autoCreateTopicEnable=true` 有效，TBW102 存在）。broker 日志出现 boot success 之后，向 NameServer 注册还要几秒（手动测 TBW102 约 4 秒后才出现；测试里等到 clusterList 出现 broker 约 16 秒）。此前这段时间里 `mqadmin updateTopic` 输出 "[error] Make sure the specified clusterName exists" 却以退出码 0 返回，主题其实没建出来，我当时只判了退出码。现在测试先等 clusterList 含 broker 再建主题，并检查输出含 success。
2. 「DLT 消费者收消息 30-56 秒」：根因是上面那次静默失败，DLT 主题不存在，消费者日志反复 "No topic route info" / "the topic not exist"，要等 30 秒路由刷新 + 20 秒 rebalance 才分到队列。修复后首条 DLT 消息在写入 broker 后 2-8 毫秒到达，`undecodable` 用例 0.7 秒（修复前 54 秒）。
3. 同类的第三处：重试主题 `%RETRY%<消费组>` 首次发送时才自动创建，消费者要等路由刷新才能收到重试。对照实验只改一个变量（测试里预建该重试主题）：`failingDelivery...` 用例 40.5 秒 → 2.3 秒（单次测量，各一次运行，不是统计）。
结论：生产部署也应预建三类主题，不依赖自动建主题。

4. 测试稳定性（连续复跑，每次 cleanTest）：
   - 固定端口 3481 会撞上上一轮尚未回收的容器（`port is already allocated`，连跑 5 次里 2 次整个类初始化失败）；已改成 3481-3489 里第一个空闲端口。
   - 修复后连续完整跑该 IT 类约 30 次，无失败；`failingDelivery...` 稳定 2.2-2.6 秒，`flows` 0.3-0.5 秒，`redelivered` 4.1-4.4 秒（4 秒是测试里固定的 sleep）。
   - 偶发 28 秒的根因（已抓到逐环节时间戳）：测试用的 push 消费者（DefaultMQPushConsumer）收消息偶发晚约 27 秒。慢的那次：消息写入 broker 的 store 时间与测试消费者收到的时间相差 27.3 秒（store=…080736，recv=…108051），而同一时间段里该消费者 3 个队列从分配完成起一直没有变化（每 100 毫秒采样队列集合，只变化一次）。所以不是 rebalance，也不是主题/路由，也不是 ConsumeFromWhere（已是 FIRST_OFFSET）；是 push 消费者对这个队列的拉取请求没有被新消息及时唤醒（长轮询侧），为什么没唤醒未再深究，只有这一次完整证据。同一次运行里下一个队列上的消息是 2 毫秒送达，说明问题是单队列的拉取，不是整个消费者。
   - 修法：测试用的 DLT 消费者改成 DefaultLitePullConsumer，手动 assign 全部 3 个队列、从 offset 0 读、短轮询（poll 200 毫秒）。改后连续整类复跑 20 次，0 失败；各用例耗时：undecodable 0.57-0.76 秒，flows 0.37-0.50 秒，failing 2.33-2.54 秒，redelivered 4.23-4.36 秒（含测试里固定 sleep 4 秒）；没再出现 20 秒以上。改前同样做法约 15 次里抓到 1 次 27.9 秒，所以 20 次无慢点只是「这个现象没再出现」的证据，不是统计证明。
   - 注意：应用里的 RocketMqDeliveryConsumer 仍是 push 消费者，同样的单队列拉取延迟理论上也可能发生；本轮没有在应用消费者上观察到（它走的用例都在毫秒到秒级），但也没有专门验证。

## 数字
吞吐、延迟、资源占用：未测（没有可复现的压测脚本）。上面的用例耗时是单次运行的测试日志数字，不是性能结论。

5. 全量套件偶发 31 秒失败的真正根因（后续复查，推翻了上面第 4 点中「push 消费者拉取没被唤醒」作为唯一原因的说法）：
   - 现象：`./gradlew test` 全量运行时 `failingDelivery...` 约 31 秒失败（DLT 列表为空），8 次里 4 次；只跑 `*RocketMqDeliveryIT` 单类则 20 次 0 失败。
   - 证据：失败那次的测试日志里，rocketmq profile 的 JVM 中出现了 Kafka 投递监听线程（`-delivery-0-C-1`）处理失败并进 Kafka 死信的日志。RocketMqDeliveryIT 因 profile 与属性不同是第二个 Spring 上下文，同 JVM 里缓存着的 Kafka 上下文还活着，两者抢同一个 job_changed 事件；Kafka 上下文抢到就走 Kafka 路径，RocketMQ 的 DLT 自然收不到。
   - 修法：RocketMqDeliveryIT 放进独立的 Gradle Test 任务 `rocketmqTest`（独立 JVM），`test` 任务排除它，`check` 依赖两者。修后连续 5 次「test + rocketmqTest」全量 BUILD SUCCESSFUL，共 35 个测试 0 失败。
   - 没做：没有把修前的全量做成可复现的对照脚本；Kafka 上下文抢事件这一步是由日志与「单类不失败、全量失败」推断，没有给抢事件的那条路径加专门断言。

package dev.jobpulse.subscription;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import com.google.protobuf.Timestamp;
import dev.jobpulse.subscription.outbox.OutboxPublisher;
import java.time.Duration;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CopyOnWriteArrayList;
import jobpulse.v1.JobChangedOuterClass.JobChangeType;
import jobpulse.v1.JobChangedOuterClass.JobChanged;
import jobpulse.v1.JobOuterClass.Job;
import jobpulse.v1.NotificationOuterClass.Notification;
import jobpulse.v1.NotificationOuterClass.NotificationStatus;
import org.apache.rocketmq.client.consumer.DefaultMQPushConsumer;
import org.apache.rocketmq.client.consumer.listener.ConsumeConcurrentlyStatus;
import org.apache.rocketmq.common.consumer.ConsumeFromWhere;
import org.apache.rocketmq.common.message.MessageExt;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.containers.Network;
import org.testcontainers.containers.wait.strategy.Wait;
import org.testcontainers.images.builder.Transferable;

/**
 * profile=rocketmq：job_changed 仍走 Kafka 入站，通知 outbox → RocketMQ → 投递。
 * Broker 用固定宿主端口（3481-3489 里第一个空闲的）并把自己通告为 127.0.0.1:<端口>，客户端才能从宿主机连上。
 */
@ActiveProfiles("rocketmq")
class RocketMqDeliveryIT extends IntegrationTestBase {
    static final String IMAGE = "apache/rocketmq:5.5.0"; // 有 linux/arm64；5.5.1 镜像尚未发布（2026-12-15 查询）
    static final int BROKER_PORT = freePort(); // 固定端口会撞上上一轮尚未被回收的容器（实测 "port is already allocated"）

    static int freePort() {
        for (int p = 3481; p < 3490; p++) {
            try (var ss = new java.net.ServerSocket(p)) { return p; } catch (java.io.IOException ignored) { }
        }
        throw new IllegalStateException("3481-3489 无空闲端口");
    }
    static final Network NET = Network.newNetwork();
    static final GenericContainer<?> NAMESRV = new GenericContainer<>(IMAGE).withNetwork(NET).withNetworkAliases("namesrv")
            .withCommand("sh", "mqnamesrv").withExposedPorts(9876)
            .withEnv("JAVA_OPT_EXT", "-Xms128m -Xmx256m")
            .waitingFor(Wait.forLogMessage(".*boot success.*", 1));
    static final GenericContainer<?> BROKER = new GenericContainer<>(IMAGE).withNetwork(NET)
            .withCopyToContainer(Transferable.of("brokerClusterName=DefaultCluster\nbrokerName=broker-a\nbrokerId=0\n"
                    + "brokerIP1=127.0.0.1\nlistenPort=" + BROKER_PORT + "\nautoCreateTopicEnable=true\n"
                    + "deleteWhen=04\nfileReservedTime=48\nbrokerRole=ASYNC_MASTER\nflushDiskType=ASYNC_FLUSH\n"), "/home/rocketmq/broker.conf")
            .withCommand("sh", "mqbroker", "-n", "namesrv:9876", "-c", "/home/rocketmq/broker.conf")
            .withEnv("JAVA_OPT_EXT", "-Xms256m -Xmx512m")
            .withCreateContainerCmdModifier(c -> c.getHostConfig().withPortBindings(
                    new com.github.dockerjava.api.model.PortBinding(
                            com.github.dockerjava.api.model.Ports.Binding.bindPort(BROKER_PORT),
                            new com.github.dockerjava.api.model.ExposedPort(BROKER_PORT))))
            .withExposedPorts(BROKER_PORT)
            .waitingFor(Wait.forLogMessage(".*boot success.*", 1));

    static {
        NAMESRV.start();
        BROKER.start();
        // 主题像生产一样预先建好：消费者订阅不存在的主题拿不到路由，应用也不该有建主题权限。
        // 「boot success」日志之后 broker 还要约 3-10 秒才向 NameServer 注册；此时 updateTopic 打印
        // "[error] Make sure the specified clusterName exists" 却仍以退出码 0 返回（实测），主题其实没建，
        // 默认主题 TBW102 也要等注册后才有路由。所以先等集群出现，再建，并检查输出含 success。
        long t0 = System.currentTimeMillis();
        try {
            while (!BROKER.execInContainer("sh", "mqadmin", "clusterList", "-n", "namesrv:9876").getStdout().contains("broker-a")) {
                if (System.currentTimeMillis() - t0 > 90_000) throw new IllegalStateException("broker 90 秒内未注册到 NameServer");
                Thread.sleep(500);
            }
            for (String t : new String[] {"jobpulse_notifications", "jobpulse_notifications_DLT", "%RETRY%subscription-java-delivery-mq"}) {
                var res = BROKER.execInContainer("sh", "mqadmin", "updateTopic", "-n", "namesrv:9876", "-c", "DefaultCluster", "-t", t, "-r", "3", "-w", "3");
                if (!res.getStdout().contains("success")) throw new IllegalStateException("建主题失败: " + t + res.getStdout() + res.getStderr());
            }
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    @DynamicPropertySource
    static void mq(DynamicPropertyRegistry r) {
        r.add("jobpulse.rocketmq.name-server", () -> NAMESRV.getHost() + ":" + NAMESRV.getMappedPort(9876));
    }

    @Autowired KafkaTemplate<String, byte[]> kafka;
    @Autowired JdbcTemplate jdbc;
    @Autowired OutboxPublisher publisher;
    @Autowired dev.jobpulse.subscription.rocketmq.RocketMqDeliveryConsumer mqConsumer;

    /** 应用侧消费者分到队列后才开始测（否则第一个用例会多等一轮 20 秒定时 rebalance）。 */
    @org.junit.jupiter.api.BeforeEach
    void waitAssigned() {
        await().atMost(Duration.ofSeconds(60)).until(mqConsumer::assigned);
    }

    static DefaultMQPushConsumer dltConsumer;
    static final List<Notification> DLT = new CopyOnWriteArrayList<>();
    static final List<byte[]> DLT_RAW = new CopyOnWriteArrayList<>();

    @BeforeAll
    static void startDltConsumer() throws Exception {
        dltConsumer = new DefaultMQPushConsumer("test-dlt-" + UUID.randomUUID());
        dltConsumer.setNamesrvAddr(NAMESRV.getHost() + ":" + NAMESRV.getMappedPort(9876));
        dltConsumer.setVipChannelEnabled(false);
        dltConsumer.setConsumeFromWhere(ConsumeFromWhere.CONSUME_FROM_FIRST_OFFSET);
        dltConsumer.subscribe("jobpulse_notifications_DLT", "*");
        dltConsumer.registerMessageListener((List<MessageExt> msgs, org.apache.rocketmq.client.consumer.listener.ConsumeConcurrentlyContext c) -> {
            for (MessageExt m : msgs) {
                DLT_RAW.add(m.getBody());
                try { DLT.add(Notification.parseFrom(m.getBody())); } catch (Exception ignored) { }
            }
            return ConsumeConcurrentlyStatus.CONSUME_SUCCESS;
        });
        dltConsumer.start();
        // 新消费组的首次 rebalance 常因 broker 还没收到心跳而分不到队列，要等 20 秒一次的定时 rebalance；
        // 这里等到真的分到队列（3 个队列）再开始发消息，否则首条 DLT 消息会多等约 23 秒（实测）。
        await().atMost(Duration.ofSeconds(60)).until(() -> dltConsumer.getDefaultMQPushConsumerImpl()
                .getRebalanceImpl().getProcessQueueTable().size() >= 1);
        await().atMost(Duration.ofSeconds(60)).until(() -> dltConsumer.getDefaultMQPushConsumerImpl().getRebalanceImpl().getProcessQueueTable().size() >= 3);
    }

    @AfterAll
    static void stopDltConsumer() {
        if (dltConsumer != null) dltConsumer.shutdown();
    }

    UUID subscription(String keyword, int channel, String target) {
        UUID user = UUID.randomUUID();
        jdbc.update("INSERT INTO users (user_id, email, password_hash) VALUES (?, ?, 'x')", user, user + "@example.org");
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO subscriptions (subscription_id, user_id, keywords, channel, target) VALUES (?, ?, ARRAY[?], ?, ?)",
                id, user, keyword, channel, target);
        return id;
    }

    void sendEvent(String eventId, String title) throws Exception {
        Job job = Job.newBuilder().setKey("ByteDance:" + eventId).setSource("ByteDance").setTitle(title).setOnline(true).build();
        JobChanged e = JobChanged.newBuilder().setEventId(eventId).setJobKey(job.getKey())
                .setChangeType(JobChangeType.JOB_CHANGE_TYPE_CREATED)
                .setOccurredAt(Timestamp.newBuilder().setSeconds(1_800_000_000L)).setJob(job).build();
        kafka.send("jobpulse.job_changed", e.getJobKey(), e.toByteArray()).get();
    }

    List<Notification> sentFor(String eventId) {
        return SENT.stream().filter(n -> n.getEventId().equals(eventId)).toList();
    }

    int status(UUID sub) {
        return jdbc.queryForObject("SELECT status FROM notifications WHERE subscription_id = ?", Integer.class, sub);
    }

    @Test
    void notificationFlowsThroughRocketMqAndIsDeliveredOnce() throws Exception {
        String kw = "mq" + UUID.randomUUID().toString().substring(0, 6);
        UUID sub = subscription(kw, 2, "https://hooks.example.org/ok");
        String eventId = "evt-" + UUID.randomUUID();
        sendEvent(eventId, "Engineer " + kw);

        await().atMost(Duration.ofSeconds(60)).untilAsserted(
                () -> assertThat(status(sub)).isEqualTo(NotificationStatus.NOTIFICATION_STATUS_SENT_VALUE));
        assertThat(sentFor(eventId)).hasSize(1);
    }

    @Test
    void redeliveredMessageIsIdempotent() throws Exception {
        String kw = "idem" + UUID.randomUUID().toString().substring(0, 6);
        UUID sub = subscription(kw, 2, "https://hooks.example.org/ok");
        String eventId = "evt-" + UUID.randomUUID();
        sendEvent(eventId, kw);
        await().atMost(Duration.ofSeconds(60)).untilAsserted(
                () -> assertThat(status(sub)).isEqualTo(NotificationStatus.NOTIFICATION_STATUS_SENT_VALUE));
        Notification n = sentFor(eventId).get(0);

        // 模拟 outbox 至少一次造成的重复：同一条通知再发两次。
        publisher.publish("jobpulse.notifications", n.getNotificationId(), n.toByteArray());
        publisher.publish("jobpulse.notifications", n.getNotificationId(), n.toByteArray());
        Thread.sleep(4000);

        assertThat(sentFor(eventId)).hasSize(1);
        assertThat(jdbc.queryForObject("SELECT attempts FROM notifications WHERE subscription_id = ?", Integer.class, sub)).isEqualTo(1);
    }

    @Test
    void failingDeliveryIsRetriedThenMarkedFailedAndDeadLettered() throws Exception {
        String kw = "mqfail" + UUID.randomUUID().toString().substring(0, 6);
        UUID sub = subscription(kw, 2, FAILING_TARGET);
        String eventId = "fail-" + UUID.randomUUID();
        sendEvent(eventId, kw);

        await().atMost(Duration.ofSeconds(60)).untilAsserted(
                () -> assertThat(status(sub)).isEqualTo(NotificationStatus.NOTIFICATION_STATUS_FAILED_VALUE));
        assertThat(jdbc.queryForObject("SELECT attempts FROM notifications WHERE subscription_id = ?", Integer.class, sub)).isEqualTo(3);
        await().atMost(Duration.ofSeconds(30)).untilAsserted(
                () -> assertThat(DLT).anyMatch(n -> n.getEventId().equals(eventId)));
    }

    @Test
    void undecodableMessageGoesStraightToDeadLetter() throws Exception {
        byte[] poison = {(byte) 0xff, 0x01, 0x02, (byte) (System.nanoTime() & 0x7f)};
        publisher.publish("jobpulse.notifications", "poison-" + UUID.randomUUID(), poison);
        await().atMost(Duration.ofSeconds(30)).untilAsserted(
                () -> assertThat(DLT_RAW).anyMatch(b -> java.util.Arrays.equals(b, poison)));
    }
}

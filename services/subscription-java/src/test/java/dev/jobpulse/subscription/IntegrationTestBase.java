package dev.jobpulse.subscription;

import dev.jobpulse.subscription.delivery.NotificationSender;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import jobpulse.v1.NotificationOuterClass.Notification;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.context.annotation.Primary;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;
import org.testcontainers.kafka.KafkaContainer;

/**
 * 所有集成测试必须共用同一个 Spring 上下文（注解都放在这里，子类不要再加）：
 * 否则会有两个上下文的监听器加入同一 consumer group、互相触发 rebalance，重试测试偶发失败（实测）。
 * 单例容器：所有集成测试共享一套真实 Postgres + Kafka（两个镜像都有 linux/arm64）。 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.MOCK)
@AutoConfigureMockMvc
@Import(IntegrationTestBase.FakeSenderConfig.class)
public abstract class IntegrationTestBase {

    /** 发往此地址的投递一律失败，用来测重试 + 死信。 */
    public static final String FAILING_TARGET = "https://hooks.example.org/down";

    /**
     * 固定行为的假发送器（不用运行时 Mockito 打桩：打桩时投递线程可能正在调用同一个 mock，
     * 改成固定行为更可预期）。
     */
    @TestConfiguration
    static class FakeSenderConfig {
        @Bean
        @Primary
        NotificationSender fakeSender() {
            return (Notification n, String target) -> {
                SENT.add(n);
                if (FAILING_TARGET.equals(target)) throw new IllegalStateException("webhook 503");
            };
        }
    }

    protected static final List<Notification> SENT = new CopyOnWriteArrayList<>();

    @ServiceConnection
    static final PostgreSQLContainer<?> POSTGRES = new PostgreSQLContainer<>(DockerImageName.parse("pgvector/pgvector:pg16").asCompatibleSubstituteFor("postgres"));

    @ServiceConnection
    static final KafkaContainer KAFKA = new KafkaContainer("apache/kafka:3.9.0")
            // 3.9.0 的 StorageTool 会把 0.0.0.0 的 CONTROLLER 监听当成 advertised 并拒绝启动；改成空主机（同 compose）。
            .withEnv("KAFKA_LISTENERS", "PLAINTEXT://:9092,BROKER://:9093,CONTROLLER://:9094");

    static {
        POSTGRES.start();
        KAFKA.start();
    }

    @DynamicPropertySource
    static void props(DynamicPropertyRegistry r) {
        r.add("jobpulse.migrations", () -> System.getProperty("jobpulse.migrations"));
        r.add("jobpulse.retry.backoff-ms", () -> "50");
        r.add("jobpulse.outbox.poll-ms", () -> "100");
    }
}

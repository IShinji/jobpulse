package dev.jobpulse.stream;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.nio.file.Files;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import jobpulse.v1.JobChangedOuterClass.JobChangeType;
import jobpulse.v1.JobChangedOuterClass.JobChanged;
import org.apache.flink.core.execution.JobClient;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.serialization.ByteArrayDeserializer;
import org.apache.kafka.common.serialization.ByteArraySerializer;
import org.junit.jupiter.api.Test;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.kafka.KafkaContainer;

/**
 * Testcontainers 起真实 Kafka：把 collector-go 产出的快照字节（golden）写进快照 topic，
 * 跑作业的 KafkaSource → 检测 → KafkaSink 拓扑，从变更 topic 读回 JobChanged。
 */
@Testcontainers
class KafkaPipelineIT {
    @Container
    static final KafkaContainer KAFKA = new KafkaContainer("apache/kafka:3.9.0")
            // 3.9.0 的 StorageTool 会拒绝 0.0.0.0 的 CONTROLLER 监听；改成空主机（同 subscription-java IntegrationTestBase）。
            .withEnv("KAFKA_LISTENERS", "PLAINTEXT://:9092,BROKER://:9093,CONTROLLER://:9094");

    @Test
    void consumesCollectorSnapshotsAndEmitsJobChanged() throws Exception {
        String brokers = KAFKA.getBootstrapServers();
        JobChangeJob.Settings s = new JobChangeJob.Settings(brokers, "snapshots-it", "changes-it", "late-it",
                "flink-it", Duration.ofSeconds(1), Duration.ofSeconds(1), Duration.ofHours(48), Duration.ofDays(30));

        byte[] snapshot = Files.readAllBytes(SnapshotContractTest.GOLDEN);
        Properties pp = new Properties();
        pp.put("bootstrap.servers", brokers);
        try (var p = new KafkaProducer<>(pp, new ByteArraySerializer(), new ByteArraySerializer())) {
            p.send(new ProducerRecord<>("snapshots-it", "acme:42".getBytes(), snapshot)).get();
        }

        StreamExecutionEnvironment env = StreamExecutionEnvironment.getExecutionEnvironment();
        env.setParallelism(1);
        JobChangeJob.build(env, s);
        JobClient job = env.executeAsync("kafka-pipeline-it");
        List<JobChanged> got = new ArrayList<>();
        try (var c = new KafkaConsumer<>(Map.<String, Object>of(
                ConsumerConfig.BOOTSTRAP_SERVERS_CONFIG, brokers,
                ConsumerConfig.GROUP_ID_CONFIG, "it-reader",
                ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest"),
                new ByteArrayDeserializer(), new ByteArrayDeserializer())) {
            c.subscribe(List.of("changes-it"));
            long deadline = System.currentTimeMillis() + 90_000;
            while (got.isEmpty() && System.currentTimeMillis() < deadline) {
                for (var r : c.poll(Duration.ofSeconds(1))) {
                    got.add(JobChanged.parseFrom(r.value()));
                }
            }
        } finally {
            job.cancel().get();
        }
        assertEquals(1, got.size(), "应收到 1 条 JobChanged: " + got);
        assertEquals("acme:42", got.get(0).getJobKey());
        assertEquals(JobChangeType.JOB_CHANGE_TYPE_CREATED, got.get(0).getChangeType());
        assertEquals("Backend Engineer", got.get(0).getJob().getTitle());
    }
}

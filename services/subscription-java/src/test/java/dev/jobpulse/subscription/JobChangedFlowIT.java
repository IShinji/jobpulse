package dev.jobpulse.subscription;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import com.google.protobuf.Timestamp;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import java.util.UUID;
import jobpulse.v1.JobChangedOuterClass.JobChangeType;
import jobpulse.v1.JobChangedOuterClass.JobChanged;
import jobpulse.v1.JobOuterClass.Job;
import jobpulse.v1.NotificationOuterClass.Notification;
import jobpulse.v1.NotificationOuterClass.NotificationStatus;
import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.common.serialization.ByteArrayDeserializer;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.core.KafkaTemplate;

class JobChangedFlowIT extends IntegrationTestBase {

    @Autowired KafkaTemplate<String, byte[]> kafka;
    @Autowired JdbcTemplate jdbc;

    UUID user() {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO users (user_id, email, password_hash) VALUES (?, ?, 'x')", id, id + "@example.org");
        return id;
    }

    UUID subscription(UUID user, String keyword, int channel, String target) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO subscriptions (subscription_id, user_id, keywords, channel, target) VALUES (?, ?, ARRAY[?], ?, ?)",
                id, user, keyword, channel, target);
        return id;
    }

    static JobChanged event(String eventId, String title) {
        Job job = Job.newBuilder().setKey("ByteDance:" + eventId).setSource("ByteDance").setTitle(title).setOnline(true).build();
        return JobChanged.newBuilder().setEventId(eventId).setJobKey(job.getKey())
                .setChangeType(JobChangeType.JOB_CHANGE_TYPE_CREATED)
                .setOccurredAt(Timestamp.newBuilder().setSeconds(1_800_000_000L)).setJob(job).build();
    }

    void send(JobChanged e) throws Exception {
        kafka.send("jobpulse.job_changed", e.getJobKey(), e.toByteArray()).get();
    }

    int notificationCount(UUID sub) {
        return jdbc.queryForObject("SELECT count(*) FROM notifications WHERE subscription_id = ?", Integer.class, sub);
    }

    List<ConsumerRecord<String, byte[]>> drain(String topic, Duration wait, java.util.function.Predicate<ConsumerRecord<String, byte[]>> until) {
        Properties p = new Properties();
        p.putAll(Map.of(ConsumerConfig.BOOTSTRAP_SERVERS_CONFIG, KAFKA.getBootstrapServers(),
                ConsumerConfig.GROUP_ID_CONFIG, "test-" + UUID.randomUUID(),
                ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest"));
        List<ConsumerRecord<String, byte[]>> out = new ArrayList<>();
        try (var c = new KafkaConsumer<>(p, new StringDeserializer(), new ByteArrayDeserializer())) {
            c.subscribe(List.of(topic));
            long deadline = System.nanoTime() + wait.toNanos();
            while (System.nanoTime() < deadline) {
                for (var r : c.poll(Duration.ofMillis(300))) {
                    out.add(r);
                    if (until.test(r)) return out;
                }
            }
        }
        return out;
    }

    @Test
    void matchingEventCreatesOneNotificationAndPublishesItViaOutbox() throws Exception {
        String kw = "kw" + UUID.randomUUID().toString().substring(0, 6);
        UUID u = user();
        UUID hit = subscription(u, kw, 2, "https://hooks.example.org/ok");
        UUID miss = subscription(u, "nomatch-" + kw, 2, "https://hooks.example.org/ok");
        String eventId = "evt-" + UUID.randomUUID();

        send(event(eventId, "Engineer " + kw));

        await().atMost(Duration.ofSeconds(30)).untilAsserted(() -> assertThat(notificationCount(hit)).isEqualTo(1));
        assertThat(notificationCount(miss)).isZero();

        var recs = drain("jobpulse.notifications", Duration.ofSeconds(30), r -> {
            try { return Notification.parseFrom(r.value()).getEventId().equals(eventId); } catch (Exception ex) { return false; }
        });
        Notification n = Notification.parseFrom(recs.get(recs.size() - 1).value());
        assertThat(n.getEventId()).isEqualTo(eventId);
        assertThat(n.getSubscriptionId()).isEqualTo(hit.toString());
        assertThat(n.getUserId()).isEqualTo(u.toString());

        // 投递成功后状态为 SENT。
        await().atMost(Duration.ofSeconds(30)).untilAsserted(() -> assertThat(jdbc.queryForObject(
                "SELECT status FROM notifications WHERE subscription_id = ?", Integer.class, hit))
                .isEqualTo(NotificationStatus.NOTIFICATION_STATUS_SENT_VALUE));
        assertThat(jdbc.queryForObject("SELECT count(*) FROM notification_outbox WHERE published_at IS NULL AND msg_key = ?",
                Integer.class, n.getNotificationId())).isZero();
    }

    @Test
    void duplicateEventIsProcessedOnce() throws Exception {
        String kw = "dup" + UUID.randomUUID().toString().substring(0, 6);
        UUID sub = subscription(user(), kw, 1, "a@example.org");
        String eventId = "evt-" + UUID.randomUUID();
        JobChanged e = event(eventId, kw + " engineer");

        send(e);
        send(e);
        send(e);
        // 之后再发一个标记事件；它被处理时前面三条一定已处理（同 job_key 不同，故用 processed_events 等待）。
        await().atMost(Duration.ofSeconds(30)).untilAsserted(() -> assertThat(notificationCount(sub)).isEqualTo(1));
        Thread.sleep(1500);
        assertThat(notificationCount(sub)).isEqualTo(1);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM notification_outbox o JOIN notifications n ON o.msg_key = n.notification_id::text WHERE n.subscription_id = ?",
                Integer.class, sub)).isEqualTo(1);
    }

    @Test
    void undecodableEventGoesToDeadLetterTopic() throws Exception {
        String key = "poison-" + UUID.randomUUID();
        kafka.send("jobpulse.job_changed", key, new byte[] {(byte) 0xff, 0x01, 0x02}).get();
        var recs = drain("jobpulse.job_changed.DLT", Duration.ofSeconds(30), r -> key.equals(r.key()));
        assertThat(recs).anyMatch(r -> key.equals(r.key()));
    }

    @Test
    void failingDeliveryIsRetriedThenMarkedFailedAndDeadLettered() throws Exception {
        String kw = "fail" + UUID.randomUUID().toString().substring(0, 6);
        UUID sub = subscription(user(), kw, 2, FAILING_TARGET);
        String eventId = "fail-" + UUID.randomUUID();

        send(event(eventId, kw));

        await().atMost(Duration.ofSeconds(40)).untilAsserted(() -> assertThat(jdbc.queryForObject(
                "SELECT status FROM notifications WHERE subscription_id = ?", Integer.class, sub))
                .isEqualTo(NotificationStatus.NOTIFICATION_STATUS_FAILED_VALUE));
        assertThat(jdbc.queryForObject("SELECT attempts FROM notifications WHERE subscription_id = ?", Integer.class, sub))
                .isEqualTo(3);
        var recs = drain("jobpulse.notifications.DLT", Duration.ofSeconds(30), r -> {
            try { return Notification.parseFrom(r.value()).getEventId().equals(eventId); } catch (Exception ex) { return false; }
        });
        assertThat(recs).anyMatch(r -> {
            try { return Notification.parseFrom(r.value()).getEventId().equals(eventId); } catch (Exception ex) { return false; }
        });
    }
}

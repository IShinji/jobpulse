package dev.jobpulse.subscription.events;

import com.google.protobuf.Timestamp;
import dev.jobpulse.subscription.config.JobpulseProperties;
import dev.jobpulse.subscription.matching.SubscriptionMatcher;
import dev.jobpulse.subscription.matching.SubscriptionRule;
import java.sql.Array;
import java.sql.SQLException;
import java.time.Instant;
import java.util.Arrays;
import java.util.List;
import java.util.UUID;
import jobpulse.v1.JobChangedOuterClass.JobChanged;
import jobpulse.v1.NotificationOuterClass.Notification;
import jobpulse.v1.NotificationOuterClass.NotificationStatus;
import jobpulse.v1.SubscriptionOuterClass.NotificationChannel;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * 一个事务内完成：登记 event_id（幂等）→ 匹配订阅 → 写通知 → 写 outbox。
 * 事务回滚则三者都不留，Kafka offset 也不提交，重投后整体重做。
 */
@Service
public class JobChangedHandler {

    record ActiveSubscription(UUID id, UUID userId, int channel, SubscriptionRule rule) {}

    private final JdbcTemplate jdbc;
    private final String topic;

    public JobChangedHandler(JdbcTemplate jdbc, JobpulseProperties props) {
        this.jdbc = jdbc;
        this.topic = props.topics().notifications();
    }

    /** 返回新生成的通知数；重复事件返回 0。 */
    @Transactional
    public int handle(JobChanged e) {
        if (e.getEventId().isBlank()) {
            throw new IllegalArgumentException("JobChanged 缺少 event_id");
        }
        int fresh = jdbc.update("INSERT INTO processed_events (event_id) VALUES (?) ON CONFLICT DO NOTHING", e.getEventId());
        if (fresh == 0 || !e.hasJob()) {
            return 0; // 已处理过；或 REMOVED 无快照，没有可匹配的内容
        }
        List<ActiveSubscription> subs = jdbc.query(
                "SELECT subscription_id, user_id, channel, sources, keywords, cities, categories FROM subscriptions WHERE active",
                (rs, i) -> new ActiveSubscription(rs.getObject(1, UUID.class), rs.getObject(2, UUID.class), rs.getInt(3),
                        new SubscriptionRule(list(rs.getArray(4)), list(rs.getArray(5)), list(rs.getArray(6)), list(rs.getArray(7)))));
        Instant now = Instant.now();
        int created = 0;
        for (ActiveSubscription s : subs) {
            if (!SubscriptionMatcher.matches(s.rule(), e.getJob())) continue;
            UUID id = UUID.randomUUID();
            int inserted = jdbc.update("""
                    INSERT INTO notifications (notification_id, subscription_id, user_id, channel, event_id, job_key, change_type, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (subscription_id, event_id) DO NOTHING""",
                    id, s.id(), s.userId(), s.channel(), e.getEventId(), e.getJobKey(), e.getChangeTypeValue(),
                    NotificationStatus.NOTIFICATION_STATUS_PENDING_VALUE);
            if (inserted == 0) continue;
            Notification n = Notification.newBuilder()
                    .setNotificationId(id.toString()).setSubscriptionId(s.id().toString()).setUserId(s.userId().toString())
                    .setChannel(NotificationChannel.forNumber(s.channel()) == null
                            ? NotificationChannel.NOTIFICATION_CHANNEL_UNSPECIFIED : NotificationChannel.forNumber(s.channel()))
                    .setEventId(e.getEventId()).setJobKey(e.getJobKey()).setChangeType(e.getChangeType())
                    .setStatus(NotificationStatus.NOTIFICATION_STATUS_PENDING)
                    .setCreatedAt(Timestamp.newBuilder().setSeconds(now.getEpochSecond()).setNanos(now.getNano()))
                    .build();
            jdbc.update("INSERT INTO notification_outbox (topic, msg_key, payload) VALUES (?, ?, ?)", topic, id.toString(), n.toByteArray());
            created++;
        }
        return created;
    }

    private static List<String> list(Array a) throws SQLException {
        return a == null ? List.of() : Arrays.asList((String[]) a.getArray());
    }
}

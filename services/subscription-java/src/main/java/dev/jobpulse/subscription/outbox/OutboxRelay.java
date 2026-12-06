package dev.jobpulse.subscription.outbox;

import dev.jobpulse.subscription.config.JobpulseProperties;
import java.util.List;
import java.util.concurrent.TimeUnit;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

/**
 * 把 notification_outbox 中未发布的行发到 Kafka，确认后标记 published_at。
 * FOR UPDATE SKIP LOCKED 让多实例并行搬运；发送失败整批回滚、下轮重发（至少一次，投递端幂等）。
 */
@Component
public class OutboxRelay {
    record Row(long id, String topic, String key, byte[] payload) {}

    private final JdbcTemplate jdbc;
    private final KafkaTemplate<String, byte[]> kafka;
    private final int batch;

    public OutboxRelay(JdbcTemplate jdbc, KafkaTemplate<String, byte[]> kafka, JobpulseProperties props) {
        this.jdbc = jdbc;
        this.kafka = kafka;
        this.batch = props.outbox().batchSize();
    }

    @Scheduled(fixedDelayString = "${jobpulse.outbox.poll-ms}")
    @Transactional
    public int relay() throws Exception {
        List<Row> rows = jdbc.query("""
                SELECT id, topic, msg_key, payload FROM notification_outbox
                WHERE published_at IS NULL ORDER BY id LIMIT ? FOR UPDATE SKIP LOCKED""",
                (rs, i) -> new Row(rs.getLong(1), rs.getString(2), rs.getString(3), rs.getBytes(4)), batch);
        for (Row r : rows) {
            kafka.send(r.topic(), r.key(), r.payload()).get(10, TimeUnit.SECONDS);
            jdbc.update("UPDATE notification_outbox SET published_at = now() WHERE id = ?", r.id());
        }
        return rows.size();
    }
}

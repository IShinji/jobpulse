package dev.jobpulse.subscription.delivery;

import java.util.List;
import java.util.UUID;
import jobpulse.v1.NotificationOuterClass.Notification;
import jobpulse.v1.NotificationOuterClass.NotificationStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/**
 * 投递一条通知。已 SENT 的直接跳过（outbox 至少一次 → 投递端按 notification_id 幂等）；
 * 每次尝试先把 attempts +1，失败记下 last_error 后抛出，由 Kafka 错误处理器重试、用尽后进死信。
 */
@Service
public class NotificationDeliveryService {
    private static final int SENT = NotificationStatus.NOTIFICATION_STATUS_SENT_VALUE;

    record Target(int status, String target) {}

    private final JdbcTemplate jdbc;
    private final NotificationSender sender;

    public NotificationDeliveryService(JdbcTemplate jdbc, NotificationSender sender) {
        this.jdbc = jdbc;
        this.sender = sender;
    }

    public void deliver(Notification n) {
        UUID id = UUID.fromString(n.getNotificationId());
        List<Target> rows = jdbc.query("""
                SELECT n.status, s.target FROM notifications n JOIN subscriptions s USING (subscription_id)
                WHERE n.notification_id = ?""", (rs, i) -> new Target(rs.getInt(1), rs.getString(2)), id);
        if (rows.isEmpty() || rows.get(0).status() == SENT) {
            return; // 订阅已删除（级联删掉通知），或已投递过
        }
        jdbc.update("UPDATE notifications SET attempts = attempts + 1 WHERE notification_id = ?", id);
        try {
            sender.send(n, rows.get(0).target());
        } catch (RuntimeException ex) {
            jdbc.update("UPDATE notifications SET last_error = ? WHERE notification_id = ?", String.valueOf(ex.getMessage()), id);
            throw ex;
        }
        jdbc.update("UPDATE notifications SET status = ?, sent_at = now(), last_error = '' WHERE notification_id = ?", SENT, id);
    }

    /** 重试用尽：标记 FAILED（死信消息由错误处理器另行发出）。 */
    public void markFailed(String notificationId) {
        jdbc.update("UPDATE notifications SET status = ? WHERE notification_id = ? AND status <> ?",
                NotificationStatus.NOTIFICATION_STATUS_FAILED_VALUE, UUID.fromString(notificationId), SENT);
    }
}

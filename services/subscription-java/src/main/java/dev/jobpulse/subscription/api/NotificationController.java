package dev.jobpulse.subscription.api;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import jobpulse.v1.JobChangedOuterClass.JobChangeType;
import jobpulse.v1.NotificationOuterClass.NotificationStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/notifications")
@Tag(name = "notifications", description = "我的通知记录")
@SecurityRequirement(name = "bearer")
public class NotificationController {

    public record NotificationResponse(UUID notificationId, UUID subscriptionId, String eventId, String jobKey,
                                       String changeType, String status, int attempts, Instant createdAt, Instant sentAt) {}

    private final JdbcTemplate jdbc;

    public NotificationController(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @GetMapping
    @Operation(summary = "最近的通知（按时间倒序）")
    public List<NotificationResponse> list(@AuthenticationPrincipal Jwt jwt,
                                           @RequestParam(defaultValue = "50") int limit) {
        int n = Math.max(1, Math.min(limit, 200));
        return jdbc.query("""
                SELECT notification_id, subscription_id, event_id, job_key, change_type, status, attempts, created_at, sent_at
                FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT ?""",
                (rs, i) -> new NotificationResponse(
                        rs.getObject(1, UUID.class), rs.getObject(2, UUID.class), rs.getString(3), rs.getString(4),
                        JobChangeType.forNumber(rs.getInt(5)) == null ? "UNKNOWN" : JobChangeType.forNumber(rs.getInt(5)).name(),
                        NotificationStatus.forNumber(rs.getInt(6)) == null ? "UNKNOWN" : NotificationStatus.forNumber(rs.getInt(6)).name(),
                        rs.getInt(7), rs.getTimestamp(8).toInstant(),
                        rs.getTimestamp(9) == null ? null : rs.getTimestamp(9).toInstant()),
                SubscriptionController.userId(jwt), n);
    }
}

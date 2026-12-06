package dev.jobpulse.subscription.privacy;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/** 敏感数据访问审计：只 INSERT（表上有触发器禁止 UPDATE/DELETE）。 */
@Service
public class AccessAuditService {

    public record AuditEntry(long id, UUID actorId, UUID subjectUserId, String action, String resource, Instant at) {}

    private final JdbcTemplate jdbc;

    public AccessAuditService(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public void record(UUID actor, UUID subject, String action, String resource) {
        jdbc.update("INSERT INTO access_audit (actor_id, subject_user_id, action, resource) VALUES (?, ?, ?, ?)",
                actor, subject, action, resource);
    }

    public List<AuditEntry> forSubject(UUID subject) {
        return jdbc.query("SELECT id, actor_id, subject_user_id, action, resource, at FROM access_audit "
                        + "WHERE subject_user_id = ? ORDER BY id DESC LIMIT 500",
                (rs, i) -> new AuditEntry(rs.getLong(1), rs.getObject(2, UUID.class), rs.getObject(3, UUID.class),
                        rs.getString(4), rs.getString(5), rs.getTimestamp(6).toInstant()),
                subject);
    }
}

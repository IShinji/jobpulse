package dev.jobpulse.subscription.privacy;

import jakarta.persistence.Column;
import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

/** 每个用户一份简历；content 已脱敏，并以密文落库。 */
@Entity
@Table(name = "resumes")
public class Resume {
    @Id
    @Column(name = "user_id")
    private UUID userId;

    @Convert(converter = EncryptedStringConverter.class)
    @Column(name = "content_enc", nullable = false)
    private String content;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected Resume() {}

    public Resume(UUID userId) { this.userId = userId; }

    public UUID getUserId() { return userId; }
    public String getContent() { return content; }
    public Instant getUpdatedAt() { return updatedAt; }

    public void setContent(String content) {
        this.content = content;
        this.updatedAt = Instant.now();
    }
}

package dev.jobpulse.subscription.api;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Table(name = "subscriptions")
public class Subscription {
    @Id
    @Column(name = "subscription_id")
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @JdbcTypeCode(SqlTypes.ARRAY)
    private List<String> sources = new ArrayList<>();

    @JdbcTypeCode(SqlTypes.ARRAY)
    private List<String> keywords = new ArrayList<>();

    @JdbcTypeCode(SqlTypes.ARRAY)
    private List<String> cities = new ArrayList<>();

    @JdbcTypeCode(SqlTypes.ARRAY)
    private List<String> categories = new ArrayList<>();

    /** jobpulse.v1.NotificationChannel 的数值。 */
    private short channel;

    private String target;

    private boolean active;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    protected Subscription() {}

    public Subscription(UUID userId) {
        this.id = UUID.randomUUID();
        this.userId = userId;
        this.createdAt = Instant.now();
        this.active = true;
    }

    public UUID getId() { return id; }
    public UUID getUserId() { return userId; }
    public List<String> getSources() { return sources; }
    public List<String> getKeywords() { return keywords; }
    public List<String> getCities() { return cities; }
    public List<String> getCategories() { return categories; }
    public short getChannel() { return channel; }
    public String getTarget() { return target; }
    public boolean isActive() { return active; }
    public Instant getCreatedAt() { return createdAt; }

    public void apply(List<String> sources, List<String> keywords, List<String> cities, List<String> categories,
                      short channel, String target, boolean active) {
        this.sources = new ArrayList<>(sources);
        this.keywords = new ArrayList<>(keywords);
        this.cities = new ArrayList<>(cities);
        this.categories = new ArrayList<>(categories);
        this.channel = channel;
        this.target = target;
        this.active = active;
    }
}

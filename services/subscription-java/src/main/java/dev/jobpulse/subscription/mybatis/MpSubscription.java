package dev.jobpulse.subscription.mybatis;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

/** subscriptions 表的 MyBatis-Plus 实体（与 JPA 的 api.Subscription 映射同一张表）。 */
@TableName(value = "subscriptions", autoResultMap = true)
public class MpSubscription {
    @TableId(value = "subscription_id", type = IdType.INPUT)
    private UUID id;

    @TableField("user_id")
    private UUID userId;

    @TableField(typeHandler = StringListTypeHandler.class)
    private List<String> sources = new ArrayList<>();

    @TableField(typeHandler = StringListTypeHandler.class)
    private List<String> keywords = new ArrayList<>();

    @TableField(typeHandler = StringListTypeHandler.class)
    private List<String> cities = new ArrayList<>();

    @TableField(typeHandler = StringListTypeHandler.class)
    private List<String> categories = new ArrayList<>();

    private short channel;
    private String target;
    private boolean active;

    @TableField("created_at")
    private Instant createdAt;

    public MpSubscription() {}

    public MpSubscription(UUID userId) {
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

    public void setId(UUID id) { this.id = id; }
    public void setUserId(UUID userId) { this.userId = userId; }
    public void setSources(List<String> v) { this.sources = v; }
    public void setKeywords(List<String> v) { this.keywords = v; }
    public void setCities(List<String> v) { this.cities = v; }
    public void setCategories(List<String> v) { this.categories = v; }
    public void setChannel(short v) { this.channel = v; }
    public void setTarget(String v) { this.target = v; }
    public void setActive(boolean v) { this.active = v; }
    public void setCreatedAt(Instant v) { this.createdAt = v; }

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

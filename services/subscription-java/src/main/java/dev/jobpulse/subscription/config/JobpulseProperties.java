package dev.jobpulse.subscription.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

/** 所有可配置项；默认值见 application.yml，均可用环境变量覆盖。 */
@ConfigurationProperties("jobpulse")
public record JobpulseProperties(
        String migrations,
        Jwt jwt,
        Topics topics,
        Retry retry,
        Outbox outbox) {

    public record Jwt(String secret, long ttlMinutes) {}

    public record Topics(String jobChanged, String notifications) {}

    /** attempts = 总尝试次数（含第一次）；用尽后进死信主题 <topic>.DLT。 */
    public record Retry(int attempts, long backoffMs) {}

    public record Outbox(long pollMs, int batchSize) {}
}

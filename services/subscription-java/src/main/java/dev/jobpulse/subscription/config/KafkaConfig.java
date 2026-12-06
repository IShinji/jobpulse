package dev.jobpulse.subscription.config;

import com.google.protobuf.InvalidProtocolBufferException;
import dev.jobpulse.subscription.delivery.NotificationDeliveryService;
import jobpulse.v1.NotificationOuterClass.Notification;
import org.apache.kafka.common.TopicPartition;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.config.TopicBuilder;
import org.springframework.kafka.core.KafkaAdmin;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.DeadLetterPublishingRecoverer;
import org.springframework.kafka.listener.DefaultErrorHandler;
import org.springframework.util.backoff.FixedBackOff;

/**
 * 重试 + 死信：每条消息最多尝试 retry.attempts 次（间隔 backoff-ms），用尽后发到 <topic>.DLT（保留原键与异常头）。
 * 解析失败、参数错误属于不可重试，第一次失败就进死信。
 */
@Configuration
public class KafkaConfig {
    private static final Logger log = LoggerFactory.getLogger(KafkaConfig.class);

    @Bean
    DefaultErrorHandler kafkaErrorHandler(KafkaTemplate<String, byte[]> template, JobpulseProperties props,
                                          NotificationDeliveryService delivery) {
        String notifications = props.topics().notifications();
        var dlt = new DeadLetterPublishingRecoverer(template, (r, e) -> new TopicPartition(r.topic() + ".DLT", -1));
        DefaultErrorHandler handler = new DefaultErrorHandler((record, ex) -> {
            log.warn("消息处理失败，进死信 topic={} key={} err={}", record.topic(), record.key(), ex.getMessage());
            if (notifications.equals(record.topic()) && record.value() instanceof byte[] b) {
                try {
                    delivery.markFailed(Notification.parseFrom(b).getNotificationId());
                } catch (InvalidProtocolBufferException | IllegalArgumentException ignored) {
                    // 无法解析的通知消息没有对应行可标记
                }
            }
            dlt.accept(record, ex);
        }, new FixedBackOff(props.retry().backoffMs(), Math.max(0, props.retry().attempts() - 1)));
        handler.addNotRetryableExceptions(InvalidProtocolBufferException.class, IllegalArgumentException.class);
        return handler;
    }

    @Bean
    KafkaAdmin.NewTopics jobpulseTopics(JobpulseProperties props) {
        String jc = props.topics().jobChanged();
        String nt = props.topics().notifications();
        return new KafkaAdmin.NewTopics(
                TopicBuilder.name(jc).partitions(3).build(),
                TopicBuilder.name(jc + ".DLT").partitions(3).build(),
                TopicBuilder.name(nt).partitions(3).build(),
                TopicBuilder.name(nt + ".DLT").partitions(3).build());
    }

}

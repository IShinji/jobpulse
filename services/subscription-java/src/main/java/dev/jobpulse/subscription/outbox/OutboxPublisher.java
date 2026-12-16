package dev.jobpulse.subscription.outbox;

/** outbox 行的出站通道：默认 Kafka，profile=rocketmq 时换成 RocketMQ。发送确认后才返回，失败抛异常。 */
public interface OutboxPublisher {
    void publish(String topic, String key, byte[] payload) throws Exception;
}

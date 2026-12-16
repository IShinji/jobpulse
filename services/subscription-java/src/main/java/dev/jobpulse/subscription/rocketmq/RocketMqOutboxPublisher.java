package dev.jobpulse.subscription.rocketmq;

import org.apache.rocketmq.client.producer.DefaultMQProducer;
import org.apache.rocketmq.client.producer.SendResult;
import org.apache.rocketmq.client.producer.SendStatus;
import org.apache.rocketmq.common.message.Message;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;

/**
 * 同步发送并要求 SEND_OK 才返回；按 key 的哈希选队列，同一 key（通知 id）落同一队列，对应 Kafka 的按键分区。
 */
@Component
@Profile("rocketmq")
public class RocketMqOutboxPublisher implements dev.jobpulse.subscription.outbox.OutboxPublisher {
    private final DefaultMQProducer producer;

    public RocketMqOutboxPublisher(DefaultMQProducer producer) {
        this.producer = producer;
    }

    @Override
    public void publish(String topic, String key, byte[] payload) throws Exception {
        Message m = new Message(RocketMqConfig.mqTopic(topic), "", key, payload);
        SendResult r = producer.send(m, (mqs, msg, arg) -> mqs.get(Math.floorMod(arg.hashCode(), mqs.size())), key, 10_000);
        if (r.getSendStatus() != SendStatus.SEND_OK) {
            throw new IllegalStateException("RocketMQ 发送未确认: " + r.getSendStatus());
        }
    }
}

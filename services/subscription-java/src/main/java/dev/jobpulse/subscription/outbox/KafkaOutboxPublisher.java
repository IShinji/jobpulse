package dev.jobpulse.subscription.outbox;

import java.util.concurrent.TimeUnit;
import org.springframework.context.annotation.Profile;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Component;

@Component
@Profile("!rocketmq")
public class KafkaOutboxPublisher implements OutboxPublisher {
    private final KafkaTemplate<String, byte[]> kafka;

    public KafkaOutboxPublisher(KafkaTemplate<String, byte[]> kafka) {
        this.kafka = kafka;
    }

    @Override
    public void publish(String topic, String key, byte[] payload) throws Exception {
        kafka.send(topic, key, payload).get(10, TimeUnit.SECONDS);
    }
}

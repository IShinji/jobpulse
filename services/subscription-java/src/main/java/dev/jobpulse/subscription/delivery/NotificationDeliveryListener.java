package dev.jobpulse.subscription.delivery;

import com.google.protobuf.InvalidProtocolBufferException;
import jobpulse.v1.NotificationOuterClass.Notification;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;

@Component
@Profile("!rocketmq")
public class NotificationDeliveryListener {
    private final NotificationDeliveryService service;

    public NotificationDeliveryListener(NotificationDeliveryService service) {
        this.service = service;
    }

    @KafkaListener(id = "notification-delivery", topics = "${jobpulse.topics.notifications}",
            groupId = "${jobpulse.consumer-group}-delivery")
    public void onMessage(ConsumerRecord<String, byte[]> record) throws InvalidProtocolBufferException {
        service.deliver(Notification.parseFrom(record.value()));
    }
}

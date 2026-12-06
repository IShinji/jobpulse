package dev.jobpulse.subscription.events;

import com.google.protobuf.InvalidProtocolBufferException;
import jobpulse.v1.JobChangedOuterClass.JobChanged;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Component;

/** 消费 collector 发出的 JobChanged（键 = job_key，值 = protobuf）。解析失败不重试，直接进死信。 */
@Component
public class JobChangedListener {
    private final JobChangedHandler handler;

    public JobChangedListener(JobChangedHandler handler) {
        this.handler = handler;
    }

    @KafkaListener(id = "job-changed", topics = "${jobpulse.topics.job-changed}", groupId = "${jobpulse.consumer-group}")
    public void onMessage(ConsumerRecord<String, byte[]> record) throws InvalidProtocolBufferException {
        handler.handle(JobChanged.parseFrom(record.value()));
    }
}

package dev.jobpulse.subscription.rocketmq;

import com.google.protobuf.InvalidProtocolBufferException;
import dev.jobpulse.subscription.config.JobpulseProperties;
import dev.jobpulse.subscription.delivery.NotificationDeliveryService;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import jobpulse.v1.NotificationOuterClass.Notification;
import org.apache.rocketmq.client.consumer.DefaultMQPushConsumer;
import org.apache.rocketmq.client.consumer.listener.ConsumeConcurrentlyContext;
import org.apache.rocketmq.client.consumer.listener.ConsumeConcurrentlyStatus;
import org.apache.rocketmq.client.producer.DefaultMQProducer;
import org.apache.rocketmq.common.message.Message;
import org.apache.rocketmq.common.message.MessageExt;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;

import java.util.List;

/**
 * RocketMQ 版通知投递：语义对齐 Kafka 的 DefaultErrorHandler。
 * 失败返回 RECONSUME_LATER 交给 broker 按延迟重投（延迟级别 1 = 1 秒）；总尝试数用尽，或消息不可解析，
 * 则标记 FAILED 并发到 {@code <topic>_DLT} 后确认消费。幂等靠 NotificationDeliveryService 对已 SENT 的跳过。
 */
@Component
@Profile("rocketmq")
public class RocketMqDeliveryConsumer {
    private static final Logger log = LoggerFactory.getLogger(RocketMqDeliveryConsumer.class);

    private final NotificationDeliveryService delivery;
    private final DefaultMQProducer producer;
    private final String topic;
    private final String dltTopic;
    private final int attempts;
    private final String nameServer;
    private final String group;
    private DefaultMQPushConsumer consumer;

    public RocketMqDeliveryConsumer(NotificationDeliveryService delivery, DefaultMQProducer producer, JobpulseProperties props,
                                    @Value("${jobpulse.rocketmq.name-server}") String nameServer,
                                    @Value("${jobpulse.consumer-group}") String consumerGroup) {
        this.delivery = delivery;
        this.producer = producer;
        this.topic = RocketMqConfig.mqTopic(props.topics().notifications());
        this.dltTopic = topic + "_DLT";
        this.attempts = props.retry().attempts();
        this.nameServer = nameServer;
        this.group = consumerGroup + "-delivery-mq";
    }

    @PostConstruct
    void start() throws Exception {
        consumer = new DefaultMQPushConsumer(group);
        consumer.setNamesrvAddr(nameServer);
        consumer.setVipChannelEnabled(false);
        consumer.setConsumeFromWhere(org.apache.rocketmq.common.consumer.ConsumeFromWhere.CONSUME_FROM_FIRST_OFFSET);
        consumer.setConsumeMessageBatchMaxSize(1);
        consumer.subscribe(topic, "*");
        consumer.registerMessageListener(
                (List<MessageExt> msgs, ConsumeConcurrentlyContext ctx) -> handle(msgs.get(0), ctx));
        consumer.start();
    }

    /** 是否已分到队列（新消费组的首次 rebalance 可能为空，要等定时 rebalance）；供就绪检查和测试使用。 */
    public boolean assigned() {
        return consumer != null && !consumer.getDefaultMQPushConsumerImpl().getRebalanceImpl().getProcessQueueTable().isEmpty();
    }

    @PreDestroy
    void stop() {
        if (consumer != null) consumer.shutdown();
    }

    ConsumeConcurrentlyStatus handle(MessageExt msg, ConsumeConcurrentlyContext ctx) {
        Notification n;
        try {
            n = Notification.parseFrom(msg.getBody());
        } catch (InvalidProtocolBufferException ex) {
            return deadLetter(msg, null, ex);
        }
        try {
            delivery.deliver(n);
            return ConsumeConcurrentlyStatus.CONSUME_SUCCESS;
        } catch (IllegalArgumentException ex) { // 不可重试
            return deadLetter(msg, n, ex);
        } catch (RuntimeException ex) {
            if (msg.getReconsumeTimes() + 1 >= attempts) {
                return deadLetter(msg, n, ex);
            }
            ctx.setDelayLevelWhenNextConsume(1);
            return ConsumeConcurrentlyStatus.RECONSUME_LATER;
        }
    }

    private ConsumeConcurrentlyStatus deadLetter(MessageExt msg, Notification n, Exception ex) {
        try {
            if (n != null) delivery.markFailed(n.getNotificationId());
            Message dlt = new Message(dltTopic, "", msg.getKeys(), msg.getBody());
            dlt.putUserProperty("error", String.valueOf(ex.getMessage()));
            producer.send(dlt, 10_000);
            return ConsumeConcurrentlyStatus.CONSUME_SUCCESS;
        } catch (Exception sendEx) {
            log.error("死信发送失败，稍后重投", sendEx);
            return ConsumeConcurrentlyStatus.RECONSUME_LATER;
        }
    }
}

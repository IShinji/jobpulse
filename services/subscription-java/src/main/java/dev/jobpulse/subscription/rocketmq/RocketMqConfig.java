package dev.jobpulse.subscription.rocketmq;

import org.apache.rocketmq.client.producer.DefaultMQProducer;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;

/** profile=rocketmq：通知出站与投递改走 RocketMQ（Kafka 的 job_changed 入站不变）。 */
@Configuration
@Profile("rocketmq")
public class RocketMqConfig {

    /** RocketMQ 主题名只允许字母数字 % _ -，不能含点：jobpulse.notifications → jobpulse_notifications。 */
    public static String mqTopic(String kafkaStyleTopic) {
        return kafkaStyleTopic.replace('.', '_');
    }

    @Bean(destroyMethod = "shutdown")
    DefaultMQProducer rocketMqProducer(@Value("${jobpulse.rocketmq.name-server}") String nameServer,
                                       @Value("${jobpulse.rocketmq.producer-group:jobpulse-outbox}") String group) throws Exception {
        DefaultMQProducer p = new DefaultMQProducer(group);
        p.setNamesrvAddr(nameServer);
        p.setVipChannelEnabled(false);
        p.setRetryTimesWhenSendFailed(2);
        p.start();
        return p;
    }
}

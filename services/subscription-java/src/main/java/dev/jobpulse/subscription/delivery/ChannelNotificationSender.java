package dev.jobpulse.subscription.delivery;

import java.util.Map;
import jobpulse.v1.NotificationOuterClass.Notification;
import jobpulse.v1.SubscriptionOuterClass.NotificationChannel;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

/**
 * 按渠道投递：WEBHOOK = POST JSON 到订阅的 target（非 2xx 抛异常）；
 * EMAIL 目前只记日志（尚未接 SMTP）。
 */
@Component
public class ChannelNotificationSender implements NotificationSender {
    private static final Logger log = LoggerFactory.getLogger(ChannelNotificationSender.class);
    private final RestClient http;

    public ChannelNotificationSender(RestClient.Builder builder) {
        this.http = builder.build();
    }

    @Override
    public void send(Notification n, String target) {
        if (n.getChannel() == NotificationChannel.NOTIFICATION_CHANNEL_WEBHOOK) {
            http.post().uri(target).contentType(MediaType.APPLICATION_JSON)
                    .body(Map.of(
                            "notificationId", n.getNotificationId(),
                            "eventId", n.getEventId(),
                            "jobKey", n.getJobKey(),
                            "changeType", n.getChangeType().name()))
                    .retrieve().toBodilessEntity();
        } else {
            log.info("邮件通知（未接 SMTP，仅记录）notification={} job={}", n.getNotificationId(), n.getJobKey());
        }
    }
}

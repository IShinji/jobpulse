package dev.jobpulse.subscription.delivery;

import jobpulse.v1.NotificationOuterClass.Notification;

/** 把一条通知投递到外部渠道；抛异常 = 本次失败，交给重试/死信。 */
public interface NotificationSender {
    void send(Notification notification, String target);
}

package dev.jobpulse.subscription.privacy;

import ch.qos.logback.classic.pattern.MessageConverter;
import ch.qos.logback.classic.spi.ILoggingEvent;

/** logback 全局日志脱敏：替换 %m / %msg / %message（见 logback-spring.xml）。 */
public class MaskingConverter extends MessageConverter {
    @Override
    public String convert(ILoggingEvent event) {
        return PiiRedactor.redact(super.convert(event));
    }
}

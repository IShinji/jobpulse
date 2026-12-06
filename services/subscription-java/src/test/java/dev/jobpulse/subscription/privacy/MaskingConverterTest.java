package dev.jobpulse.subscription.privacy;

import static org.assertj.core.api.Assertions.assertThat;

import ch.qos.logback.classic.Level;
import ch.qos.logback.classic.LoggerContext;
import ch.qos.logback.classic.spi.LoggingEvent;
import org.junit.jupiter.api.Test;

class MaskingConverterTest {

    @Test
    void masksFormattedMessage() {
        LoggerContext ctx = new LoggerContext();
        LoggingEvent e = new LoggingEvent("x", ctx.getLogger("t"), Level.INFO,
                "注册 {} 手机 {}", null, new Object[] {"bob@example.org", "13812345678"});
        String out = new MaskingConverter().convert(e);
        assertThat(out).isEqualTo("注册 [EMAIL] 手机 [PHONE]");
    }
}

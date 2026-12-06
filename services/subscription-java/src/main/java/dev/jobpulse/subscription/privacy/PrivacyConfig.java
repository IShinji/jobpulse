package dev.jobpulse.subscription.privacy;

import dev.jobpulse.subscription.config.JobpulseProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class PrivacyConfig {
    @Bean
    FieldCipher fieldCipher(JobpulseProperties props) {
        return FieldCipher.parse(props.crypto().keys(), props.crypto().activeKeyId());
    }
}

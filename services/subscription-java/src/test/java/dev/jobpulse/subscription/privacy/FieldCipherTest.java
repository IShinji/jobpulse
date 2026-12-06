package dev.jobpulse.subscription.privacy;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.Base64;
import org.junit.jupiter.api.Test;

class FieldCipherTest {

    // 明显是测试用的假密钥（32 字节重复字符）。
    static final String K1 = Base64.getEncoder().encodeToString("test-key-1-not-secret-0000000000".getBytes());
    static final String K2 = Base64.getEncoder().encodeToString("test-key-2-not-secret-0000000000".getBytes());

    @Test
    void roundTripAndRandomIv() {
        FieldCipher c = FieldCipher.parse("k1:" + K1, "k1");
        String a = c.encrypt("简历原文 resume");
        String b = c.encrypt("简历原文 resume");
        assertThat(a).startsWith("v1:k1:").isNotEqualTo(b).doesNotContain("resume");
        assertThat(c.decrypt(a)).isEqualTo("简历原文 resume");
        assertThat(c.encrypt(null)).isNull();
    }

    @Test
    void wrongKeyFails() {
        String ct = FieldCipher.parse("k1:" + K1, "k1").encrypt("secret");
        FieldCipher wrong = FieldCipher.parse("k1:" + K2, "k1");
        assertThatThrownBy(() -> wrong.decrypt(ct)).isInstanceOf(FieldCipher.CryptoException.class);
        FieldCipher missing = FieldCipher.parse("k2:" + K2, "k2");
        assertThatThrownBy(() -> missing.decrypt(ct)).hasMessageContaining("k1");
    }

    @Test
    void tamperedCiphertextOrKeyIdFails() {
        FieldCipher c = FieldCipher.parse("k1:" + K1 + ",k2:" + K1, "k1");
        String ct = c.encrypt("secret");
        // 同一把密钥换 key id：key id 在 AAD 里，必须失败。
        assertThatThrownBy(() -> c.decrypt(ct.replace("v1:k1:", "v1:k2:"))).isInstanceOf(FieldCipher.CryptoException.class);
        char last = ct.charAt(ct.length() - 2);
        String flipped = ct.substring(0, ct.length() - 2) + (last == 'A' ? 'B' : 'A') + ct.charAt(ct.length() - 1);
        assertThatThrownBy(() -> c.decrypt(flipped)).isInstanceOf(FieldCipher.CryptoException.class);
    }

    @Test
    void rotationKeepsOldReadableAndWritesWithActive() {
        String old = FieldCipher.parse("k1:" + K1, "k1").encrypt("old data");
        FieldCipher rotated = FieldCipher.parse("k1:" + K1 + ",k2:" + K2, "k2");
        assertThat(rotated.decrypt(old)).isEqualTo("old data");
        assertThat(rotated.needsRotation(old)).isTrue();
        String re = rotated.encrypt(rotated.decrypt(old));
        assertThat(re).startsWith("v1:k2:");
        assertThat(rotated.needsRotation(re)).isFalse();
    }

    @Test
    void rejectsBadConfig() {
        assertThatThrownBy(() -> FieldCipher.parse("k1:" + Base64.getEncoder().encodeToString(new byte[5]), "k1"))
                .isInstanceOf(IllegalStateException.class);
        assertThatThrownBy(() -> FieldCipher.parse("k1:" + K1, "k9")).isInstanceOf(IllegalStateException.class);
    }
}

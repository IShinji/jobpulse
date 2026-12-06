package dev.jobpulse.subscription.privacy;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.Map;
import javax.crypto.Cipher;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/**
 * 应用层 AES-256-GCM 字段加密。密文格式 {@code v1:<keyId>:<base64(iv || ciphertext+tag)>}，
 * keyId 同时作为 AAD，篡改 keyId 会认证失败。轮换：新增密钥并设为 active，旧密钥保留用于解密。
 */
public final class FieldCipher {

    public static final class CryptoException extends RuntimeException {
        CryptoException(String msg, Throwable cause) { super(msg, cause); }
    }

    private static final String PREFIX = "v1";
    private static final int IV_LEN = 12;
    private static final int TAG_BITS = 128;
    private static final SecureRandom RNG = new SecureRandom();

    private final Map<String, SecretKey> keys;
    private final String activeId;

    private FieldCipher(Map<String, SecretKey> keys, String activeId) {
        this.keys = keys;
        this.activeId = activeId;
    }

    /** @param spec 形如 {@code k1:<base64 32 字节>,k2:<base64>}；@param activeId 加密用的 key id。 */
    public static FieldCipher parse(String spec, String activeId) {
        if (spec == null || spec.isBlank()) throw new IllegalStateException("FIELD_KEYS 未配置");
        Map<String, SecretKey> m = new LinkedHashMap<>();
        for (String part : spec.split(",")) {
            String[] kv = part.trim().split(":", 2);
            if (kv.length != 2 || !kv[0].matches("[A-Za-z0-9_-]{1,32}")) {
                throw new IllegalStateException("FIELD_KEYS 格式应为 id:base64,...");
            }
            byte[] raw;
            try {
                raw = Base64.getDecoder().decode(kv[1].trim());
            } catch (IllegalArgumentException e) {
                throw new IllegalStateException("密钥 " + kv[0] + " 不是合法 base64");
            }
            if (raw.length != 32) throw new IllegalStateException("密钥 " + kv[0] + " 必须是 32 字节（AES-256）");
            m.put(kv[0], new SecretKeySpec(raw, "AES"));
        }
        if (!m.containsKey(activeId)) throw new IllegalStateException("active key id " + activeId + " 不在 FIELD_KEYS 里");
        return new FieldCipher(Map.copyOf(m), activeId);
    }

    public String encrypt(String plain) {
        if (plain == null) return null;
        byte[] iv = new byte[IV_LEN];
        RNG.nextBytes(iv);
        try {
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.ENCRYPT_MODE, keys.get(activeId), new GCMParameterSpec(TAG_BITS, iv));
            c.updateAAD(activeId.getBytes(StandardCharsets.UTF_8));
            byte[] ct = c.doFinal(plain.getBytes(StandardCharsets.UTF_8));
            byte[] out = new byte[IV_LEN + ct.length];
            System.arraycopy(iv, 0, out, 0, IV_LEN);
            System.arraycopy(ct, 0, out, IV_LEN, ct.length);
            return PREFIX + ":" + activeId + ":" + Base64.getEncoder().encodeToString(out);
        } catch (GeneralSecurityException e) {
            throw new CryptoException("加密失败", e);
        }
    }

    public String decrypt(String stored) {
        if (stored == null) return null;
        String[] p = stored.split(":", 3);
        if (p.length != 3 || !PREFIX.equals(p[0])) throw new CryptoException("密文格式不认识", null);
        SecretKey key = keys.get(p[1]);
        if (key == null) throw new CryptoException("没有 key id 为 " + p[1] + " 的密钥", null);
        try {
            byte[] in = Base64.getDecoder().decode(p[2]);
            if (in.length < IV_LEN + TAG_BITS / 8) throw new CryptoException("密文过短", null);
            Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
            c.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(TAG_BITS, in, 0, IV_LEN));
            c.updateAAD(p[1].getBytes(StandardCharsets.UTF_8));
            return new String(c.doFinal(in, IV_LEN, in.length - IV_LEN), StandardCharsets.UTF_8);
        } catch (GeneralSecurityException | IllegalArgumentException e) {
            throw new CryptoException("解密失败（密钥错误或密文被篡改）", e);
        }
    }

    /** 密文不是用当前 active 密钥加密的，读出后应重新加密写回。 */
    public boolean needsRotation(String stored) {
        return stored != null && !stored.startsWith(PREFIX + ":" + activeId + ":");
    }
}

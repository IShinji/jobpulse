package dev.jobpulse.subscription.privacy;

import java.util.regex.Pattern;

/**
 * 基于正则的 PII 脱敏（邮箱、电话、地址），中英文都覆盖。落库前和日志输出前调用。
 * 是启发式规则：宁可多遮也别漏；漏报边界见 SECURITY.md。
 */
public final class PiiRedactor {

    private PiiRedactor() {}

    private static final Pattern EMAIL = Pattern.compile("[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}");

    /** 中国大陆手机（可带 +86、空格/横线分组）。 */
    private static final Pattern CN_MOBILE = Pattern.compile("(?<!\\d)(?:\\+?86[ -]?)?1[3-9]\\d(?:[ -]?\\d{4}){2}(?!\\d)");
    /** 座机 0xx-xxxxxxxx。 */
    private static final Pattern CN_LANDLINE = Pattern.compile("(?<!\\d)0\\d{2,3}-\\d{7,8}(?!\\d)");
    /** 北美号码：(206) 555-0142、+1 425-555-0199、206.555.0142。 */
    private static final Pattern NA_PHONE = Pattern.compile("(?<![\\d-])(?:\\+?1[ .-]?)?(?:\\(\\d{3}\\)|\\d{3})[ .-]?\\d{3}[ .-]\\d{4}(?![\\d-])");

    /** 中文地址：省/市/区/县 起头，到 号/室/楼/单元 结尾。 */
    private static final Pattern CN_ADDRESS = Pattern.compile(
            "[\\u4e00-\\u9fa5]{2,}(?:省|市|自治区)[\\u4e00-\\u9fa5A-Za-z0-9\\-]{0,40}?(?:路|街|大街|大道|巷|道)[\\u4e00-\\u9fa5A-Za-z0-9\\-]{0,30}(?:号院|号楼|号|室|单元|楼)");
    /** 英文街道地址：门牌号 + 街名 + 街道类型，后面可跟到邮编为止的部分。 */
    private static final Pattern EN_ADDRESS = Pattern.compile(
            "\\b\\d{1,6}\\s+(?:[A-Z][a-z]+\\s+){1,4}(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Way|Court|Ct)\\b\\.?"
                    + "(?:[^\\n]{0,60}?\\b[A-Z]{2}\\s+\\d{5}(?:-\\d{4})?\\b)?");

    public static String redact(String s) {
        if (s == null || s.isEmpty()) return s;
        String out = EMAIL.matcher(s).replaceAll("[EMAIL]");
        out = CN_ADDRESS.matcher(out).replaceAll("[ADDRESS]");
        out = EN_ADDRESS.matcher(out).replaceAll("[ADDRESS]");
        out = CN_MOBILE.matcher(out).replaceAll("[PHONE]");
        out = CN_LANDLINE.matcher(out).replaceAll("[PHONE]");
        out = NA_PHONE.matcher(out).replaceAll("[PHONE]");
        return out;
    }
}

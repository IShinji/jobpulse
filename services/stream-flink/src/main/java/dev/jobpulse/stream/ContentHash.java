package dev.jobpulse.stream;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import jobpulse.v1.JobOuterClass.Job;

/** 与 collector-go internal/model/model.go 的 fields()/ContentHash() 同一算法：时间戳不参与，cities 排序。 */
final class ContentHash {
    private ContentHash() {}

    static String[][] fields(Job j) {
        List<String> cities = new ArrayList<>(j.getCitiesList());
        cities.sort(null);
        return new String[][] {
            {"code", j.getCode()}, {"title", j.getTitle()}, {"cities", String.join("\u001f", cities)},
            {"state", j.getState()}, {"country", j.getCountry()}, {"category", j.getCategory()},
            {"recruit_type", j.getRecruitType()}, {"description", j.getDescription()},
            {"requirement", j.getRequirement()}, {"url", j.getUrl()},
        };
    }

    static String of(Job j) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            for (String[] f : fields(j)) {
                // Go 的 len() 是 UTF-8 字节数
                int n = f[1].getBytes(StandardCharsets.UTF_8).length;
                md.update((f[0] + "=" + n + ":" + f[1] + "\u001e").getBytes(StandardCharsets.UTF_8));
            }
            return HexFormat.of().formatHex(md.digest());
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    static List<String> changedFields(Job old, Job cur) {
        String[][] o = fields(old), n = fields(cur);
        List<String> out = new ArrayList<>();
        for (int i = 0; i < o.length; i++) {
            if (!o[i][1].equals(n[i][1])) {
                out.add(o[i][0]);
            }
        }
        return out;
    }
}

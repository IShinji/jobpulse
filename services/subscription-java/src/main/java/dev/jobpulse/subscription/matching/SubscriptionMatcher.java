package dev.jobpulse.subscription.matching;

import java.util.List;
import java.util.Locale;
import jobpulse.v1.JobOuterClass.Job;

/** 纯函数匹配器：大小写不敏感；关键词在标题 + JD（职责、要求）里做子串匹配。 */
public final class SubscriptionMatcher {
    private SubscriptionMatcher() {}

    public static boolean matches(SubscriptionRule rule, Job job) {
        return anyEquals(rule.sources(), List.of(job.getSource()))
                && anyEquals(rule.cities(), job.getCitiesList())
                && anyEquals(rule.categories(), List.of(job.getCategory()))
                && anyKeyword(rule.keywords(), job);
    }

    private static List<String> clean(List<String> xs) {
        return xs == null ? List.of() : xs.stream().filter(s -> s != null && !s.isBlank())
                .map(s -> s.trim().toLowerCase(Locale.ROOT)).toList();
    }

    private static boolean anyEquals(List<String> wanted, List<String> actual) {
        List<String> w = clean(wanted);
        if (w.isEmpty()) return true;
        return actual.stream().map(a -> a.trim().toLowerCase(Locale.ROOT)).anyMatch(w::contains);
    }

    private static boolean anyKeyword(List<String> keywords, Job job) {
        List<String> k = clean(keywords);
        if (k.isEmpty()) return true;
        String text = (job.getTitle() + "\n" + job.getDescription() + "\n" + job.getRequirement()).toLowerCase(Locale.ROOT);
        return k.stream().anyMatch(text::contains);
    }
}

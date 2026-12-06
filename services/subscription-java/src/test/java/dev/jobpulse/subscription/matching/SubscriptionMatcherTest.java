package dev.jobpulse.subscription.matching;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import jobpulse.v1.JobOuterClass.Job;
import org.junit.jupiter.api.Test;

class SubscriptionMatcherTest {

    private final Job job = Job.newBuilder()
            .setKey("ByteDance:1").setSource("ByteDance").setTitle("Senior Backend Engineer")
            .addCities("San Jose").addCities("Seattle").setCategory("Engineering")
            .setDescription("Build Kafka pipelines in Java").build();

    private static SubscriptionRule rule(List<String> sources, List<String> keywords, List<String> cities, List<String> categories) {
        return new SubscriptionRule(sources, keywords, cities, categories);
    }

    @Test
    void emptyRuleMatchesEverything() {
        assertThat(SubscriptionMatcher.matches(rule(List.of(), List.of(), List.of(), List.of()), job)).isTrue();
    }

    @Test
    void fieldsAreAndedListsAreOred() {
        assertThat(SubscriptionMatcher.matches(rule(List.of("bytedance", "Google"), List.of("rust", "kafka"), List.of("seattle"), List.of()), job)).isTrue();
        assertThat(SubscriptionMatcher.matches(rule(List.of("Google"), List.of("kafka"), List.of(), List.of()), job)).isFalse();
        assertThat(SubscriptionMatcher.matches(rule(List.of(), List.of("kafka"), List.of("New York"), List.of()), job)).isFalse();
        assertThat(SubscriptionMatcher.matches(rule(List.of(), List.of(), List.of(), List.of("Design")), job)).isFalse();
    }

    @Test
    void keywordsSearchTitleAndJdCaseInsensitive() {
        assertThat(SubscriptionMatcher.matches(rule(List.of(), List.of("BACKEND"), List.of(), List.of()), job)).isTrue();
        assertThat(SubscriptionMatcher.matches(rule(List.of(), List.of("java"), List.of(), List.of()), job)).isTrue();
        assertThat(SubscriptionMatcher.matches(rule(List.of(), List.of("golang"), List.of(), List.of()), job)).isFalse();
    }

    @Test
    void blankKeywordIsIgnored() {
        assertThat(SubscriptionMatcher.matches(rule(List.of(), List.of("  "), List.of(), List.of()), job)).isTrue();
    }
}

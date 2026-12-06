package dev.jobpulse.stream;

import static org.junit.jupiter.api.Assertions.assertEquals;

import jobpulse.v1.JobOuterClass.Job;
import org.junit.jupiter.api.Test;

class ContentHashTest {
    @Test
    void matchesCollectorGoVector() {
        // 期望值由 collector-go 的 model.Job{Title:"工程师",Cities:{"B","A"},Description:"Go 与 Rust"}.ContentHash() 算出。
        Job j = Job.newBuilder().setSource("acme").setSourceJobId("1").setTitle("工程师")
                .addCities("B").addCities("A").setDescription("Go 与 Rust").build();
        assertEquals("abb0f73a30e0f047a50fbc5b38b6e662f39a7b9e523ad0af07ed15491c3a1e41", ContentHash.of(j));
    }
}

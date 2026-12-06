package dev.jobpulse.stream;

import static org.junit.jupiter.api.Assertions.*;

import java.time.Duration;
import java.util.List;
import java.util.stream.Collectors;
import jobpulse.v1.JobChangedOuterClass.JobChangeType;
import jobpulse.v1.JobChangedOuterClass.JobChanged;
import jobpulse.v1.JobOuterClass.Job;
import org.apache.flink.streaming.api.operators.KeyedProcessOperator;
import org.apache.flink.streaming.runtime.streamrecord.StreamRecord;
import org.apache.flink.streaming.util.KeyedOneInputStreamOperatorTestHarness;
import org.apache.flink.api.common.typeinfo.Types;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class JobChangeDetectorTest {
    private static final long OFFLINE_MS = 1_000;
    private KeyedOneInputStreamOperatorTestHarness<String, Job, JobChanged> h;

    @BeforeEach
    void setUp() throws Exception {
        h = new KeyedOneInputStreamOperatorTestHarness<>(
                new KeyedProcessOperator<>(new JobChangeDetector(Duration.ofMillis(OFFLINE_MS))),
                Job::getKey, Types.STRING);
        h.open();
    }

    @AfterEach
    void tearDown() throws Exception {
        h.close();
    }

    private static Job job(String desc) {
        return Job.newBuilder().setKey("acme:1").setSource("acme").setSourceJobId("1")
                .setTitle("Engineer").addCities("B").addCities("A").setDescription(desc).setOnline(true).build();
    }

    private List<JobChanged> out() {
        List<JobChanged> r = h.extractOutputValues();
        h.getOutput().clear();
        return r;
    }

    private List<JobChangeType> types(List<JobChanged> evs) {
        return evs.stream().map(JobChanged::getChangeType).collect(Collectors.toList());
    }

    @Test
    void firstSnapshotIsCreated() throws Exception {
        h.processElement(job("v1"), 100);
        List<JobChanged> evs = out();
        assertEquals(List.of(JobChangeType.JOB_CHANGE_TYPE_CREATED), types(evs));
        JobChanged e = evs.get(0);
        assertEquals("acme:1", e.getJobKey());
        assertEquals("v1", e.getJob().getDescription());
        assertEquals(100, e.getOccurredAt().getSeconds() * 1000 + e.getOccurredAt().getNanos() / 1_000_000);
        assertFalse(e.getEventId().isEmpty());
    }

    @Test
    void contentChangeIsUpdatedWithFields() throws Exception {
        h.processElement(job("v1"), 100);
        out();
        h.processElement(job("v2").toBuilder().setTitle("Senior").build(), 200);
        List<JobChanged> evs = out();
        assertEquals(List.of(JobChangeType.JOB_CHANGE_TYPE_UPDATED), types(evs));
        assertEquals(List.of("title", "description"), evs.get(0).getChangedFieldsList());
    }

    @Test
    void duplicateAndReorderedCitiesEmitNothing() throws Exception {
        h.processElement(job("v1"), 100);
        out();
        Job reordered = job("v1").toBuilder().clearCities().addCities("A").addCities("B").build();
        h.processElement(reordered, 200);
        assertTrue(out().isEmpty());
    }

    @Test
    void olderSnapshotArrivingOutOfOrderIsIgnored() throws Exception {
        h.processElement(job("v2"), 200);
        out();
        h.processElement(job("v1"), 150); // 乱序但未迟到（水位线仍低）
        assertTrue(out().isEmpty());
        h.processElement(job("v2"), 300);
        assertTrue(out().isEmpty(), "状态应保留较新的 v2");
    }

    @Test
    void lateRecordGoesToSideOutput() throws Exception {
        h.processElement(job("v1"), 100);
        out();
        h.processWatermark(500);
        h.processElement(job("v9"), 400);
        assertTrue(out().stream().noneMatch(e -> e.getChangeType() == JobChangeType.JOB_CHANGE_TYPE_UPDATED));
        var late = h.getSideOutput(JobChangeDetector.LATE);
        assertNotNull(late);
        assertEquals(1, late.size());
        assertEquals("v9", late.peek().getValue().getDescription());
    }

    @Test
    void offlineTimerEmitsRemovedAndIsPushedBackBySightings() throws Exception {
        h.processElement(job("v1"), 100);
        h.processElement(job("v1"), 600); // 再次看到，下线时间顺延到 1600
        out();
        h.processWatermark(1_100);
        assertTrue(out().isEmpty());
        h.processWatermark(1_600);
        List<JobChanged> evs = out();
        assertEquals(List.of(JobChangeType.JOB_CHANGE_TYPE_REMOVED), types(evs));
        assertEquals(1600, evs.get(0).getOccurredAt().getSeconds() * 1000 + evs.get(0).getOccurredAt().getNanos() / 1_000_000);
        assertFalse(evs.get(0).hasJob());
        // 下线后重新出现：与 collector-go 一致，记为 UPDATED + online
        h.processElement(job("v1"), 2_000);
        evs = out();
        assertEquals(List.of(JobChangeType.JOB_CHANGE_TYPE_UPDATED), types(evs));
        assertEquals(List.of("online"), evs.get(0).getChangedFieldsList());
    }

    @Test
    void explicitOfflineSnapshotEmitsRemoved() throws Exception {
        h.processElement(job("v1"), 100);
        out();
        h.processElement(job("v1").toBuilder().setOnline(false).build(), 200);
        assertEquals(List.of(JobChangeType.JOB_CHANGE_TYPE_REMOVED), types(out()));
        h.processWatermark(5_000);
        assertTrue(out().isEmpty(), "已下线不应再由 timer 重复发 REMOVED");
    }

    @Test
    void eventIdIsDeterministic() {
        assertEquals(JobChangeDetector.eventId("k", JobChangeType.JOB_CHANGE_TYPE_CREATED, "h", 1),
                JobChangeDetector.eventId("k", JobChangeType.JOB_CHANGE_TYPE_CREATED, "h", 1));
        assertNotEquals(JobChangeDetector.eventId("k", JobChangeType.JOB_CHANGE_TYPE_CREATED, "h", 1),
                JobChangeDetector.eventId("k", JobChangeType.JOB_CHANGE_TYPE_CREATED, "h", 2));
    }

    @Test
    void stateTtlIsEnabled() {
        assertTrue(JobChangeDetector.ttlConfig(Duration.ofDays(30)).isEnabled());
    }
}

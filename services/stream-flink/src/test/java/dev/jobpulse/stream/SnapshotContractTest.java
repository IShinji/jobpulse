package dev.jobpulse.stream;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import jobpulse.v1.JobOuterClass.Job;
import org.junit.jupiter.api.Test;

/** collector-go 发到 jobpulse.job_snapshots 的字节（Go 侧 golden）能被本作业的反序列化器解析。 */
class SnapshotContractTest {
    static final Path GOLDEN = Path.of("../collector-go/internal/events/testdata/job_snapshot.golden.bin");

    @Test
    void parsesCollectorGoSnapshot() throws Exception {
        Job j = new JobChangeJob.JobDeserializer().deserialize(Files.readAllBytes(GOLDEN));
        assertEquals("acme:42", j.getKey());
        assertEquals("acme", j.getSource());
        assertEquals("42", j.getSourceJobId());
        assertEquals("Backend Engineer", j.getTitle());
        assertEquals(List.of("Seattle", "Remote"), j.getCitiesList());
        assertEquals("https://example.org/jobs/42", j.getUrl());
        assertTrue(j.getOnline());
        // 2026-12-06T12:00:00Z：作为事件时间。
        assertEquals(1796558400_000L, JobChangeJob.eventTime(j, -1));
        assertEquals(64, ContentHash.of(j).length());
    }
}

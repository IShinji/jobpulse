package dev.jobpulse.stream;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.google.protobuf.Timestamp;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import jobpulse.v1.JobChangedOuterClass.JobChangeType;
import jobpulse.v1.JobChangedOuterClass.JobChanged;
import jobpulse.v1.JobOuterClass.Job;
import org.apache.flink.api.common.typeinfo.TypeInformation;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.util.CloseableIterator;
import org.junit.jupiter.api.Test;

/** 本地 MiniCluster 端到端：watermark 策略 + keyBy + 检测算子。 */
class JobChangePipelineIT {
    private static Job snap(String key, String desc, long ms) {
        return Job.newBuilder().setKey(key).setTitle("T").setDescription(desc).setOnline(true)
                .setLastSeenAt(Timestamp.newBuilder().setSeconds(ms / 1000)).build();
    }

    @Test
    void detectsCreateUpdateDuplicateAndRemoval() throws Exception {
        StreamExecutionEnvironment env = StreamExecutionEnvironment.getExecutionEnvironment();
        env.setParallelism(2);
        List<Job> input = List.of(
                snap("a:1", "v1", 1_000), snap("b:1", "x", 1_000),
                snap("a:1", "v2", 2_000), snap("a:1", "v2", 3_000));
        List<String> got = new ArrayList<>();
        try (CloseableIterator<JobChanged> it = env.fromData(input, TypeInformation.of(Job.class))
                .assignTimestampsAndWatermarks(JobChangeJob.watermarks(Duration.ofSeconds(1), Duration.ofMinutes(1)))
                .keyBy(Job::getKey)
                .process(new JobChangeDetector(Duration.ofHours(1)))
                .executeAndCollect()) {
            it.forEachRemaining(e -> got.add(e.getJobKey() + "/" + e.getChangeType()));
        }
        got.sort(null);
        // 有限输入结束时发出最大 watermark，下线 timer 全部触发。
        assertEquals(List.of(
                "a:1/" + JobChangeType.JOB_CHANGE_TYPE_CREATED,
                "a:1/" + JobChangeType.JOB_CHANGE_TYPE_REMOVED,
                "a:1/" + JobChangeType.JOB_CHANGE_TYPE_UPDATED,
                "b:1/" + JobChangeType.JOB_CHANGE_TYPE_CREATED,
                "b:1/" + JobChangeType.JOB_CHANGE_TYPE_REMOVED), got);
    }
}

package dev.jobpulse.stream;

import java.time.Duration;
import jobpulse.v1.JobChangedOuterClass.JobChanged;
import jobpulse.v1.JobOuterClass.Job;
import org.apache.flink.api.common.eventtime.WatermarkStrategy;
import org.apache.flink.api.common.serialization.DeserializationSchema;
import org.apache.flink.api.common.serialization.SerializationSchema;
import org.apache.flink.api.common.typeinfo.TypeInformation;
import org.apache.flink.connector.base.DeliveryGuarantee;
import org.apache.flink.connector.kafka.sink.KafkaRecordSerializationSchema;
import org.apache.flink.connector.kafka.sink.KafkaSink;
import org.apache.flink.connector.kafka.source.KafkaSource;
import org.apache.flink.connector.kafka.source.enumerator.initializer.OffsetsInitializer;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.datastream.SingleOutputStreamOperator;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;

/**
 * 作业入口：Kafka(原始岗位快照, protobuf Job, key=job_key) → 变更检测 → Kafka(JobChanged)。
 * 配置全部走环境变量，见 README。
 */
public final class JobChangeJob {
    private JobChangeJob() {}

    static String env(String k, String def) {
        String v = System.getenv(k);
        return v == null || v.isBlank() ? def : v;
    }

    /** 事件时间取 last_seen_at（毫秒）；缺失时退回 Kafka 记录时间戳。 */
    static long eventTime(Job j, long recordTs) {
        if (j.hasLastSeenAt()) {
            return j.getLastSeenAt().getSeconds() * 1000 + j.getLastSeenAt().getNanos() / 1_000_000;
        }
        return recordTs;
    }

    static WatermarkStrategy<Job> watermarks(Duration outOfOrder, Duration idle) {
        return WatermarkStrategy.<Job>forBoundedOutOfOrderness(outOfOrder)
                .withTimestampAssigner((j, ts) -> eventTime(j, ts))
                .withIdleness(idle);
    }

    public static void main(String[] args) throws Exception {
        String brokers = env("KAFKA_BROKERS", "localhost:19092");
        Duration outOfOrder = Duration.ofMinutes(Long.parseLong(env("OUT_OF_ORDER_MINUTES", "10")));
        Duration offline = Duration.ofHours(Long.parseLong(env("OFFLINE_AFTER_HOURS", "48")));
        Duration ttl = Duration.ofDays(Long.parseLong(env("STATE_TTL_DAYS", "30")));

        StreamExecutionEnvironment env = StreamExecutionEnvironment.getExecutionEnvironment();
        env.enableCheckpointing(Long.parseLong(env("CHECKPOINT_MS", "60000")));

        KafkaSource<Job> source = KafkaSource.<Job>builder()
                .setBootstrapServers(brokers)
                .setTopics(env("SNAPSHOT_TOPIC", "jobpulse.job_snapshots"))
                .setGroupId(env("GROUP_ID", "stream-flink"))
                .setStartingOffsets(OffsetsInitializer.earliest())
                .setValueOnlyDeserializer(new JobDeserializer())
                .build();

        SingleOutputStreamOperator<JobChanged> changes = env
                .fromSource(source, watermarks(outOfOrder, Duration.ofMinutes(5)), "job-snapshots")
                .keyBy(Job::getKey)
                .process(new JobChangeDetector(offline, ttl))
                .name("detect-changes")
                .uid("detect-changes");

        changes.sinkTo(KafkaSink.<JobChanged>builder()
                .setBootstrapServers(brokers)
                .setDeliveryGuarantee(DeliveryGuarantee.AT_LEAST_ONCE) // 消费端按 event_id 幂等
                .setRecordSerializer(KafkaRecordSerializationSchema.<JobChanged>builder()
                        .setTopic(env("CHANGES_TOPIC", "jobpulse.job_changed.stream"))
                        .setKeySerializationSchema((SerializationSchema<JobChanged>) e -> e.getJobKey().getBytes())
                        .setValueSerializationSchema((SerializationSchema<JobChanged>) JobChanged::toByteArray)
                        .build())
                .build()).name("job-changed-sink");

        DataStream<Job> late = changes.getSideOutput(JobChangeDetector.LATE);
        late.sinkTo(KafkaSink.<Job>builder()
                .setBootstrapServers(brokers)
                .setRecordSerializer(KafkaRecordSerializationSchema.<Job>builder()
                        .setTopic(env("LATE_TOPIC", "jobpulse.job_snapshots.late"))
                        .setValueSerializationSchema((SerializationSchema<Job>) Job::toByteArray)
                        .build())
                .build()).name("late-sink");

        env.execute("jobpulse-job-change-detector");
    }

    static final class JobDeserializer implements DeserializationSchema<Job> {
        @Override
        public Job deserialize(byte[] message) throws java.io.IOException {
            return Job.parseFrom(message);
        }

        @Override
        public boolean isEndOfStream(Job next) {
            return false;
        }

        @Override
        public TypeInformation<Job> getProducedType() {
            return TypeInformation.of(Job.class);
        }
    }
}

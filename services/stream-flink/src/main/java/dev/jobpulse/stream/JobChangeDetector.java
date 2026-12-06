package dev.jobpulse.stream;

import com.google.protobuf.Timestamp;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import jobpulse.v1.JobChangedOuterClass.JobChangeType;
import jobpulse.v1.JobChangedOuterClass.JobChanged;
import jobpulse.v1.JobOuterClass.Job;
import org.apache.flink.api.common.functions.OpenContext;
import org.apache.flink.api.common.state.StateTtlConfig;
import org.apache.flink.api.common.state.ValueState;
import org.apache.flink.api.common.state.ValueStateDescriptor;
import org.apache.flink.api.common.typeinfo.Types;
import org.apache.flink.streaming.api.functions.KeyedProcessFunction;
import org.apache.flink.util.Collector;
import org.apache.flink.util.OutputTag;

/**
 * 按 job_key 保存上一份快照，比对内容哈希产出 JobChanged。
 *
 * <ul>
 *   <li>事件时间 = 快照的 last_seen_at（由 watermark 策略赋给记录时间戳）。
 *   <li>时间戳低于当前 watermark 的快照是迟到数据，写入侧输出 {@link #LATE}，不改状态。
 *   <li>未迟到但比状态里更旧的快照（乱序）直接忽略，避免把新内容“回滚”成旧内容。
 *   <li>每次看到岗位就把事件时间 timer 顺延到 last_seen + offlineAfter；timer 触发即 REMOVED。
 *   <li>状态带 TTL（处理时间），长期不再出现的 key 会被清理。
 * </ul>
 */
public class JobChangeDetector extends KeyedProcessFunction<String, Job, JobChanged> {
    public static final OutputTag<Job> LATE = new OutputTag<>("late-snapshots") {};
    static final Duration DEFAULT_STATE_TTL = Duration.ofDays(30);

    private final long offlineAfterMs;
    private final Duration stateTtl;

    private transient ValueState<byte[]> lastJob; // 上一份快照（protobuf 字节）
    private transient ValueState<String> lastHash;
    private transient ValueState<Long> lastTs; // 上一份快照的事件时间
    private transient ValueState<Long> timerTs; // 当前登记的下线 timer
    private transient ValueState<Boolean> online;

    public JobChangeDetector(Duration offlineAfter) {
        this(offlineAfter, DEFAULT_STATE_TTL);
    }

    public JobChangeDetector(Duration offlineAfter, Duration stateTtl) {
        if (stateTtl.compareTo(offlineAfter) <= 0) {
            throw new IllegalArgumentException("stateTtl 必须大于 offlineAfter，否则 timer 触发前状态已被清掉");
        }
        this.offlineAfterMs = offlineAfter.toMillis();
        this.stateTtl = stateTtl;
    }

    static StateTtlConfig ttlConfig(Duration ttl) {
        return StateTtlConfig.newBuilder(ttl)
                .setUpdateType(StateTtlConfig.UpdateType.OnCreateAndWrite)
                .setStateVisibility(StateTtlConfig.StateVisibility.NeverReturnExpired)
                .cleanupFullSnapshot()
                .build();
    }

    private <T> ValueState<T> state(String name, org.apache.flink.api.common.typeinfo.TypeInformation<T> t) {
        ValueStateDescriptor<T> d = new ValueStateDescriptor<>(name, t);
        d.enableTimeToLive(ttlConfig(stateTtl));
        return getRuntimeContext().getState(d);
    }

    @Override
    public void open(OpenContext ctx) {
        lastJob = state("last-job", org.apache.flink.api.common.typeinfo.PrimitiveArrayTypeInfo.BYTE_PRIMITIVE_ARRAY_TYPE_INFO);
        lastHash = state("last-hash", Types.STRING);
        lastTs = state("last-ts", Types.LONG);
        timerTs = state("timer-ts", Types.LONG);
        online = state("online", Types.BOOLEAN);
    }

    @Override
    public void processElement(Job job, Context ctx, Collector<JobChanged> out) throws Exception {
        Long ts = ctx.timestamp();
        if (ts == null) {
            throw new IllegalStateException("缺少事件时间戳：作业须先 assignTimestampsAndWatermarks");
        }
        if (ts < ctx.timerService().currentWatermark()) {
            ctx.output(LATE, job);
            return;
        }
        Long prevTs = lastTs.value();
        if (prevTs != null && ts < prevTs) {
            return; // 乱序的旧快照
        }
        String key = ctx.getCurrentKey();
        String hash = ContentHash.of(job);
        String prevHash = lastHash.value();
        boolean wasOnline = Boolean.TRUE.equals(online.value());

        if (!job.getOnline()) { // 源头明确下线
            if (prevHash != null && wasOnline) {
                cancelTimer(ctx);
                out.collect(event(key, JobChangeType.JOB_CHANGE_TYPE_REMOVED, null, List.of(), "removed", ts));
            }
            remember(job, hash, ts, false);
            return;
        }

        if (prevHash == null) {
            out.collect(event(key, JobChangeType.JOB_CHANGE_TYPE_CREATED, job, List.of(), hash, ts));
        } else if (!prevHash.equals(hash) || !wasOnline) {
            List<String> fields = prevHash.equals(hash)
                    ? new ArrayList<>()
                    : ContentHash.changedFields(Job.parseFrom(lastJob.value()), job);
            if (!wasOnline) {
                fields.add("online");
            }
            out.collect(event(key, JobChangeType.JOB_CHANGE_TYPE_UPDATED, job, fields, hash, ts));
        }
        remember(job, hash, ts, true);
        cancelTimer(ctx);
        long t = ts + offlineAfterMs;
        ctx.timerService().registerEventTimeTimer(t);
        timerTs.update(t);
    }

    @Override
    public void onTimer(long timestamp, OnTimerContext ctx, Collector<JobChanged> out) throws Exception {
        Long t = timerTs.value();
        if (t == null || t != timestamp || !Boolean.TRUE.equals(online.value())) {
            return;
        }
        timerTs.clear();
        online.update(false);
        out.collect(event(ctx.getCurrentKey(), JobChangeType.JOB_CHANGE_TYPE_REMOVED, null, List.of(), "removed", timestamp));
    }

    private void cancelTimer(Context ctx) throws Exception {
        Long t = timerTs.value();
        if (t != null) {
            ctx.timerService().deleteEventTimeTimer(t);
            timerTs.clear();
        }
    }

    private void remember(Job job, String hash, long ts, boolean isOnline) throws Exception {
        lastJob.update(job.toByteArray());
        lastHash.update(hash);
        lastTs.update(ts);
        online.update(isOnline);
    }

    private static JobChanged event(String key, JobChangeType t, Job job, List<String> fields, String hash, long ts) {
        JobChanged.Builder b = JobChanged.newBuilder()
                .setEventId(eventId(key, t, hash, ts))
                .setJobKey(key)
                .setChangeType(t)
                .setOccurredAt(Timestamp.newBuilder().setSeconds(Math.floorDiv(ts, 1000))
                        .setNanos((int) Math.floorMod(ts, 1000) * 1_000_000))
                .addAllChangedFields(fields);
        if (job != null) {
            b.setJob(job);
        }
        return b.build();
    }

    /** 事件 ID 由 key、类型、内容哈希、事件时间决定；作业从 checkpoint 重放时得到相同 ID，消费端可幂等。 */
    static String eventId(String key, JobChangeType t, String hash, long ts) {
        try {
            byte[] d = MessageDigest.getInstance("SHA-256")
                    .digest((key + "|" + t.getNumber() + "|" + hash + "|" + ts).getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(d, 0, 16);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}

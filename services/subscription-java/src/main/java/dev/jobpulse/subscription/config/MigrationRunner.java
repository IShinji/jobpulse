package dev.jobpulse.subscription.config;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.stream.Stream;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.SmartInitializingSingleton;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * 按文件名顺序执行仓库根 migrations/*.sql（每个文件都是幂等的 IF NOT EXISTS）。
 * 在所有单例创建完、Kafka 监听器启动之前运行；jobpulse.migrations 为空则跳过（由外部负责建表）。
 */
@Component
public class MigrationRunner implements SmartInitializingSingleton {
    private static final Logger log = LoggerFactory.getLogger(MigrationRunner.class);
    private static final long LOCK_ID = 0x4a6f6250756c7365L; // 多实例同时启动时用 advisory lock 串行

    private final JdbcTemplate jdbc;
    private final TransactionTemplate tx;
    private final JobpulseProperties props;

    public MigrationRunner(JdbcTemplate jdbc, TransactionTemplate tx, JobpulseProperties props) {
        this.jdbc = jdbc;
        this.tx = tx;
        this.props = props;
    }

    @Override
    public void afterSingletonsInstantiated() {
        String dir = props.migrations();
        if (dir == null || dir.isBlank()) {
            log.info("未配置 jobpulse.migrations，跳过建表");
            return;
        }
        List<Path> files;
        try (Stream<Path> s = Files.list(Path.of(dir))) {
            files = s.filter(p -> p.getFileName().toString().endsWith(".sql")).sorted().toList();
        } catch (IOException e) {
            throw new IllegalStateException("读取 migrations 目录失败: " + dir, e);
        }
        tx.executeWithoutResult(st -> {
            jdbc.execute("SELECT pg_advisory_xact_lock(" + LOCK_ID + ")");
            for (Path f : files) {
                try {
                    jdbc.execute(Files.readString(f));
                } catch (IOException e) {
                    throw new IllegalStateException("读取 " + f + " 失败", e);
                }
                log.info("已执行迁移 {}", f.getFileName());
            }
        });
    }
}

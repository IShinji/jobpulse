package dev.jobpulse.subscription.mybatis;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import javax.sql.DataSource;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.autoconfigure.jdbc.DataSourceAutoConfiguration;
import org.springframework.boot.autoconfigure.jdbc.DataSourceTransactionManagerAutoConfiguration;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.jdbc.core.JdbcTemplate;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

/**
 * MyBatis-Plus 持久层集成测试：只起 Postgres（不起 Kafka / Web），与 JPA 的集成测试上下文互不影响。
 * 表结构来自仓库根 migrations/。
 */
@SpringBootTest(classes = {MpPersistenceConfig.class, DataSourceAutoConfiguration.class,
        DataSourceTransactionManagerAutoConfiguration.class,
        org.springframework.boot.autoconfigure.jdbc.JdbcTemplateAutoConfiguration.class,
        com.baomidou.mybatisplus.autoconfigure.MybatisPlusAutoConfiguration.class})
@org.springframework.test.context.ActiveProfiles("mybatis")
class MpSubscriptionStoreIT {

    @ServiceConnection
    static final PostgreSQLContainer<?> PG = new PostgreSQLContainer<>(
            DockerImageName.parse("pgvector/pgvector:pg16").asCompatibleSubstituteFor("postgres"));

    static {
        PG.start();
    }

    @BeforeAll
    static void migrate() throws Exception {
        try (var c = java.sql.DriverManager.getConnection(PG.getJdbcUrl(), PG.getUsername(), PG.getPassword());
             var st = c.createStatement()) {
            var dir = Path.of(System.getProperty("jobpulse.migrations"));
            try (var files = Files.list(dir)) {
                for (Path f : files.filter(p -> p.toString().endsWith(".sql")).sorted().toList()) {
                    st.execute(Files.readString(f));
                }
            }
        }
    }

    @Autowired MpSubscriptionStore store;
    @Autowired JdbcTemplate jdbc;
    @Autowired DataSource ds;

    UUID newUser() {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO users(user_id,email,password_hash) VALUES (?,?,'x')", id, id + "@example.org");
        return id;
    }

    MpSubscription sub(UUID user, String keyword) {
        MpSubscription s = new MpSubscription(user);
        s.apply(List.of("boss"), List.of(keyword), List.of("上海", "北京"), List.of(), (short) 1, "a@example.org", true);
        return s;
    }

    @Test
    void roundTripArraysAndOwnership() {
        UUID u = newUser(), other = newUser();
        MpSubscription s = store.save(sub(u, "java"));

        MpSubscription got = store.findByIdAndUserId(s.getId(), u).orElseThrow();
        assertThat(got.getKeywords()).containsExactly("java");
        assertThat(got.getCities()).containsExactly("上海", "北京");
        assertThat(got.getCategories()).isEmpty();
        assertThat(got.getCreatedAt()).isNotNull();
        assertThat(store.findByIdAndUserId(s.getId(), other)).isEmpty();
    }

    @Test
    void updateAndDelete() {
        UUID u = newUser();
        MpSubscription s = store.save(sub(u, "java"));
        s.apply(List.of(), List.of("rust"), List.of(), List.of(), (short) 2, "https://hooks.example.org/x", false);
        store.update(s);
        MpSubscription got = store.findByIdAndUserId(s.getId(), u).orElseThrow();
        assertThat(got.getKeywords()).containsExactly("rust");
        assertThat(got.isActive()).isFalse();
        assertThat(store.delete(s.getId(), u)).isTrue();
        assertThat(store.delete(s.getId(), u)).isFalse();
    }

    @Test
    void listOrderedByCreatedAtAndPaged() throws Exception {
        UUID u = newUser();
        List<UUID> ids = new ArrayList<>();
        for (int i = 0; i < 5; i++) {
            ids.add(store.save(sub(u, "k" + i)).getId());
            Thread.sleep(5);
        }
        assertThat(store.listByUser(u)).extracting(MpSubscription::getId).containsExactlyElementsOf(ids);
        var page = store.pageByUser(u, 2, 2);
        assertThat(page.getTotal()).isEqualTo(5);
        assertThat(page.getRecords()).extracting(MpSubscription::getId).containsExactly(ids.get(2), ids.get(3));
    }

    @Test
    void batchInsertAndDynamicFilter() {
        UUID u = newUser();
        List<MpSubscription> batch = new ArrayList<>();
        for (int i = 0; i < 20; i++) batch.add(sub(u, i % 2 == 0 ? "java" : "go"));
        batch.get(0).apply(List.of(), List.of("java"), List.of(), List.of(), (short) 1, "a@example.org", false);
        assertThat(store.saveBatch(batch)).isEqualTo(20);
        // 动态条件：关键词命中（数组包含）且 active
        assertThat(store.search(u, "java", true)).hasSize(9);
        assertThat(store.search(u, "java", null)).hasSize(10);
        assertThat(store.search(u, null, null)).hasSize(20);
    }
}

package dev.jobpulse.subscription.mssql;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.testcontainers.containers.MSSQLServerContainer;

/** SQL Server 集成测试：真实 mssql/server:2022（有 arm64），验证迁移脚本、存储过程语义与索引。 */
class MssqlSubscriptionRepositoryIT {

    static final MSSQLServerContainer<?> MSSQL =
            new MSSQLServerContainer<>("mcr.microsoft.com/mssql/server:2022-latest").acceptLicense();
    static JdbcTemplate jdbc;
    static MssqlSubscriptionRepository repo;

    @BeforeAll
    static void start() {
        MSSQL.start();
        var ds = new DriverManagerDataSource(MSSQL.getJdbcUrl(), MSSQL.getUsername(), MSSQL.getPassword());
        jdbc = new JdbcTemplate(ds);
        repo = new MssqlSubscriptionRepository(jdbc);
        repo.migrate();
        repo.migrate(); // 幂等：重复执行不报错
    }

    @Test
    void procedureMatchesKeywordAndCityWithOrAndEmptyMeansAny() {
        UUID u = UUID.randomUUID();
        UUID java = repo.create(u, (short) 1, "a@example.org", true, List.of("java", "go"), List.of("上海"));
        UUID anyCity = repo.create(u, (short) 1, "b@example.org", true, List.of("java"), List.of());
        UUID anything = repo.create(u, (short) 1, "c@example.org", true, List.of(), List.of());
        UUID inactive = repo.create(u, (short) 1, "d@example.org", false, List.of("java"), List.of());
        UUID rust = repo.create(u, (short) 1, "e@example.org", true, List.of("rust"), List.of("上海"));

        var ids = repo.match("java", "上海").stream().map(MssqlSubscriptionRepository.Match::subscriptionId).toList();
        assertThat(ids).contains(java, anyCity, anything).doesNotContain(inactive, rust);

        var beijing = repo.match("java", "北京").stream().map(MssqlSubscriptionRepository.Match::subscriptionId).toList();
        assertThat(beijing).contains(anyCity, anything).doesNotContain(java);
    }

    @Test
    void keywordIndexExists() {
        Integer n = jdbc.queryForObject(
                "SELECT COUNT(*) FROM sys.indexes WHERE name = 'ix_subscription_keywords_keyword'", Integer.class);
        assertThat(n).isEqualTo(1);
    }
}

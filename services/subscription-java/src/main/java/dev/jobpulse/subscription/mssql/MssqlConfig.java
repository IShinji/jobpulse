package dev.jobpulse.subscription.mssql;

import javax.sql.DataSource;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

/**
 * SQL Server 数据源：只在 profile=mssql 时启用，是独立的可选存储，不替换默认的 Postgres/JPA 路径。
 * 连接串走环境变量（MSSQL_URL / MSSQL_USER / MSSQL_PASSWORD），仓库里不放真实凭据。
 */
@Configuration
@Profile("mssql")
public class MssqlConfig {

    @Bean
    DataSource mssqlDataSource(org.springframework.core.env.Environment env) {
        DriverManagerDataSource ds = new DriverManagerDataSource();
        ds.setUrl(env.getProperty("jobpulse.mssql.url", "jdbc:sqlserver://localhost:14331;databaseName=jobpulse;encrypt=false"));
        ds.setUsername(env.getProperty("jobpulse.mssql.user", "sa"));
        ds.setPassword(env.getProperty("jobpulse.mssql.password", ""));
        return ds;
    }

    @Bean
    MssqlSubscriptionRepository mssqlSubscriptionRepository(DataSource mssqlDataSource) {
        return new MssqlSubscriptionRepository(new JdbcTemplate(mssqlDataSource));
    }
}

package dev.jobpulse.subscription.mssql;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.simple.SimpleJdbcCall;

/** SQL Server 上的订阅存储：写入用参数化 SQL，匹配走存储过程 dbo.usp_match_subscriptions。 */
public class MssqlSubscriptionRepository {

    public record Match(UUID subscriptionId, UUID userId, short channel, String target) {}

    private static final List<String> SCRIPTS =
            List.of("mssql/001_schema.sql", "mssql/002_procedures.sql", "mssql/003_indexes.sql");

    private final JdbcTemplate jdbc;

    public MssqlSubscriptionRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    /** 按顺序执行 classpath 下的 T-SQL 脚本（均幂等）。 */
    public void migrate() {
        for (String s : SCRIPTS) {
            try (InputStream in = getClass().getClassLoader().getResourceAsStream(s)) {
                if (in == null) throw new IllegalStateException("缺少脚本 " + s);
                jdbc.execute(new String(in.readAllBytes(), StandardCharsets.UTF_8));
            } catch (IOException e) {
                throw new IllegalStateException("读取 " + s + " 失败", e);
            }
        }
    }

    public UUID create(UUID userId, short channel, String target, boolean active,
                       List<String> keywords, List<String> cities) {
        UUID id = UUID.randomUUID();
        jdbc.update("INSERT INTO dbo.subscriptions(subscription_id,user_id,channel,target,active) VALUES (?,?,?,?,?)",
                id.toString(), userId.toString(), channel, target, active);
        for (String k : keywords) {
            jdbc.update("INSERT INTO dbo.subscription_keywords(subscription_id,keyword) VALUES (?,?)", id.toString(), k);
        }
        for (String c : cities) {
            jdbc.update("INSERT INTO dbo.subscription_cities(subscription_id,city) VALUES (?,?)", id.toString(), c);
        }
        return id;
    }

    public List<Match> match(String keyword, String city) {
        var call = new SimpleJdbcCall(jdbc).withSchemaName("dbo").withProcedureName("usp_match_subscriptions")
                .returningResultSet("rows", (rs, i) -> new Match(
                        UUID.fromString(rs.getString("subscription_id")), UUID.fromString(rs.getString("user_id")),
                        rs.getShort("channel"), rs.getString("target")));
        @SuppressWarnings("unchecked")
        List<Match> rows = (List<Match>) call.execute(new org.springframework.jdbc.core.namedparam.MapSqlParameterSource()
                .addValue("keyword", keyword).addValue("city", city)).get("rows");
        return rows;
    }
}

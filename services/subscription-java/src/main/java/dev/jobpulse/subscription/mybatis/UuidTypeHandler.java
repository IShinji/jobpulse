package dev.jobpulse.subscription.mybatis;

import java.sql.CallableStatement;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.UUID;
import org.apache.ibatis.type.BaseTypeHandler;
import org.apache.ibatis.type.JdbcType;

/** MyBatis 没有内置 UUID 处理器（JPA/Hibernate 内置），Postgres uuid 列走 setObject/getObject。 */
public class UuidTypeHandler extends BaseTypeHandler<UUID> {
    @Override
    public void setNonNullParameter(PreparedStatement ps, int i, UUID p, JdbcType t) throws SQLException {
        ps.setObject(i, p);
    }

    @Override
    public UUID getNullableResult(ResultSet rs, String col) throws SQLException {
        return rs.getObject(col, UUID.class);
    }

    @Override
    public UUID getNullableResult(ResultSet rs, int idx) throws SQLException {
        return rs.getObject(idx, UUID.class);
    }

    @Override
    public UUID getNullableResult(CallableStatement cs, int idx) throws SQLException {
        return cs.getObject(idx, UUID.class);
    }
}

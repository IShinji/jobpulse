package dev.jobpulse.subscription.mybatis;

import java.sql.Array;
import java.sql.CallableStatement;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.List;
import org.apache.ibatis.type.BaseTypeHandler;
import org.apache.ibatis.type.JdbcType;

/** TEXT[] 与 List&lt;String&gt; 互转（JPA 侧靠 @JdbcTypeCode(SqlTypes.ARRAY) 一行搞定，这里要自己写）。 */
public class StringListTypeHandler extends BaseTypeHandler<List<String>> {

    @Override
    public void setNonNullParameter(PreparedStatement ps, int i, List<String> p, JdbcType t) throws SQLException {
        ps.setArray(i, ps.getConnection().createArrayOf("text", p.toArray(new String[0])));
    }

    @Override
    public List<String> getNullableResult(ResultSet rs, String col) throws SQLException {
        return toList(rs.getArray(col));
    }

    @Override
    public List<String> getNullableResult(ResultSet rs, int idx) throws SQLException {
        return toList(rs.getArray(idx));
    }

    @Override
    public List<String> getNullableResult(CallableStatement cs, int idx) throws SQLException {
        return toList(cs.getArray(idx));
    }

    private static List<String> toList(Array a) throws SQLException {
        return a == null ? List.of() : List.of((String[]) a.getArray());
    }
}

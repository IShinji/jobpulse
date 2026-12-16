package dev.jobpulse.subscription.mybatis;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.core.batch.MybatisBatch;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.apache.ibatis.executor.BatchResult;
import org.apache.ibatis.session.SqlSessionFactory;

/** 与 JPA 的 SubscriptionRepository 对应的 MyBatis-Plus 实现（再加分页、批量、动态条件）。 */
public class MpSubscriptionStore {
    private final MpSubscriptionMapper mapper;
    private final SqlSessionFactory factory;

    public MpSubscriptionStore(MpSubscriptionMapper mapper, SqlSessionFactory factory) {
        this.mapper = mapper;
        this.factory = factory;
    }

    private static LambdaQueryWrapper<MpSubscription> byUser(UUID userId) {
        return new LambdaQueryWrapper<MpSubscription>().eq(MpSubscription::getUserId, userId);
    }

    public MpSubscription save(MpSubscription s) {
        mapper.insert(s);
        return s;
    }

    public void update(MpSubscription s) {
        mapper.updateById(s);
    }

    public Optional<MpSubscription> findByIdAndUserId(UUID id, UUID userId) {
        return Optional.ofNullable(mapper.selectOne(byUser(userId).eq(MpSubscription::getId, id)));
    }

    public List<MpSubscription> listByUser(UUID userId) {
        return mapper.selectList(byUser(userId).orderByAsc(MpSubscription::getCreatedAt));
    }

    /** 页码从 1 开始；PaginationInnerInterceptor 自动补 count 与 LIMIT/OFFSET。 */
    public IPage<MpSubscription> pageByUser(UUID userId, long page, long size) {
        return mapper.selectPage(new Page<>(page, size), byUser(userId).orderByAsc(MpSubscription::getCreatedAt));
    }

    public boolean delete(UUID id, UUID userId) {
        return mapper.delete(byUser(userId).eq(MpSubscription::getId, id)) > 0;
    }

    /** JDBC 批量插入（一个 batch session），返回受影响行数。 */
    public int saveBatch(List<MpSubscription> list) {
        List<BatchResult> rs = new MybatisBatch<>(factory, list)
                .execute(new MybatisBatch.Method<MpSubscription>(MpSubscriptionMapper.class).insert());
        int n = 0;
        for (BatchResult r : rs) for (int c : r.getUpdateCounts()) n += c;
        return n;
    }

    /** 动态条件：keyword 非空时用 PG 数组 ANY；active 非空时过滤。 */
    public List<MpSubscription> search(UUID userId, String keyword, Boolean active) {
        LambdaQueryWrapper<MpSubscription> w = byUser(userId);
        if (keyword != null) w.apply("{0} = ANY(keywords)", keyword);
        if (active != null) w.eq(MpSubscription::isActive, active);
        return mapper.selectList(w.orderByAsc(MpSubscription::getCreatedAt));
    }
}

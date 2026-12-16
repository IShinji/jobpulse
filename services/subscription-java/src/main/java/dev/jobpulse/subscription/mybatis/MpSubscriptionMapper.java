package dev.jobpulse.subscription.mybatis;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;

/** 继承 BaseMapper 即得到单表 CRUD / 分页 / 条件构造，不用写 SQL。 */
public interface MpSubscriptionMapper extends BaseMapper<MpSubscription> {}

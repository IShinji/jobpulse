package dev.jobpulse.subscription.mybatis;

import com.baomidou.mybatisplus.annotation.DbType;
import com.baomidou.mybatisplus.extension.plugins.MybatisPlusInterceptor;
import com.baomidou.mybatisplus.extension.plugins.inner.PaginationInnerInterceptor;
import org.mybatis.spring.annotation.MapperScan;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;

/** MyBatis-Plus 持久层入口：只在 profile=mybatis 时启用，默认路径仍是 JPA。 */
@Configuration
@Profile("mybatis")
@MapperScan(basePackageClasses = MpSubscriptionMapper.class)
public class MpPersistenceConfig {

    @Bean
    MybatisPlusInterceptor mybatisPlusInterceptor() {
        MybatisPlusInterceptor i = new MybatisPlusInterceptor();
        i.addInnerInterceptor(new PaginationInnerInterceptor(DbType.POSTGRE_SQL));
        return i;
    }

    @Bean
    com.baomidou.mybatisplus.autoconfigure.ConfigurationCustomizer uuidHandler() {
        return cfg -> cfg.getTypeHandlerRegistry().register(java.util.UUID.class, new UuidTypeHandler());
    }

    @Bean
    MpSubscriptionStore mpSubscriptionStore(MpSubscriptionMapper mapper,
                                            org.apache.ibatis.session.SqlSessionFactory factory) {
        return new MpSubscriptionStore(mapper, factory);
    }
}

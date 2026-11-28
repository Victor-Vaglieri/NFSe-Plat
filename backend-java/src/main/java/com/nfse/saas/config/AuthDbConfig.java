package com.nfse.saas.config;

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;
import jakarta.persistence.EntityManagerFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import org.springframework.data.jpa.repository.config.EnableJpaRepositories;
import org.springframework.orm.jpa.JpaTransactionManager;
import org.springframework.orm.jpa.LocalContainerEntityManagerFactoryBean;
import org.springframework.orm.jpa.vendor.HibernateJpaVendorAdapter;
import org.springframework.transaction.PlatformTransactionManager;

import javax.sql.DataSource;
import java.util.HashMap;
import java.util.Objects;

@Configuration
@EnableJpaRepositories(
        basePackages = "com.nfse.saas.repositories.auth",
        entityManagerFactoryRef = "authEntityManagerFactory",
        transactionManagerRef = "authTransactionManager"
)
public class AuthDbConfig {

    @Primary
    @Bean(name = "authDataSource")
    public DataSource authDataSource(AppPersistenceValidator validator) {
        return buildHikariDataSource("nfse-auth-pool", validator.getAuthDataSourceConfig());
    }

    @Primary
    @Bean(name = "authEntityManagerFactory")
    public LocalContainerEntityManagerFactoryBean authEntityManagerFactory(
            @Qualifier("authDataSource") DataSource dataSource,
            AppPersistenceValidator validator) {

        LocalContainerEntityManagerFactoryBean em = new LocalContainerEntityManagerFactoryBean();
        em.setDataSource(dataSource);
        em.setPackagesToScan("com.nfse.saas.models.auth");

        HibernateJpaVendorAdapter vendorAdapter = new HibernateJpaVendorAdapter();
        vendorAdapter.setGenerateDdl(false);
        vendorAdapter.setShowSql(false);
        em.setJpaVendorAdapter(vendorAdapter);

        HashMap<String, Object> properties = new HashMap<>();
        properties.put("hibernate.dialect", validator.getAuthDataSourceConfig().hibernateDialect());
        properties.put("hibernate.hbm2ddl.auto", "none");
        properties.put("hibernate.show_sql", false);
        em.setJpaPropertyMap(properties);

        return em;
    }

    @Primary
    @Bean(name = "authTransactionManager")
    public PlatformTransactionManager authTransactionManager(
            @Qualifier("authEntityManagerFactory") EntityManagerFactory authEntityManagerFactory) {
        return new JpaTransactionManager(Objects.requireNonNull(authEntityManagerFactory));
    }

    static DataSource buildHikariDataSource(String poolName, DatabaseUrlResolver.ResolvedDataSource resolved) {
        HikariConfig config = new HikariConfig();
        config.setPoolName(poolName);
        config.setJdbcUrl(resolved.jdbcUrl());
        config.setDriverClassName(resolved.driverClassName());
        if (resolved.username() != null) {
            config.setUsername(resolved.username());
        }
        if (resolved.password() != null) {
            config.setPassword(resolved.password());
        }
        if (resolved.sqlite()) {
            // Store and compare timestamps as ISO text matching SQLite CURRENT_TIMESTAMP
            config.addDataSourceProperty("date_class", "text");
            config.addDataSourceProperty("date_string_format", "yyyy-MM-dd HH:mm:ss");
            config.addDataSourceProperty("busy_timeout", "5000");
            config.setMaximumPoolSize(1);
        }
        return new HikariDataSource(config);
    }
}

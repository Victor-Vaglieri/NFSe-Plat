package com.nfse.saas;

import com.nfse.saas.config.AppPersistenceValidator;
import com.nfse.saas.config.DatabaseUrlResolver;
import com.nfse.saas.config.DatabaseUrlResolver.ResolvedDataSource;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.ConfigurableApplicationContext;

import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;

import static com.nfse.saas.support.AlembicTestHelper.TEST_JWT_SECRET;
import static com.nfse.saas.support.AlembicTestHelper.toSqliteJdbcUrl;
import static com.nfse.saas.support.AlembicTestHelper.upgradeBothToHead;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class PersistenceConfigValidationTest {

    @Test
    void databaseUrlResolverPreservesJdbcPostgres() {
        ResolvedDataSource ds = DatabaseUrlResolver.resolve("jdbc:postgresql://db.example.com:5432/nfse?sslmode=require");
        assertThat(ds.jdbcUrl()).isEqualTo("jdbc:postgresql://db.example.com:5432/nfse?sslmode=require");
        assertThat(ds.username()).isNull();
        assertThat(ds.password()).isNull();
        assertThat(ds.driverClassName()).isEqualTo(DatabaseUrlResolver.POSTGRES_DRIVER);
        assertThat(ds.hibernateDialect()).isEqualTo(DatabaseUrlResolver.POSTGRES_DIALECT);
        assertThat(ds.sqlite()).isFalse();
    }

    @Test
    void databaseUrlResolverConvertsPostgresAndPostgresqlUrisWithDecodedCredentials() {
        ResolvedDataSource ds1 = DatabaseUrlResolver.resolve(
                "postgres://nfse_user:p%40ss%2Bword%2F1@db.host.internal:5432/nfse_app?sslmode=require&connectTimeout=10"
        );
        assertThat(ds1.jdbcUrl()).isEqualTo("jdbc:postgresql://db.host.internal:5432/nfse_app?sslmode=require&connectTimeout=10");
        assertThat(ds1.jdbcUrl()).doesNotContain("nfse_user").doesNotContain("p@ss");
        assertThat(ds1.username()).isEqualTo("nfse_user");
        assertThat(ds1.password()).isEqualTo("p@ss+word/1");
        assertThat(ds1.driverClassName()).isEqualTo(DatabaseUrlResolver.POSTGRES_DRIVER);
        assertThat(ds1.hibernateDialect()).isEqualTo(DatabaseUrlResolver.POSTGRES_DIALECT);
        assertThat(ds1.sqlite()).isFalse();
        assertThat(ds1.toString()).doesNotContain("p@ss+word/1");

        ResolvedDataSource ds2 = DatabaseUrlResolver.resolve(
                "postgresql://nfse_user:p%40ss%2Bword%2F1@db.host.internal:5432/nfse_app?sslmode=require&connectTimeout=10"
        );
        assertThat(ds1.sameEffectiveTarget(ds2)).isTrue();
    }

    @Test
    void databaseUrlResolverConvertsSqliteUrlsAndRejectsUnsupportedSchemes() {
        ResolvedDataSource ds1 = DatabaseUrlResolver.resolve("sqlite:///../auth.db");
        ResolvedDataSource ds2 = DatabaseUrlResolver.resolve("jdbc:sqlite:../auth.db");
        assertThat(ds1.jdbcUrl()).isEqualTo("jdbc:sqlite:../auth.db");
        assertThat(ds1.driverClassName()).isEqualTo(DatabaseUrlResolver.SQLITE_DRIVER);
        assertThat(ds1.hibernateDialect()).isEqualTo(DatabaseUrlResolver.SQLITE_DIALECT);
        assertThat(ds1.sqlite()).isTrue();
        assertThat(ds1.sameEffectiveTarget(ds2)).isTrue();

        assertThatThrownBy(() -> DatabaseUrlResolver.resolve("mysql://localhost/db"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("Unsupported database URL scheme");

        assertThatThrownBy(() -> DatabaseUrlResolver.resolve("jdbc:postgresql://user:secretpass@host:5432/db"))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageNotContaining("secretpass");
    }

    @Test
    void productionValidatorRejectsSqliteMissingUrlsAndMissingUploadDirAndAcceptsTwoPostgresUrls(@TempDir Path tempDir) {
        String pgAuth = "postgres://auth_u:s3cr%40t@auth.db.local:5432/auth?sslmode=require";
        String pgApp = "postgresql://app_u:s3cr%40t@app.db.local:5432/app?sslmode=require";
        String uploadPath = tempDir.resolve("persistent_uploads").toString();

        // Valid production configuration
        AppPersistenceValidator valid = new AppPersistenceValidator(
                "production", "", pgAuth, "", pgApp, "", uploadPath, 10485760L, 20, 30
        );
        assertThat(valid.isProduction()).isTrue();
        assertThat(valid.getAuthDataSourceConfig().hibernateDialect()).isEqualTo(DatabaseUrlResolver.POSTGRES_DIALECT);
        assertThat(valid.getAppDataSourceConfig().hibernateDialect()).isEqualTo(DatabaseUrlResolver.POSTGRES_DIALECT);
        assertThat(valid.getAuthDataSourceConfig().username()).isEqualTo("auth_u");
        assertThat(valid.getAuthDataSourceConfig().password()).isEqualTo("s3cr@t");

        // Equivalent primary + alias succeeds
        AppPersistenceValidator matchingAlias = new AppPersistenceValidator(
                "production", "",
                "postgres://auth_u:s3cr%40t@auth.db.local:5432/auth?sslmode=require",
                "postgresql://auth_u:s3cr%40t@auth.db.local:5432/auth?sslmode=require",
                pgApp, pgApp, uploadPath, 10485760L, 20, 30
        );
        assertThat(matchingAlias.getAuthDataSourceConfig().jdbcUrl()).isEqualTo("jdbc:postgresql://auth.db.local:5432/auth?sslmode=require");

        // Missing upload dir in production fails
        assertThatThrownBy(() -> new AppPersistenceValidator(
                "production", "", pgAuth, "", pgApp, "", "", 10485760L, 20, 30
        )).hasMessageContaining("UPLOAD_DIR");

        // Conflicting App alias fails
        assertThatThrownBy(() -> new AppPersistenceValidator(
                "test", "", "", "",
                "sqlite:///a.db", "sqlite:///b.db",
                uploadPath, 10485760L, 20, 30
        )).hasMessageContaining("DB_APP_URL");
    }

    @Test
    void uploadDirRejectsKnownAndConfiguredWebRootsAndRelativePathInProduction(@TempDir Path tempDir) {
        String pgAuth = "postgres://auth_u:s3cr%40t@auth.db.local:5432/auth?sslmode=require";
        String pgApp = "postgresql://app_u:s3cr%40t@app.db.local:5432/app?sslmode=require";

        // 1. Relative path in production must be rejected (must be explicit absolute persistent volume path)
        assertThatThrownBy(() -> new AppPersistenceValidator(
                "production", "", pgAuth, "", pgApp, "", "../uploads", 10485760L, 20, 30
        )).hasMessageContaining("absolute").hasMessageContaining("UPLOAD_DIR");

        // 2. Known web/public roots must be rejected in production
        for (String badWebDir : new String[]{
                tempDir.resolve("src/main/resources/static/uploads").toString(),
                tempDir.resolve("src/main/resources/public/uploads").toString(),
                tempDir.resolve("src/main/webapp/uploads").toString(),
                tempDir.resolve("public/uploads").toString(),
                tempDir.resolve("static/files").toString(),
                tempDir.resolve("wwwroot/uploads").toString(),
                tempDir.resolve("frontend/public/uploads").toString()
        }) {
            assertThatThrownBy(() -> new AppPersistenceValidator(
                    "production", "", pgAuth, "", pgApp, "", badWebDir, 10485760L, 20, 30
            )).as("Expected rejection for web root path: %s", badWebDir)
                    .hasMessageContaining("UPLOAD_DIR");
        }

        // 3. Configured Spring file-based static location must be rejected via Spring context
        Path customStaticRoot = tempDir.resolve("served_assets");
        Path insideStaticRoot = customStaticRoot.resolve("nested_uploads");
        Map<String, Object> props = new HashMap<>();
        props.put("app.environment", "production");
        props.put("app.datasource.auth.jdbc-url", pgAuth);
        props.put("app.datasource.app.jdbc-url", pgApp);
        props.put("jwt.secret", TEST_JWT_SECRET);
        props.put("spring.web.resources.static-locations", "classpath:/static/," + customStaticRoot.toUri());
        props.put("app-config.upload-dir", insideStaticRoot.toString());

        assertThatThrownBy(() -> runContext(props))
                .rootCause()
                .hasMessageContaining("UPLOAD_DIR");
    }

    @Test
    void productionRejectsSqliteDatabaseUrls(@TempDir Path tempDir) {
        Map<String, Object> props = new HashMap<>();
        props.put("app.environment", "production");
        props.put("app.datasource.auth.jdbc-url", toSqliteJdbcUrl(tempDir.resolve("auth.db")));
        props.put("app.datasource.app.jdbc-url", toSqliteJdbcUrl(tempDir.resolve("app.db")));
        props.put("jwt.secret", TEST_JWT_SECRET);
        props.put("app-config.upload-dir", tempDir.resolve("uploads").toString());

        assertThatThrownBy(() -> runContext(props))
                .rootCause()
                .hasMessageContaining("PostgreSQL");
    }

    @Test
    void productionRejectsMissingDatabaseUrlsWithLegacyDatabaseUrlHint(@TempDir Path tempDir) {
        Map<String, Object> props = new HashMap<>();
        props.put("app.environment", "production");
        props.put("app.legacy-database-url", "postgres://user:pass@db.example.com:5432/legacy");
        props.put("app.datasource.auth.jdbc-url", "");
        props.put("app.datasource.app.jdbc-url", "");
        props.put("jwt.secret", TEST_JWT_SECRET);
        props.put("app-config.upload-dir", tempDir.resolve("uploads").toString());

        assertThatThrownBy(() -> runContext(props))
                .rootCause()
                .hasMessageContaining("DATABASE_URL");
    }

    @Test
    void failsFastWhenPrimaryAndAliasDbUrlsDiffer(@TempDir Path tempDir) {
        Map<String, Object> props = new HashMap<>();
        props.put("app.environment", "test");
        props.put("app.datasource.auth.jdbc-url", toSqliteJdbcUrl(tempDir.resolve("auth1.db")));
        props.put("app.datasource.auth.alias-url", toSqliteJdbcUrl(tempDir.resolve("auth2.db")));
        props.put("app.datasource.app.jdbc-url", toSqliteJdbcUrl(tempDir.resolve("app.db")));
        props.put("jwt.secret", TEST_JWT_SECRET);
        props.put("app-config.upload-dir", tempDir.resolve("uploads").toString());

        assertThatThrownBy(() -> runContext(props))
                .rootCause()
                .hasMessageContaining("DB_AUTH_URL");
    }

    @Test
    void acceptsPythonAliasDbUrlsWhenPrimaryUnset(@TempDir Path tempDir) {
        Path authDb = tempDir.resolve("alias_auth.db");
        Path appDb = tempDir.resolve("alias_app.db");
        upgradeBothToHead(authDb, appDb);

        Map<String, Object> props = new HashMap<>();
        props.put("app.environment", "test");
        props.put("app.datasource.auth.jdbc-url", "");
        props.put("app.datasource.auth.alias-url", "sqlite:///" + authDb.toAbsolutePath().toString().replace("\\", "/"));
        props.put("app.datasource.app.jdbc-url", "");
        props.put("app.datasource.app.alias-url", "sqlite:///" + appDb.toAbsolutePath().toString().replace("\\", "/"));
        props.put("jwt.secret", TEST_JWT_SECRET);
        props.put("app-config.upload-dir", tempDir.resolve("uploads").toString());

        try (ConfigurableApplicationContext ctx = runContext(props)) {
            assertThat(ctx.isActive()).isTrue();
        }
    }

    private ConfigurableApplicationContext runContext(Map<String, Object> props) {
        String[] args = props.entrySet().stream()
                .map(e -> "--" + e.getKey() + "=" + e.getValue())
                .toArray(String[]::new);
        return new SpringApplicationBuilder(NfseSaasApplication.class)
                .web(WebApplicationType.NONE)
                .run(args);
    }
}

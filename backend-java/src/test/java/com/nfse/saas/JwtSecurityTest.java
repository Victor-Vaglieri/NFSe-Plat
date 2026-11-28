package com.nfse.saas;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.ConfigurableApplicationContext;

import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;

import static com.nfse.saas.support.AlembicTestHelper.TEST_JWT_SECRET;
import static com.nfse.saas.support.AlembicTestHelper.TEST_PREVIOUS_JWT_SECRET;
import static com.nfse.saas.support.AlembicTestHelper.toSqliteJdbcUrl;
import static com.nfse.saas.support.AlembicTestHelper.upgradeBothToHead;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class JwtSecurityTest {

    @Test
    void startupFailsWhenJwtSecretMissingBlankShortOrPlaceholder(@TempDir Path tempDir) {
        Path authDb = tempDir.resolve("auth.db");
        Path appDb = tempDir.resolve("app.db");
        upgradeBothToHead(authDb, appDb);

        for (String badSecret : new String[]{
                "",
                "   ",
                "short-secret-under-32-bytes",
                "supersecretkey-change-this-in-production",
                "sua_chave_secreta_super_segura_aqui",
                "replace-with-a-random-secret-key-at-least-32-bytes-long",
                "please-change-this-secret-value-right-now-12345",
                "please-change-me-secret-value-right-now-1234567",
                "changeme",
                "secret",
                "my-your-secret-key-with-extra-padding-1234567890"
        }) {
            Map<String, Object> props = baseProps(tempDir, authDb, appDb);
            props.put("jwt.secret", badSecret);
            props.put("jwt.alias-secret", "");
            assertThatThrownBy(() -> runContext(props))
                    .as("Expected startup failure for secret='%s'", badSecret)
                    .isInstanceOf(Exception.class);
        }
    }

    @Test
    void startupFailsWhenPrimaryAndAliasJwtSecretOrTtlDifferAndSucceedsWhenEqual(@TempDir Path tempDir) {
        Path authDb = tempDir.resolve("auth.db");
        Path appDb = tempDir.resolve("app.db");
        upgradeBothToHead(authDb, appDb);

        // Conflicting primary + alias secret -> fail fast
        Map<String, Object> conflictingSecret = baseProps(tempDir, authDb, appDb);
        conflictingSecret.put("jwt.secret", TEST_JWT_SECRET);
        conflictingSecret.put("jwt.alias-secret", TEST_PREVIOUS_JWT_SECRET);
        assertThatThrownBy(() -> runContext(conflictingSecret))
                .rootCause()
                .hasMessageContaining("JWT_SECRET");

        // Conflicting TTL -> fail fast
        Map<String, Object> conflictingTtl = baseProps(tempDir, authDb, appDb);
        conflictingTtl.put("jwt.secret", TEST_JWT_SECRET);
        conflictingTtl.put("jwt.expiration-ms", "900000");
        conflictingTtl.put("jwt.expire-minutes", "30");
        assertThatThrownBy(() -> runContext(conflictingTtl))
                .rootCause()
                .hasMessageContaining("JWT_EXPIRATION_MS");

        // Matching secret & matching TTL -> succeeds
        Map<String, Object> matching = baseProps(tempDir, authDb, appDb);
        matching.put("jwt.secret", TEST_JWT_SECRET);
        matching.put("jwt.alias-secret", TEST_JWT_SECRET);
        matching.put("jwt.expiration-ms", "900000");
        matching.put("jwt.expire-minutes", "15");
        try (ConfigurableApplicationContext ctx = runContext(matching)) {
            assertThat(ctx.isActive()).isTrue();
        }

        // Only Python alias SECRET_KEY set -> succeeds
        Map<String, Object> aliasOnly = baseProps(tempDir, authDb, appDb);
        aliasOnly.put("jwt.secret", "");
        aliasOnly.put("jwt.alias-secret", TEST_JWT_SECRET);
        try (ConfigurableApplicationContext ctx = runContext(aliasOnly)) {
            assertThat(ctx.isActive()).isTrue();
        }
    }

    @Test
    void previousJwtSecretRotationDecodesWhileConfiguredAndFailsOnceRetired() {
        var propsWithRotation = new com.nfse.saas.security.JwtProperties(
                TEST_JWT_SECRET, "", TEST_PREVIOUS_JWT_SECRET, "", "", ""
        );
        var propsRetired = new com.nfse.saas.security.JwtProperties(
                TEST_JWT_SECRET, "", "", "", "", ""
        );
        var prevOnlyProps = new com.nfse.saas.security.JwtProperties(
                TEST_PREVIOUS_JWT_SECRET, "", "", "", "", ""
        );

        var oldJwtUtils = new com.nfse.saas.security.JwtUtils(prevOnlyProps);
        var rotationJwtUtils = new com.nfse.saas.security.JwtUtils(propsWithRotation);
        var retiredJwtUtils = new com.nfse.saas.security.JwtUtils(propsRetired);

        var user = new com.nfse.saas.models.auth.User();
        user.setId(42L);
        user.setTenantId(7L);
        user.setRole("TENANT_ADMIN");
        String tokenSignedWithPreviousKey = oldJwtUtils.generateAccessToken(user);

        // Decodes while PREVIOUS_JWT_SECRET is configured
        var parsed = rotationJwtUtils.parseAndValidateAccessToken(tokenSignedWithPreviousKey);
        assertThat(parsed.userId()).isEqualTo(42L);
        assertThat(parsed.tenantId()).isEqualTo(7L);

        // Rejected once PREVIOUS_JWT_SECRET is retired
        assertThatThrownBy(() -> retiredJwtUtils.parseAndValidateAccessToken(tokenSignedWithPreviousKey))
                .isInstanceOf(io.jsonwebtoken.JwtException.class);

        // Conflicting PREVIOUS_JWT_SECRET and PREVIOUS_SECRET_KEY fails fast
        assertThatThrownBy(() -> new com.nfse.saas.security.JwtProperties(
                TEST_JWT_SECRET, "", TEST_PREVIOUS_JWT_SECRET, "another-different-strong-secret-key-at-least-32-bytes-long", "", ""
        )).hasMessageContaining("PREVIOUS_JWT_SECRET");

        // Weak PREVIOUS_SECRET_KEY fails fast
        assertThatThrownBy(() -> new com.nfse.saas.security.JwtProperties(
                TEST_JWT_SECRET, "", "", "too-short", "", ""
        )).hasMessageContaining("32 UTF-8 bytes");
    }

    private Map<String, Object> baseProps(Path tempDir, Path authDb, Path appDb) {
        Map<String, Object> props = new HashMap<>();
        props.put("app.environment", "test");
        props.put("app.datasource.auth.jdbc-url", toSqliteJdbcUrl(authDb));
        props.put("app.datasource.auth.alias-url", "");
        props.put("app.datasource.app.jdbc-url", toSqliteJdbcUrl(appDb));
        props.put("app.datasource.app.alias-url", "");
        props.put("app-config.upload-dir", tempDir.resolve("uploads").toString());
        props.put("jwt.previous-secret", "");
        props.put("jwt.previous-alias-secret", "");
        props.put("jwt.expiration-ms", "");
        props.put("jwt.expire-minutes", "");
        return props;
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

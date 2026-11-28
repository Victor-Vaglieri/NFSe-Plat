package com.nfse.saas.config;

import java.net.URI;
import java.net.URISyntaxException;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.Objects;

public final class DatabaseUrlResolver {

    public static final String POSTGRES_DRIVER = "org.postgresql.Driver";
    public static final String POSTGRES_DIALECT = "org.hibernate.dialect.PostgreSQLDialect";
    public static final String SQLITE_DRIVER = "org.sqlite.JDBC";
    public static final String SQLITE_DIALECT = "org.hibernate.community.dialect.SQLiteDialect";

    private DatabaseUrlResolver() {
    }

    public record ResolvedDataSource(
            String jdbcUrl,
            String username,
            String password,
            String driverClassName,
            String hibernateDialect,
            boolean sqlite
    ) {
        public boolean sameEffectiveTarget(ResolvedDataSource other) {
            if (other == null) {
                return false;
            }
            return Objects.equals(this.jdbcUrl, other.jdbcUrl)
                    && Objects.equals(this.username, other.username)
                    && Objects.equals(this.password, other.password)
                    && Objects.equals(this.driverClassName, other.driverClassName)
                    && this.sqlite == other.sqlite;
        }

        @Override
        public String toString() {
            return "ResolvedDataSource[jdbcUrl=" + jdbcUrl
                    + ", username=" + (username != null ? username : "<none>")
                    + ", password=" + (password != null ? "***" : "<none>")
                    + ", driver=" + driverClassName
                    + ", sqlite=" + sqlite + "]";
        }
    }

    public static ResolvedDataSource resolve(String rawUrl) {
        if (rawUrl == null || rawUrl.trim().isEmpty()) {
            throw new IllegalArgumentException("Database URL must not be blank.");
        }
        String trimmed = rawUrl.trim();
        String lower = trimmed.toLowerCase();

        if (lower.startsWith("jdbc:postgresql://")) {
            return resolveJdbcPostgres(trimmed);
        }
        if (lower.startsWith("postgres://") || lower.startsWith("postgresql://")) {
            return resolveLibpqPostgres(trimmed);
        }
        if (lower.startsWith("jdbc:sqlite:")) {
            String path = trimmed.substring("jdbc:sqlite:".length());
            if (path.isBlank()) {
                throw new IllegalArgumentException("SQLite JDBC URL must include a database path.");
            }
            return new ResolvedDataSource(
                    "jdbc:sqlite:" + path,
                    null,
                    null,
                    SQLITE_DRIVER,
                    SQLITE_DIALECT,
                    true
            );
        }
        if (lower.startsWith("sqlite:///")) {
            String path = trimmed.substring("sqlite:///".length());
            if (path.isBlank()) {
                throw new IllegalArgumentException("SQLite URL must include a database path.");
            }
            return new ResolvedDataSource(
                    "jdbc:sqlite:" + path,
                    null,
                    null,
                    SQLITE_DRIVER,
                    SQLITE_DIALECT,
                    true
            );
        }

        throw new IllegalArgumentException(
                "Unsupported database URL scheme. Supported schemes: jdbc:postgresql://, postgres://, postgresql://, jdbc:sqlite:, sqlite:///."
        );
    }

    public static ResolvedDataSource resolveWithAlias(
            String primaryEnvName,
            String primaryRaw,
            String aliasEnvName,
            String aliasRaw,
            boolean production,
            String nonProdDefaultUrl,
            boolean legacyDatabaseUrlPresent
    ) {
        String primary = trimToNull(primaryRaw);
        String alias = trimToNull(aliasRaw);

        ResolvedDataSource resolved;
        if (primary != null && alias != null) {
            ResolvedDataSource resolvedPrimary = resolve(primary);
            ResolvedDataSource resolvedAlias = resolve(alias);
            if (!resolvedPrimary.sameEffectiveTarget(resolvedAlias)) {
                throw new IllegalStateException(
                        "Conflicting database configuration: both " + primaryEnvName + " and " + aliasEnvName
                                + " are set to different effective targets/credentials. Configure only one or make them identical."
                );
            }
            resolved = resolvedPrimary;
        } else if (primary != null) {
            resolved = resolve(primary);
        } else if (alias != null) {
            resolved = resolve(alias);
        } else if (production) {
            String legacyHint = legacyDatabaseUrlPresent
                    ? " Legacy single DATABASE_URL is not supported for split Auth/App databases."
                    : "";
            throw new IllegalStateException(
                    "Production requires explicit PostgreSQL URL via " + primaryEnvName + " or " + aliasEnvName
                            + "." + legacyHint
            );
        } else {
            resolved = resolve(nonProdDefaultUrl);
        }

        if (production && resolved.sqlite()) {
            throw new IllegalStateException(
                    "SQLite is not permitted in production. Configure a PostgreSQL URL via "
                            + primaryEnvName + " or " + aliasEnvName + "."
            );
        }

        return resolved;
    }

    private static ResolvedDataSource resolveJdbcPostgres(String jdbcUrl) {
        String afterJdbc = jdbcUrl.substring("jdbc:".length());
        URI uri;
        try {
            uri = new URI(afterJdbc);
        } catch (URISyntaxException e) {
            throw new IllegalArgumentException("Malformed PostgreSQL JDBC URL (credentials redacted).");
        }
        if (uri.getRawUserInfo() != null) {
            throw new IllegalArgumentException(
                    "PostgreSQL JDBC URL must not embed user:password@ in jdbc:postgresql://; use postgres:// or postgresql:// URI syntax."
            );
        }
        if (uri.getHost() == null || uri.getHost().isBlank()) {
            throw new IllegalArgumentException("PostgreSQL JDBC URL is missing host.");
        }
        if (uri.getRawPath() == null || uri.getRawPath().isBlank() || "/".equals(uri.getRawPath())) {
            throw new IllegalArgumentException("PostgreSQL JDBC URL is missing database name.");
        }
        return new ResolvedDataSource(
                jdbcUrl,
                null,
                null,
                POSTGRES_DRIVER,
                POSTGRES_DIALECT,
                false
        );
    }

    private static ResolvedDataSource resolveLibpqPostgres(String rawUrl) {
        URI uri;
        try {
            uri = new URI(rawUrl);
        } catch (URISyntaxException e) {
            throw new IllegalArgumentException("Malformed PostgreSQL URL (credentials redacted).");
        }

        String host = uri.getHost();
        if (host == null || host.isBlank()) {
            throw new IllegalArgumentException("PostgreSQL URL is missing host.");
        }
        String rawPath = uri.getRawPath();
        if (rawPath == null || rawPath.isBlank() || "/".equals(rawPath)) {
            throw new IllegalArgumentException("PostgreSQL URL is missing database name.");
        }

        String username = null;
        String password = null;
        String rawUserInfo = uri.getRawUserInfo();
        if (rawUserInfo != null && !rawUserInfo.isEmpty()) {
            int colonIdx = rawUserInfo.indexOf(':');
            if (colonIdx >= 0) {
                username = percentDecode(rawUserInfo.substring(0, colonIdx));
                password = percentDecode(rawUserInfo.substring(colonIdx + 1));
            } else {
                username = percentDecode(rawUserInfo);
            }
        }

        StringBuilder jdbc = new StringBuilder("jdbc:postgresql://");
        jdbc.append(host);
        if (uri.getPort() != -1) {
            jdbc.append(':').append(uri.getPort());
        }
        jdbc.append(rawPath);
        if (uri.getRawQuery() != null && !uri.getRawQuery().isEmpty()) {
            jdbc.append('?').append(uri.getRawQuery());
        }

        return new ResolvedDataSource(
                jdbc.toString(),
                username,
                password,
                POSTGRES_DRIVER,
                POSTGRES_DIALECT,
                false
        );
    }

    private static String percentDecode(String encoded) {
        // Preserve literal '+' per RFC 3986 URI userinfo decoding
        String safe = encoded.replace("+", "%2B");
        return URLDecoder.decode(safe, StandardCharsets.UTF_8);
    }

    private static String trimToNull(String value) {
        if (value == null) {
            return null;
        }
        String trimmed = value.trim();
        return trimmed.isEmpty() ? null : trimmed;
    }
}

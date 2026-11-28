package com.nfse.saas.config;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;

@Component
public class AppPersistenceValidator {

    private static final Set<String> ALLOWED_ENVIRONMENTS = Set.of(
            "development", "test", "staging", "production"
    );
    private static final String DEFAULT_AUTH_SQLITE = "jdbc:sqlite:../auth.db";
    private static final String DEFAULT_APP_SQLITE = "jdbc:sqlite:../nfse.db";
    private static final String DEFAULT_UPLOAD_DIR = "../uploads";

    private static final Set<String> FORBIDDEN_WEB_ROOT_SEGMENTS = Set.of(
            "public", "static", "webapp", "wwwroot", "htdocs", "www"
    );

    private static final List<String> KNOWN_RELATIVE_WEB_ROOTS = List.of(
            "src/main/resources/static",
            "src/main/resources/public",
            "src/main/resources/META-INF/resources",
            "src/main/webapp",
            "target/classes/static",
            "target/classes/public",
            "target/classes/META-INF/resources",
            "public",
            "static",
            "webapp",
            "wwwroot",
            "frontend/public",
            "../frontend/public"
    );

    private final String environment;
    private final boolean production;
    private final DatabaseUrlResolver.ResolvedDataSource authDataSourceConfig;
    private final DatabaseUrlResolver.ResolvedDataSource appDataSourceConfig;
    private final Path uploadDir;
    private final long maxUploadBytes;
    private final int maxPdfPages;
    private final int ocrTimeoutSeconds;

    public AppPersistenceValidator(
            String rawEnvironment,
            String legacyDatabaseUrl,
            String authPrimaryUrl,
            String authAliasUrl,
            String appPrimaryUrl,
            String appAliasUrl,
            String rawUploadDir,
            long maxUploadBytes,
            int maxPdfPages,
            int ocrTimeoutSeconds
    ) {
        this(
                rawEnvironment,
                legacyDatabaseUrl,
                authPrimaryUrl,
                authAliasUrl,
                appPrimaryUrl,
                appAliasUrl,
                rawUploadDir,
                "",
                maxUploadBytes,
                maxPdfPages,
                ocrTimeoutSeconds
        );
    }

    @Autowired
    public AppPersistenceValidator(
            @Value("${app.environment:development}") String rawEnvironment,
            @Value("${app.legacy-database-url:}") String legacyDatabaseUrl,
            @Value("${app.datasource.auth.jdbc-url:}") String authPrimaryUrl,
            @Value("${app.datasource.auth.alias-url:}") String authAliasUrl,
            @Value("${app.datasource.app.jdbc-url:}") String appPrimaryUrl,
            @Value("${app.datasource.app.alias-url:}") String appAliasUrl,
            @Value("${app-config.upload-dir:}") String rawUploadDir,
            @Value("${spring.web.resources.static-locations:}") String rawStaticLocations,
            @Value("${app-config.max-upload-bytes:10485760}") long maxUploadBytes,
            @Value("${app-config.max-pdf-pages:20}") int maxPdfPages,
            @Value("${app-config.ocr-timeout-seconds:30}") int ocrTimeoutSeconds
    ) {
        String env = rawEnvironment == null ? "development" : rawEnvironment.trim().toLowerCase(Locale.ROOT);
        if (env.isEmpty()) {
            env = "development";
        }
        if (!ALLOWED_ENVIRONMENTS.contains(env)) {
            throw new IllegalStateException(
                    "Invalid ENVIRONMENT value '" + rawEnvironment
                            + "'. Allowed values: development, test, staging, production."
            );
        }
        this.environment = env;
        this.production = "production".equals(env);

        boolean hasLegacyDbUrl = legacyDatabaseUrl != null && !legacyDatabaseUrl.trim().isEmpty();

        this.authDataSourceConfig = DatabaseUrlResolver.resolveWithAlias(
                "DB_AUTH_URL",
                authPrimaryUrl,
                "AUTH_DATABASE_URL",
                authAliasUrl,
                this.production,
                DEFAULT_AUTH_SQLITE,
                hasLegacyDbUrl
        );

        this.appDataSourceConfig = DatabaseUrlResolver.resolveWithAlias(
                "DB_APP_URL",
                appPrimaryUrl,
                "APP_DATABASE_URL",
                appAliasUrl,
                this.production,
                DEFAULT_APP_SQLITE,
                hasLegacyDbUrl
        );

        this.uploadDir = resolveAndValidateUploadDir(rawUploadDir, rawStaticLocations, this.production);

        if (maxUploadBytes <= 0) {
            throw new IllegalStateException("MAX_UPLOAD_BYTES must be positive.");
        }
        if (maxPdfPages <= 0) {
            throw new IllegalStateException("MAX_PDF_PAGES must be positive.");
        }
        if (ocrTimeoutSeconds <= 0) {
            throw new IllegalStateException("OCR_TIMEOUT_SECONDS must be positive.");
        }

        this.maxUploadBytes = maxUploadBytes;
        this.maxPdfPages = maxPdfPages;
        this.ocrTimeoutSeconds = ocrTimeoutSeconds;
    }

    private static Path resolveAndValidateUploadDir(
            String rawUploadDir,
            String rawStaticLocations,
            boolean production
    ) {
        String trimmedUploadDir = rawUploadDir == null ? "" : rawUploadDir.trim();
        if (trimmedUploadDir.isEmpty()) {
            if (production) {
                throw new IllegalStateException(
                        "Production requires an explicit absolute UPLOAD_DIR backed by a persistent volume "
                                + "(deployment contract, e.g. /var/data/nfse/uploads) outside any web/public root."
                );
            }
            trimmedUploadDir = DEFAULT_UPLOAD_DIR;
        }

        Path rawPath = Paths.get(trimmedUploadDir);
        if (production && !rawPath.isAbsolute()) {
            throw new IllegalStateException(
                    "Production requires an explicit absolute UPLOAD_DIR backed by a persistent volume "
                            + "outside any web/public root (got relative path '" + trimmedUploadDir + "')."
            );
        }

        Path normalizedUploadDir = rawPath.toAbsolutePath().normalize();
        Path canonicalUploadDir = resolveBestEffortCanonical(normalizedUploadDir);

        List<Path> candidatePaths = canonicalUploadDir.equals(normalizedUploadDir)
                ? List.of(normalizedUploadDir)
                : List.of(normalizedUploadDir, canonicalUploadDir);

        List<Path> forbiddenRoots = collectForbiddenWebRoots(rawStaticLocations);
        for (Path candidate : candidatePaths) {
            if (containsForbiddenWebSegment(candidate)) {
                throw new IllegalStateException(
                        "UPLOAD_DIR cannot point inside a web/public/static root ('" + candidate
                                + "'). Configure a private directory outside served web roots; in production, "
                                + "mount an explicit absolute persistent volume (deployment contract, e.g. /var/data/nfse/uploads)."
                );
            }
            for (Path forbiddenRoot : forbiddenRoots) {
                if (candidate.startsWith(forbiddenRoot)) {
                    throw new IllegalStateException(
                            "UPLOAD_DIR cannot point inside configured or known web/static root ('" + forbiddenRoot
                                    + "'). Configure a private directory outside served web roots; in production, "
                                    + "mount an explicit absolute persistent volume (deployment contract, e.g. /var/data/nfse/uploads)."
                    );
                }
            }
        }

        return normalizedUploadDir;
    }

    private static List<Path> collectForbiddenWebRoots(String rawStaticLocations) {
        List<Path> roots = new ArrayList<>();
        Path cwd = Paths.get("").toAbsolutePath().normalize();
        for (String rel : KNOWN_RELATIVE_WEB_ROOTS) {
            Path p = cwd.resolve(rel).toAbsolutePath().normalize();
            roots.add(p);
            Path canonical = resolveBestEffortCanonical(p);
            if (!canonical.equals(p)) {
                roots.add(canonical);
            }
        }

        if (rawStaticLocations != null && !rawStaticLocations.isBlank()) {
            for (String entry : rawStaticLocations.split(",")) {
                String trimmed = entry.trim();
                if (trimmed.isEmpty() || trimmed.toLowerCase(Locale.ROOT).startsWith("classpath:")) {
                    continue;
                }
                Path staticPath = parseFileStaticLocation(trimmed);
                if (staticPath != null) {
                    Path normalized = staticPath.toAbsolutePath().normalize();
                    roots.add(normalized);
                    Path canonical = resolveBestEffortCanonical(normalized);
                    if (!canonical.equals(normalized)) {
                        roots.add(canonical);
                    }
                }
            }
        }
        return roots;
    }

    private static Path parseFileStaticLocation(String entry) {
        try {
            if (entry.toLowerCase(Locale.ROOT).startsWith("file:")) {
                return Paths.get(URI.create(entry));
            }
            return Paths.get(entry);
        } catch (Exception ex) {
            if (entry.toLowerCase(Locale.ROOT).startsWith("file:")) {
                String stripped = entry.substring("file:".length());
                if (!stripped.isBlank()) {
                    return Paths.get(stripped);
                }
            }
            return null;
        }
    }

    private static boolean containsForbiddenWebSegment(Path path) {
        String prev = null;
        for (Path segment : path) {
            String lower = segment.toString().toLowerCase(Locale.ROOT);
            if (FORBIDDEN_WEB_ROOT_SEGMENTS.contains(lower)) {
                return true;
            }
            if ("meta-inf".equals(prev) && "resources".equals(lower)) {
                return true;
            }
            prev = lower;
        }
        return false;
    }

    private static Path resolveBestEffortCanonical(Path path) {
        try {
            if (Files.exists(path)) {
                return path.toRealPath();
            }
            Path probe = path.getParent();
            List<Path> suffix = new ArrayList<>();
            suffix.add(path.getFileName());
            while (probe != null && !Files.exists(probe)) {
                if (probe.getFileName() != null) {
                    suffix.add(probe.getFileName());
                }
                probe = probe.getParent();
            }
            if (probe != null) {
                Path resolved = probe.toRealPath();
                for (int i = suffix.size() - 1; i >= 0; i--) {
                    if (suffix.get(i) != null) {
                        resolved = resolved.resolve(suffix.get(i));
                    }
                }
                return resolved.normalize();
            }
        } catch (IOException ignored) {
        }
        return path;
    }

    public String getEnvironment() {
        return environment;
    }

    public boolean isProduction() {
        return production;
    }

    public DatabaseUrlResolver.ResolvedDataSource getAuthDataSourceConfig() {
        return authDataSourceConfig;
    }

    public DatabaseUrlResolver.ResolvedDataSource getAppDataSourceConfig() {
        return appDataSourceConfig;
    }

    public Path getUploadDir() {
        return uploadDir;
    }

    public long getMaxUploadBytes() {
        return maxUploadBytes;
    }

    public int getMaxPdfPages() {
        return maxPdfPages;
    }

    public int getOcrTimeoutSeconds() {
        return ocrTimeoutSeconds;
    }
}

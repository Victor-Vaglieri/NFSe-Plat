package com.nfse.saas.security;

import io.jsonwebtoken.security.Keys;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import javax.crypto.SecretKey;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Set;

@Component
public class JwtProperties {

    public static final long DEFAULT_EXPIRATION_MS = 900_000L; // 15 minutes

    private static final Set<String> KNOWN_INSECURE_SECRETS = Set.of(
            "supersecretkey-change-this-in-production",
            "sua_chave_secreta_super_segura_aqui",
            "replace-with-a-random-secret-key-at-least-32-bytes-long",
            "changeme",
            "secret",
            "change-me-in-production"
    );

    private static final List<String> INSECURE_SECRET_PATTERNS = List.of(
            "replace-with-",
            "change-this",
            "change-me",
            "sua_chave_secreta",
            "your-secret-key"
    );

    private final SecretKey primaryKey;
    private final SecretKey previousKey;
    private final long expirationMs;

    public JwtProperties(
            @Value("${jwt.secret:}") String primarySecret,
            @Value("${jwt.alias-secret:}") String aliasSecret,
            @Value("${jwt.previous-secret:}") String previousSecret,
            @Value("${jwt.previous-alias-secret:}") String previousAliasSecret,
            @Value("${jwt.expiration-ms:}") String rawExpirationMs,
            @Value("${jwt.expire-minutes:}") String rawExpireMinutes
    ) {
        String resolvedPrimary = resolveSecretWithAlias("JWT_SECRET", primarySecret, "SECRET_KEY", aliasSecret, true);
        String resolvedPrevious = resolveSecretWithAlias("PREVIOUS_JWT_SECRET", previousSecret, "PREVIOUS_SECRET_KEY", previousAliasSecret, false);

        this.primaryKey = Keys.hmacShaKeyFor(resolvedPrimary.getBytes(StandardCharsets.UTF_8));
        this.previousKey = resolvedPrevious != null
                ? Keys.hmacShaKeyFor(resolvedPrevious.getBytes(StandardCharsets.UTF_8))
                : null;
        this.expirationMs = resolveExpirationMs(rawExpirationMs, rawExpireMinutes);
    }

    public SecretKey getPrimaryKey() {
        return primaryKey;
    }

    public SecretKey getPreviousKey() {
        return previousKey;
    }

    public long getExpirationMs() {
        return expirationMs;
    }

    private static String resolveSecretWithAlias(
            String primaryName,
            String primaryRaw,
            String aliasName,
            String aliasRaw,
            boolean required
    ) {
        String primary = trimToNull(primaryRaw);
        String alias = trimToNull(aliasRaw);

        String chosen;
        if (primary != null && alias != null) {
            if (!primary.equals(alias)) {
                throw new IllegalStateException(
                        "Conflicting JWT configuration: both " + primaryName + " and " + aliasName
                                + " are set to different values."
                );
            }
            chosen = primary;
        } else if (primary != null) {
            chosen = primary;
        } else if (alias != null) {
            chosen = alias;
        } else {
            if (required) {
                throw new IllegalStateException(
                        "JWT signing secret is required. Configure " + primaryName + " or " + aliasName
                                + " with at least 32 UTF-8 bytes."
                );
            }
            return null;
        }

        validateSecretMaterial(chosen, primaryName + "/" + aliasName);
        return chosen;
    }

    private static void validateSecretMaterial(String secret, String fieldLabel) {
        String lowered = secret.toLowerCase();
        if (KNOWN_INSECURE_SECRETS.contains(lowered)) {
            throw new IllegalStateException(fieldLabel + " cannot use a known default or placeholder value.");
        }
        for (String pattern : INSECURE_SECRET_PATTERNS) {
            if (lowered.contains(pattern)) {
                throw new IllegalStateException(fieldLabel + " cannot use a known default or placeholder value.");
            }
        }
        if (secret.getBytes(StandardCharsets.UTF_8).length < 32) {
            throw new IllegalStateException(fieldLabel + " must be at least 32 UTF-8 bytes long.");
        }
    }

    private static long resolveExpirationMs(String rawExpirationMs, String rawExpireMinutes) {
        String msStr = trimToNull(rawExpirationMs);
        String minStr = trimToNull(rawExpireMinutes);

        Long msVal = msStr != null ? parsePositiveLong(msStr, "JWT_EXPIRATION_MS") : null;
        Long minVal = minStr != null ? parsePositiveLong(minStr, "ACCESS_TOKEN_EXPIRE_MINUTES") : null;

        if (msVal != null && minVal != null) {
            long minutesAsMs = Math.multiplyExact(minVal, 60_000L);
            if (msVal != minutesAsMs) {
                throw new IllegalStateException(
                        "Conflicting JWT TTL configuration: JWT_EXPIRATION_MS (" + msVal
                                + ") does not match ACCESS_TOKEN_EXPIRE_MINUTES (" + minVal + " min = " + minutesAsMs + " ms)."
                );
            }
            return msVal;
        }
        if (msVal != null) {
            return msVal;
        }
        if (minVal != null) {
            return Math.multiplyExact(minVal, 60_000L);
        }
        return DEFAULT_EXPIRATION_MS;
    }

    private static long parsePositiveLong(String raw, String name) {
        try {
            long val = Long.parseLong(raw);
            if (val <= 0) {
                throw new IllegalStateException(name + " must be a positive integer.");
            }
            return val;
        } catch (NumberFormatException e) {
            throw new IllegalStateException(name + " must be a valid positive integer.");
        }
    }

    private static String trimToNull(String value) {
        if (value == null) {
            return null;
        }
        String trimmed = value.trim();
        return trimmed.isEmpty() ? null : trimmed;
    }
}

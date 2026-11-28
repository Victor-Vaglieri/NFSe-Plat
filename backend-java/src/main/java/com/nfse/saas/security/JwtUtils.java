package com.nfse.saas.security;

import com.nfse.saas.models.auth.User;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Component;

import javax.crypto.SecretKey;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.UUID;

@Component
public class JwtUtils {

    private final JwtProperties jwtProperties;

    public JwtUtils(JwtProperties jwtProperties) {
        this.jwtProperties = jwtProperties;
    }

    public record ParsedAccessToken(Long userId, Long tenantId, String role, String jti) {
    }

    public String generateAccessToken(User user) {
        Date now = new Date();
        Date expiry = new Date(now.getTime() + jwtProperties.getExpirationMs());
        String role = (user.getRole() != null && !user.getRole().isBlank()) ? user.getRole() : "MEMBER";
        return Jwts.builder()
                .subject(String.valueOf(user.getId()))
                .claim("tenant_id", user.getTenantId())
                .claim("role", role)
                .claim("jti", UUID.randomUUID().toString())
                .claim("type", "access")
                .issuedAt(now)
                .expiration(expiry)
                .signWith(jwtProperties.getPrimaryKey(), Jwts.SIG.HS256)
                .compact();
    }

    public String generateJwtToken(Authentication authentication) {
        UserDetailsImpl principal = (UserDetailsImpl) authentication.getPrincipal();
        Date now = new Date();
        Date expiry = new Date(now.getTime() + jwtProperties.getExpirationMs());
        return Jwts.builder()
                .subject(String.valueOf(principal.getId()))
                .claim("tenant_id", principal.getTenantId())
                .claim("role", principal.getRole())
                .claim("jti", UUID.randomUUID().toString())
                .claim("type", "access")
                .issuedAt(now)
                .expiration(expiry)
                .signWith(jwtProperties.getPrimaryKey(), Jwts.SIG.HS256)
                .compact();
    }

    public ParsedAccessToken parseAndValidateAccessToken(String token) {
        if (token == null || token.isBlank()) {
            throw new JwtException("Blank JWT token");
        }
        List<SecretKey> keysToTry = new ArrayList<>(2);
        keysToTry.add(jwtProperties.getPrimaryKey());
        if (jwtProperties.getPreviousKey() != null) {
            keysToTry.add(jwtProperties.getPreviousKey());
        }

        JwtException lastError = null;
        for (SecretKey key : keysToTry) {
            try {
                Claims claims = Jwts.parser()
                        .verifyWith(key)
                        .build()
                        .parseSignedClaims(token)
                        .getPayload();

                if (claims.getExpiration() == null) {
                    throw new JwtException("Missing exp claim");
                }
                String type = claims.get("type", String.class);
                if (!"access".equals(type)) {
                    throw new JwtException("Unexpected token type");
                }
                String sub = claims.getSubject();
                if (sub == null || sub.isBlank()) {
                    throw new JwtException("Missing sub claim");
                }
                Long userId;
                try {
                    userId = Long.parseLong(sub.trim());
                } catch (NumberFormatException e) {
                    throw new JwtException("Non-numeric sub claim");
                }
                Number tenantNum = claims.get("tenant_id", Number.class);
                Long tenantId = tenantNum != null ? tenantNum.longValue() : null;
                String role = claims.get("role", String.class);
                String jti = claims.get("jti", String.class);
                return new ParsedAccessToken(userId, tenantId, role, jti);
            } catch (JwtException e) {
                lastError = e;
            }
        }
        throw lastError != null ? lastError : new JwtException("Could not validate JWT");
    }
}

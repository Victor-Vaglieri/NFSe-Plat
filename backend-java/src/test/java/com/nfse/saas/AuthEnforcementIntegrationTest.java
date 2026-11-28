package com.nfse.saas;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.models.auth.User;
import com.nfse.saas.support.AlembicTestHelper;
import com.nfse.saas.support.BaseJavaIntegrationTest;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MvcResult;

import javax.crypto.SecretKey;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.Date;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class AuthEnforcementIntegrationTest extends BaseJavaIntegrationTest {

    @Autowired
    private ObjectMapper objectMapper;

    @Test
    void loginProducesPythonCompatibleClaimsWithoutCookiesAndAuthenticatesEndpoints() throws Exception {
        Tenant tenant = createTenant("Auth Empresa LTDA", "11222333000181", true);
        User user = createUser(tenant.getId(), "active@auth.test", "StrongPass123!", "TENANT_ADMIN", true, false);

        MvcResult loginResult = mockMvc.perform(post("/api/v1/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of(
                                "email", "ACTIVE@auth.test",
                                "password", "StrongPass123!"
                        ))))
                .andExpect(status().isOk())
                .andReturn();

        // M2 out of scope: must NOT set HttpOnly auth cookies
        assertThat(loginResult.getResponse().getHeaders("Set-Cookie")).isEmpty();

        JsonNode body = objectMapper.readTree(loginResult.getResponse().getContentAsString());
        String token = body.get("access_token").asText();
        assertThat(token).isNotBlank();

        SecretKey key = Keys.hmacShaKeyFor(AlembicTestHelper.TEST_JWT_SECRET.getBytes(StandardCharsets.UTF_8));
        Claims claims = Jwts.parser().verifyWith(key).build().parseSignedClaims(token).getPayload();

        assertThat(claims.getSubject()).isEqualTo(String.valueOf(user.getId()));
        assertThat(claims.get("tenant_id", Number.class).longValue()).isEqualTo(tenant.getId());
        assertThat(claims.get("role", String.class)).isEqualTo("TENANT_ADMIN");
        assertThat(claims.get("jti", String.class)).isNotBlank();
        assertThat(claims.get("type", String.class)).isEqualTo("access");
        long ttlSeconds = (claims.getExpiration().getTime() - claims.getIssuedAt().getTime()) / 1000L;
        assertThat(ttlSeconds).isEqualTo(900L);

        // Protected endpoints accept valid Bearer JWT
        mockMvc.perform(get("/api/v1/invoices/").header("Authorization", "Bearer " + token))
                .andExpect(status().isOk());
        mockMvc.perform(get("/api/v1/reports/").header("Authorization", "Bearer " + token))
                .andExpect(status().isOk());
    }

    @Test
    void invalidTokensAreRejectedWith401OnProtectedEndpoints() throws Exception {
        Tenant tenant = createTenant("Invalid Token Tenant", "11444777000161", true);
        User user = createUser(tenant.getId(), "valid@invalid.test", "Pass12345!", "MEMBER", true, false);

        SecretKey legacyKey = Keys.hmacShaKeyFor("supersecretkey-change-this-in-production".getBytes(StandardCharsets.UTF_8));
        String legacySigned = Jwts.builder()
                .subject(String.valueOf(user.getId()))
                .claim("tenant_id", tenant.getId())
                .claim("role", "MEMBER")
                .claim("type", "access")
                .issuedAt(new Date())
                .expiration(new Date(System.currentTimeMillis() + 600_000))
                .signWith(legacyKey)
                .compact();

        SecretKey wrongKey = Keys.hmacShaKeyFor("wrong-key-with-at-least-thirty-two-bytes-length-9999".getBytes(StandardCharsets.UTF_8));
        String wrongSigned = Jwts.builder()
                .subject(String.valueOf(user.getId()))
                .claim("tenant_id", tenant.getId())
                .claim("type", "access")
                .issuedAt(new Date())
                .expiration(new Date(System.currentTimeMillis() + 600_000))
                .signWith(wrongKey)
                .compact();

        SecretKey realKey = Keys.hmacShaKeyFor(AlembicTestHelper.TEST_JWT_SECRET.getBytes(StandardCharsets.UTF_8));
        String expiredToken = Jwts.builder()
                .subject(String.valueOf(user.getId()))
                .claim("tenant_id", tenant.getId())
                .claim("type", "access")
                .issuedAt(new Date(System.currentTimeMillis() - 120_000))
                .expiration(new Date(System.currentTimeMillis() - 60_000))
                .signWith(realKey)
                .compact();

        String wrongTypeToken = Jwts.builder()
                .subject(String.valueOf(user.getId()))
                .claim("tenant_id", tenant.getId())
                .claim("type", "refresh")
                .issuedAt(new Date())
                .expiration(new Date(System.currentTimeMillis() + 600_000))
                .signWith(realKey)
                .compact();

        String algNoneHeader = Base64.getUrlEncoder().withoutPadding()
                .encodeToString("{\"alg\":\"none\",\"typ\":\"JWT\"}".getBytes(StandardCharsets.UTF_8));
        String algNonePayload = Base64.getUrlEncoder().withoutPadding()
                .encodeToString(("{\"sub\":\"" + user.getId() + "\",\"tenant_id\":" + tenant.getId() + ",\"type\":\"access\",\"exp\":4102444800}").getBytes(StandardCharsets.UTF_8));
        String algNoneToken = algNoneHeader + "." + algNonePayload + ".";

        for (String badToken : new String[]{legacySigned, wrongSigned, expiredToken, wrongTypeToken, algNoneToken}) {
            mockMvc.perform(get("/api/v1/invoices/").header("Authorization", "Bearer " + badToken))
                    .andExpect(status().isUnauthorized());
            mockMvc.perform(get("/api/v1/reports/").header("Authorization", "Bearer " + badToken))
                    .andExpect(status().isUnauthorized());
            mockMvc.perform(get("/api/v1/reports/sped/2024-02").header("Authorization", "Bearer " + badToken))
                    .andExpect(status().isUnauthorized());
        }

        // Anonymous request returns 401
        mockMvc.perform(get("/api/v1/invoices/")).andExpect(status().isUnauthorized());
    }

    @Test
    void inactiveUserInactiveTenantAndMismatchedTenantIdReturn403() throws Exception {
        Tenant activeTenant = createTenant("Active Tenant", "19131243000197", true);
        Tenant inactiveTenant = createTenant("Inactive Tenant", "27865757000102", false);
        User activeUser = createUser(activeTenant.getId(), "ok@tenant.test", "Pass12345!", "MEMBER", true, false);
        User inactiveUser = createUser(activeTenant.getId(), "disabled@tenant.test", "Pass12345!", "MEMBER", false, false);
        User userInInactiveTenant = createUser(inactiveTenant.getId(), "ok@disabled-tenant.test", "Pass12345!", "MEMBER", true, false);

        // Login rejected with 403 for inactive user and inactive tenant
        mockMvc.perform(post("/api/v1/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("email", "disabled@tenant.test", "password", "Pass12345!"))))
                .andExpect(status().isForbidden());

        mockMvc.perform(post("/api/v1/auth/login")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(objectMapper.writeValueAsString(Map.of("email", "ok@disabled-tenant.test", "password", "Pass12345!"))))
                .andExpect(status().isForbidden());

        SecretKey realKey = Keys.hmacShaKeyFor(AlembicTestHelper.TEST_JWT_SECRET.getBytes(StandardCharsets.UTF_8));
        String tokenInactiveUser = signAccessToken(realKey, inactiveUser.getId(), activeTenant.getId(), "MEMBER");
        String tokenInactiveTenant = signAccessToken(realKey, userInInactiveTenant.getId(), inactiveTenant.getId(), "MEMBER");
        String tokenForgedTenant = signAccessToken(realKey, activeUser.getId(), inactiveTenant.getId(), "MEMBER");

        mockMvc.perform(get("/api/v1/invoices/").header("Authorization", "Bearer " + tokenInactiveUser))
                .andExpect(status().isForbidden());
        mockMvc.perform(get("/api/v1/invoices/").header("Authorization", "Bearer " + tokenInactiveTenant))
                .andExpect(status().isForbidden());
        mockMvc.perform(get("/api/v1/invoices/").header("Authorization", "Bearer " + tokenForgedTenant))
                .andExpect(status().isForbidden());
    }

    private String signAccessToken(SecretKey key, Long userId, Long tenantId, String role) {
        return Jwts.builder()
                .subject(String.valueOf(userId))
                .claim("tenant_id", tenantId)
                .claim("role", role)
                .claim("jti", UUID.randomUUID().toString())
                .claim("type", "access")
                .issuedAt(new Date())
                .expiration(new Date(System.currentTimeMillis() + 900_000L))
                .signWith(key)
                .compact();
    }
}

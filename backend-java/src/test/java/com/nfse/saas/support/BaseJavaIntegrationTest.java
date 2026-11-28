package com.nfse.saas.support;

import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.models.auth.User;
import com.nfse.saas.repositories.app.ContractRepository;
import com.nfse.saas.repositories.app.InvoiceRepository;
import com.nfse.saas.repositories.app.ReportRepository;
import com.nfse.saas.repositories.app.ServiceOrderRepository;
import com.nfse.saas.repositories.auth.TenantRepository;
import com.nfse.saas.repositories.auth.UserRepository;
import org.junit.jupiter.api.io.CleanupMode;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.test.annotation.DirtiesContext;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.nio.file.Files;
import java.nio.file.Path;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.MOCK)
@AutoConfigureMockMvc
@DirtiesContext(classMode = DirtiesContext.ClassMode.AFTER_CLASS)
public abstract class BaseJavaIntegrationTest {

    @TempDir(cleanup = CleanupMode.NEVER)
    protected static Path sharedTempDir;

    protected static Path authDbPath;
    protected static Path appDbPath;
    protected static Path uploadDirPath;

    @DynamicPropertySource
    static void configureIsolatedPersistence(DynamicPropertyRegistry registry) {
        authDbPath = sharedTempDir.resolve("auth.db");
        appDbPath = sharedTempDir.resolve("app.db");
        uploadDirPath = sharedTempDir.resolve("uploads");
        Path dirToClean = sharedTempDir;
        Runtime.getRuntime().addShutdownHook(new Thread(() -> deleteQuietly(dirToClean)));
        try {
            Files.createDirectories(uploadDirPath);
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
        AlembicTestHelper.upgradeBothToHead(authDbPath, appDbPath);

        registry.add("app.environment", () -> "test");
        registry.add("app.datasource.auth.jdbc-url", () -> AlembicTestHelper.toSqliteJdbcUrl(authDbPath));
        registry.add("app.datasource.auth.alias-url", () -> "");
        registry.add("app.datasource.app.jdbc-url", () -> AlembicTestHelper.toSqliteJdbcUrl(appDbPath));
        registry.add("app.datasource.app.alias-url", () -> "");
        registry.add("jwt.secret", () -> AlembicTestHelper.TEST_JWT_SECRET);
        registry.add("jwt.alias-secret", () -> "");
        registry.add("jwt.previous-secret", () -> "");
        registry.add("jwt.previous-alias-secret", () -> "");
        registry.add("jwt.expiration-ms", () -> "");
        registry.add("jwt.expire-minutes", () -> "");
        registry.add("app-config.upload-dir", () -> uploadDirPath.toAbsolutePath().toString());
    }

    @Autowired
    protected MockMvc mockMvc;

    @Autowired
    protected TenantRepository tenantRepository;

    @Autowired
    protected UserRepository userRepository;

    @Autowired
    protected ContractRepository contractRepository;

    @Autowired
    protected ServiceOrderRepository serviceOrderRepository;

    @Autowired
    protected InvoiceRepository invoiceRepository;

    @Autowired
    protected ReportRepository reportRepository;

    @Autowired
    protected PasswordEncoder passwordEncoder;

    protected Tenant createTenant(String name, String cnpj, boolean active) {
        Tenant t = new Tenant();
        t.setName(name);
        t.setCnpj(cnpj);
        t.setIsActive(active);
        t.setIndAtiv("1");
        t.setCprbEnabled(false);
        return tenantRepository.save(t);
    }

    protected User createUser(Long tenantId, String email, String rawPassword, String role, boolean active, boolean superuser) {
        User u = new User();
        u.setTenantId(tenantId);
        u.setEmail(email);
        u.setHashedPassword(passwordEncoder.encode(rawPassword));
        u.setFullName("User " + email);
        u.setRole(role);
        u.setIsActive(active);
        u.setIsSuperuser(superuser);
        return userRepository.save(u);
    }

    @Autowired
    protected com.nfse.saas.security.JwtUtils jwtUtils;

    protected String bearerTokenFor(User user) {
        return "Bearer " + jwtUtils.generateAccessToken(user);
    }

    private static void deleteQuietly(Path root) {
        if (root == null || !Files.exists(root)) {
            return;
        }
        try (var stream = Files.walk(root)) {
            stream.sorted(java.util.Comparator.reverseOrder())
                    .forEach(p -> {
                        try {
                            Files.deleteIfExists(p);
                        } catch (Exception ignored) {
                        }
                    });
        } catch (Exception ignored) {
        }
    }
}

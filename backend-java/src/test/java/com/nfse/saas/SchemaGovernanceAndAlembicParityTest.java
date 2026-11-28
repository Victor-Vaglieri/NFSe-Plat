package com.nfse.saas;

import com.nfse.saas.config.AppDbConfig;
import com.nfse.saas.config.AuthDbConfig;
import com.nfse.saas.models.app.Contract;
import com.nfse.saas.models.app.Invoice;
import com.nfse.saas.models.app.Report;
import com.nfse.saas.models.app.ServiceOrder;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.models.auth.User;
import com.nfse.saas.repositories.app.ContractRepository;
import com.nfse.saas.repositories.app.InvoiceRepository;
import com.nfse.saas.repositories.app.ReportRepository;
import com.nfse.saas.repositories.app.ServiceOrderRepository;
import com.nfse.saas.repositories.auth.TenantRepository;
import com.nfse.saas.repositories.auth.UserRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.ConfigurableApplicationContext;

import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.Statement;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import static com.nfse.saas.support.AlembicTestHelper.TEST_JWT_SECRET;
import static com.nfse.saas.support.AlembicTestHelper.toSqliteJdbcUrl;
import static com.nfse.saas.support.AlembicTestHelper.upgradeApp;
import static com.nfse.saas.support.AlembicTestHelper.upgradeAuth;
import static com.nfse.saas.support.AlembicTestHelper.upgradeBothToHead;
import static org.assertj.core.api.Assertions.assertThat;

class SchemaGovernanceAndAlembicParityTest {

    @Test
    void applicationYmlMustNotContainHardcodedPathsOrAutoDdlOrHardcodedSecret() throws Exception {
        String yml = Files.readString(Path.of("src/main/resources/application.yml"));
        assertThat(yml).doesNotContain("C:/Users");
        assertThat(yml).doesNotContain("ddl-auto: update");
        assertThat(yml).contains("ddl-auto: none");
        assertThat(yml).doesNotContain("supersecretkey");
        assertThat(yml).doesNotContain("show-sql: true");
    }

    @Test
    void dbConfigsMustNotHardcodeSqliteDialectAndMustSetHbm2ddlNone() throws Exception {
        String authCfg = Files.readString(Path.of("src/main/java/com/nfse/saas/config/AuthDbConfig.java"));
        String appCfg = Files.readString(Path.of("src/main/java/com/nfse/saas/config/AppDbConfig.java"));
        assertThat(authCfg).doesNotContain("\"org.hibernate.community.dialect.SQLiteDialect\"");
        assertThat(appCfg).doesNotContain("\"org.hibernate.community.dialect.SQLiteDialect\"");
        assertThat(authCfg).contains("hibernate.hbm2ddl.auto");
        assertThat(appCfg).contains("hibernate.hbm2ddl.auto");
    }

    @Test
    void startingContextAgainstEmptySqliteDatabasesMustExecuteZeroAutoDdl(@TempDir Path tempDir) throws Exception {
        Path emptyAuthDb = tempDir.resolve("empty_auth.db");
        Path emptyAppDb = tempDir.resolve("empty_app.db");
        Path uploads = tempDir.resolve("uploads");

        try (Connection c1 = DriverManager.getConnection(toSqliteJdbcUrl(emptyAuthDb));
             Connection c2 = DriverManager.getConnection(toSqliteJdbcUrl(emptyAppDb))) {
            assertThat(c1.isValid(2)).isTrue();
            assertThat(c2.isValid(2)).isTrue();
        }

        try (ConfigurableApplicationContext ctx = startNonWebContext(emptyAuthDb, emptyAppDb, uploads)) {
            assertThat(ctx.getBean(AuthDbConfig.class)).isNotNull();
            assertThat(ctx.getBean(AppDbConfig.class)).isNotNull();
        }

        assertThat(listSqliteTables(emptyAuthDb)).isEmpty();
        assertThat(listSqliteTables(emptyAppDb)).isEmpty();
    }

    @Test
    void ormEntitiesMustMapAllAlembic0002To0004Columns() throws Exception {
        String userSrc = Files.readString(Path.of("src/main/java/com/nfse/saas/models/auth/User.java"));
        assertThat(userSrc).contains("role");

        String tenantSrc = Files.readString(Path.of("src/main/java/com/nfse/saas/models/auth/Tenant.java"));
        for (String col : List.of(
                "uf", "cod_mun", "inscricao_municipal", "inscricao_estadual", "suframa",
                "tax_regime", "accountant_name", "accountant_cpf", "accountant_crc",
                "accountant_cnpj", "accountant_phone", "accountant_email", "accountant_cod_mun",
                "pis_darf_cod_rec", "cofins_darf_cod_rec", "ind_ativ", "cprb_enabled"
        )) {
            assertThat(tenantSrc).as("Tenant entity must map Alembic column %s", col).contains(col);
        }

        String invoiceSrc = Files.readString(Path.of("src/main/java/com/nfse/saas/models/app/Invoice.java"));
        for (String col : List.of(
                "is_simulated", "environment", "xml_file_path",
                "cst_pis", "cst_cofins", "aliq_pis", "aliq_cofins",
                "vl_bc_pis", "vl_bc_cofins", "vl_iss", "cod_item", "cod_lst", "nat_rec",
                "recipient_name", "recipient_cod_pais", "recipient_cod_mun", "recipient_address"
        )) {
            assertThat(invoiceSrc).as("Invoice entity must map Alembic column %s", col).contains(col);
        }
    }

    @Test
    void alembicEmptyToHeadAndLegacy0001ToHeadParityWithFullJavaCrudRoundtrip(@TempDir Path tempDir) throws Exception {
        // Case A: Empty -> head
        Path freshAuth = tempDir.resolve("fresh_auth.db");
        Path freshApp = tempDir.resolve("fresh_app.db");
        upgradeBothToHead(freshAuth, freshApp);
        verifyFullCrudRoundtrip(freshAuth, freshApp, tempDir.resolve("uploads_fresh"));

        // Case B: 0001 baseline + legacy rows -> upgrade head
        Path legacyAuth = tempDir.resolve("legacy_auth.db");
        Path legacyApp = tempDir.resolve("legacy_app.db");
        upgradeAuth(legacyAuth, "0001_baseline_auth");
        upgradeApp(legacyApp, "0001_baseline_app");

        try (Connection cAuth = DriverManager.getConnection(toSqliteJdbcUrl(legacyAuth));
             PreparedStatement psT = cAuth.prepareStatement("INSERT INTO tenants (name, cnpj, is_active) VALUES (?, ?, 1)");
             PreparedStatement psU = cAuth.prepareStatement("INSERT INTO users (tenant_id, email, hashed_password, full_name, is_active, is_superuser) VALUES (1, ?, ?, ?, 1, 0)")) {
            psT.setString(1, "Legacy Empresa LTDA");
            psT.setString(2, "11.222.333/0001-81");
            psT.executeUpdate();
            psU.setString(1, "legacy@example.com");
            psU.setString(2, "$2a$10$abcdefghijklmnopqrstuv");
            psU.setString(3, "Legacy User");
            psU.executeUpdate();
        }
        try (Connection cApp = DriverManager.getConnection(toSqliteJdbcUrl(legacyApp));
             PreparedStatement psI = cApp.prepareStatement("INSERT INTO invoices (tenant_id, invoice_number, total_value, status) VALUES (1, 'LEG-001', 250.0, 'PROCESSADO')")) {
            psI.executeUpdate();
        }

        upgradeAuth(legacyAuth, "head");
        upgradeApp(legacyApp, "head");

        try (ConfigurableApplicationContext ctx = startNonWebContext(legacyAuth, legacyApp, tempDir.resolve("uploads_legacy"))) {
            TenantRepository tenantRepo = ctx.getBean(TenantRepository.class);
            UserRepository userRepo = ctx.getBean(UserRepository.class);
            InvoiceRepository invoiceRepo = ctx.getBean(InvoiceRepository.class);

            Tenant legacyTenant = tenantRepo.findById(1L).orElseThrow();
            assertThat(legacyTenant.getCnpj()).isEqualTo("11222333000181"); // Normalized by 0002_auth_remediation
            assertThat(legacyTenant.getIndAtiv()).isEqualTo("1");
            assertThat(legacyTenant.getCprbEnabled()).isFalse();

            User legacyUser = userRepo.findByEmail("legacy@example.com").orElseThrow();
            assertThat(legacyUser.getRole()).isEqualTo("MEMBER");

            List<Invoice> invs = invoiceRepo.findByTenantId(1L);
            assertThat(invs).hasSize(1);
            assertThat(invs.get(0).getIsSimulated()).isFalse();
            assertThat(invs.get(0).getEnvironment()).isEqualTo("UPLOAD");
            assertThat(invs.get(0).getCreatedAt()).isNotNull();
        }
    }

    private void verifyFullCrudRoundtrip(Path authDb, Path appDb, Path uploads) {
        Long savedTenantId;
        Long savedInvoiceId;

        try (ConfigurableApplicationContext ctx = startNonWebContext(authDb, appDb, uploads)) {
            TenantRepository tenantRepo = ctx.getBean(TenantRepository.class);
            UserRepository userRepo = ctx.getBean(UserRepository.class);
            ContractRepository contractRepo = ctx.getBean(ContractRepository.class);
            ServiceOrderRepository soRepo = ctx.getBean(ServiceOrderRepository.class);
            InvoiceRepository invoiceRepo = ctx.getBean(InvoiceRepository.class);
            ReportRepository reportRepo = ctx.getBean(ReportRepository.class);

            Tenant t = new Tenant();
            t.setName("EMPRESA PARIDADE LTDA");
            t.setCnpj("11222333000181");
            t.setUf("SP");
            t.setCodMun("3550308");
            t.setInscricaoMunicipal("98765432");
            t.setInscricaoEstadual("123456789012");
            t.setSuframa("123456789");
            t.setTaxRegime("LUCRO_PRESUMIDO");
            t.setIndAtiv("1");
            t.setCprbEnabled(false);
            t.setAccountantName("MARIA CONTADORA");
            t.setAccountantCpf("52998224725");
            t.setAccountantCrc("1SP123456/O-0");
            t.setAccountantCnpj("11444777000161");
            t.setAccountantPhone("11988887777");
            t.setAccountantEmail("maria@contabilidade.com.br");
            t.setAccountantCodMun("3550308");
            t.setPisDarfCodRec("810902");
            t.setCofinsDarfCodRec("217201");
            t = tenantRepo.save(t);
            savedTenantId = t.getId();

            User u = new User();
            u.setTenantId(savedTenantId);
            u.setEmail("admin@paridade.com");
            u.setHashedPassword("hash");
            u.setFullName("Admin Paridade");
            u.setRole("TENANT_ADMIN");
            u.setIsActive(true);
            u.setIsSuperuser(false);
            userRepo.save(u);

            Contract c = new Contract();
            c.setTenantId(savedTenantId);
            c.setClientName("Cliente A");
            c.setClientCnpj("11444777000161");
            c.setTotalValue(1000.0);
            c = contractRepo.save(c);

            ServiceOrder os = new ServiceOrder();
            os.setTenantId(savedTenantId);
            os.setContract(c);
            os.setDescription("OS 1");
            os.setValue(500.0);
            os.setExecutionDate(LocalDateTime.of(2024, 2, 10, 9, 0));
            os = soRepo.save(os);

            Invoice inv = new Invoice();
            inv.setTenantId(savedTenantId);
            inv.setServiceOrder(os);
            inv.setInvoiceNumber("NF-PAR-001");
            inv.setTotalValue(1000.0);
            inv.setIssueDate(LocalDateTime.of(2024, 2, 10, 10, 0));
            inv.setStatus("PROCESSADO");
            inv.setIsSimulated(false);
            inv.setEnvironment("UPLOAD");
            inv.setXmlFilePath("tenant_1/xml/test.xml");
            inv.setCstPis("01");
            inv.setCstCofins("01");
            inv.setAliqPis(0.65);
            inv.setAliqCofins(3.0);
            inv.setVlBcPis(1000.0);
            inv.setVlBcCofins(1000.0);
            inv.setVlIss(50.0);
            inv.setCodItem("SRV001");
            inv.setCodLst("01.01");
            inv.setNatRec("101");
            inv.setRecipientCnpj("11444777000161");
            inv.setRecipientName("TOMADOR LTDA");
            inv.setRecipientCodPais("01058");
            inv.setRecipientCodMun("3550308");
            inv.setRecipientAddress("AV PAULISTA 1000");
            inv = invoiceRepo.save(inv);
            savedInvoiceId = inv.getId();

            Report rep = new Report();
            rep.setTenantId(savedTenantId);
            rep.setReferenceMonth("2024-02");
            rep.setStatus("COMPLETED");
            reportRepo.save(rep);
        }

        // Verify persistence across full context restart
        try (ConfigurableApplicationContext ctx = startNonWebContext(authDb, appDb, uploads)) {
            Tenant t = ctx.getBean(TenantRepository.class).findById(savedTenantId).orElseThrow();
            assertThat(t.getUf()).isEqualTo("SP");
            assertThat(t.getCodMun()).isEqualTo("3550308");
            assertThat(t.getPisDarfCodRec()).isEqualTo("810902");
            assertThat(t.getCofinsDarfCodRec()).isEqualTo("217201");
            assertThat(t.getIndAtiv()).isEqualTo("1");
            assertThat(t.getCprbEnabled()).isFalse();

            User u = ctx.getBean(UserRepository.class).findByEmail("admin@paridade.com").orElseThrow();
            assertThat(u.getRole()).isEqualTo("TENANT_ADMIN");

            Invoice inv = ctx.getBean(InvoiceRepository.class).findById(savedInvoiceId).orElseThrow();
            assertThat(inv.getXmlFilePath()).isEqualTo("tenant_1/xml/test.xml");
            assertThat(inv.getCstPis()).isEqualTo("01");
            assertThat(inv.getAliqCofins()).isEqualTo(3.0);
            assertThat(inv.getRecipientName()).isEqualTo("TOMADOR LTDA");
            assertThat(inv.getRecipientCodPais()).isEqualTo("01058");
            assertThat(inv.getIssueDate()).isEqualTo(LocalDateTime.of(2024, 2, 10, 10, 0));
        }
    }

    private ConfigurableApplicationContext startNonWebContext(Path authDb, Path appDb, Path uploads) {
        return new SpringApplicationBuilder(NfseSaasApplication.class)
                .web(WebApplicationType.NONE)
                .run(
                        "--app.environment=test",
                        "--app.datasource.auth.jdbc-url=" + toSqliteJdbcUrl(authDb),
                        "--app.datasource.auth.alias-url=",
                        "--app.datasource.app.jdbc-url=" + toSqliteJdbcUrl(appDb),
                        "--app.datasource.app.alias-url=",
                        "--jwt.secret=" + TEST_JWT_SECRET,
                        "--app-config.upload-dir=" + uploads.toString()
                );
    }

    private List<String> listSqliteTables(Path dbFile) throws Exception {
        List<String> tables = new ArrayList<>();
        try (Connection conn = DriverManager.getConnection(toSqliteJdbcUrl(dbFile));
             Statement stmt = conn.createStatement();
             ResultSet rs = stmt.executeQuery("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")) {
            while (rs.next()) {
                tables.add(rs.getString(1));
            }
        }
        return tables;
    }
}

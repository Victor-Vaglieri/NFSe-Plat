package com.nfse.saas;

import com.nfse.saas.models.app.Contract;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.repositories.app.ContractRepository;
import com.nfse.saas.repositories.auth.TenantRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.ConfigurableApplicationContext;

import java.nio.file.Path;
import java.util.Map;

import static com.nfse.saas.support.AlembicTestHelper.TEST_JWT_SECRET;
import static com.nfse.saas.support.AlembicTestHelper.toSqliteJdbcUrl;
import static com.nfse.saas.support.AlembicTestHelper.upgradeBothToHead;
import static org.assertj.core.api.Assertions.assertThat;

class DualDbPersistenceIntegrationTest {

    @Test
    void authAndAppEntitiesPersistIndependentlyAcrossRestart(@TempDir Path tempDir) {
        Path authDb = tempDir.resolve("dual_auth.db");
        Path appDb = tempDir.resolve("dual_app.db");
        Path uploads = tempDir.resolve("dual_uploads");
        upgradeBothToHead(authDb, appDb);

        Long tenantId;
        Long contractId;
        try (ConfigurableApplicationContext ctx = startContext(authDb, appDb, uploads)) {
            Tenant tenant = new Tenant();
            tenant.setName("Dual DB Tenant");
            tenant.setCnpj("11222333000181");
            tenant = ctx.getBean(TenantRepository.class).save(tenant);
            tenantId = tenant.getId();

            Contract contract = new Contract();
            contract.setTenantId(tenantId);
            contract.setClientName("Dual DB Client");
            contract.setClientCnpj("11444777000161");
            contract.setTotalValue(2500.0);
            contract = ctx.getBean(ContractRepository.class).save(contract);
            contractId = contract.getId();
        }

        try (ConfigurableApplicationContext ctx = startContext(authDb, appDb, uploads)) {
            Tenant reloadedTenant = ctx.getBean(TenantRepository.class).findById(tenantId).orElseThrow();
            Contract reloadedContract = ctx.getBean(ContractRepository.class).findById(contractId).orElseThrow();
            assertThat(reloadedTenant.getName()).isEqualTo("Dual DB Tenant");
            assertThat(reloadedContract.getTenantId()).isEqualTo(tenantId);
            assertThat(reloadedContract.getTotalValue()).isEqualTo(2500.0);
        }
    }

    private ConfigurableApplicationContext startContext(Path authDb, Path appDb, Path uploads) {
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
}

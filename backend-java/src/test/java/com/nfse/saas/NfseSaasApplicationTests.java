package com.nfse.saas;

import com.nfse.saas.support.BaseJavaIntegrationTest;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class NfseSaasApplicationTests extends BaseJavaIntegrationTest {

    @Test
    void contextLoads() {
        assertThat(tenantRepository).isNotNull();
        assertThat(invoiceRepository).isNotNull();
    }
}

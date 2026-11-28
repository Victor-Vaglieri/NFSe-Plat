package com.nfse.saas.config;

import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

@Configuration
public class WebConfig implements WebMvcConfigurer {
    // Public static uploads handler intentionally removed (H1).
    // All documents are served exclusively via authenticated, tenant-scoped download endpoints.
}

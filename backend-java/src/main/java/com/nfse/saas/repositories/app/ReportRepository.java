package com.nfse.saas.repositories.app;

import com.nfse.saas.models.app.Report;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

@Repository
public interface ReportRepository extends JpaRepository<Report, Long> {
    List<Report> findByTenantIdOrderByCreatedAtDesc(Long tenantId);

    List<Report> findTop12ByTenantIdOrderByCreatedAtDesc(Long tenantId);

    Optional<Report> findByIdAndTenantId(Long id, Long tenantId);

    Report findFirstByTenantIdAndReferenceMonthAndCreatedAtGreaterThanEqualOrderByCreatedAtDesc(
            Long tenantId, String referenceMonth, LocalDateTime createdAt);
}

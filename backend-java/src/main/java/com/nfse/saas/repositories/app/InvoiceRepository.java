package com.nfse.saas.repositories.app;

import com.nfse.saas.models.app.Invoice;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;

@Repository
public interface InvoiceRepository extends JpaRepository<Invoice, Long> {

    List<Invoice> findByTenantId(Long tenantId);

    List<Invoice> findByTenantId(Long tenantId, Pageable pageable);

    long countByTenantId(Long tenantId);

    Optional<Invoice> findByIdAndTenantId(Long id, Long tenantId);

    @Query("""
            SELECT i FROM Invoice i
            WHERE i.tenantId = :tenantId
              AND (
                (i.issueDate IS NOT NULL AND i.issueDate >= :start AND i.issueDate < :endExclusive)
                OR
                (i.issueDate IS NULL AND i.createdAt >= :start AND i.createdAt < :endExclusive)
              )
              AND (:excludeSimulated = false OR (
                (i.isSimulated = false OR i.isSimulated IS NULL)
                AND (i.status <> 'SIMULADA' OR i.status IS NULL)
              ))
            ORDER BY COALESCE(i.issueDate, i.createdAt) ASC, i.id ASC
            """)
    List<Invoice> findForTenantInMonth(
            @Param("tenantId") Long tenantId,
            @Param("start") LocalDateTime start,
            @Param("endExclusive") LocalDateTime endExclusive,
            @Param("excludeSimulated") boolean excludeSimulated
    );
}

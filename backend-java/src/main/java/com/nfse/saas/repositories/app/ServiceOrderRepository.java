package com.nfse.saas.repositories.app;

import com.nfse.saas.models.app.ServiceOrder;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

@Repository
public interface ServiceOrderRepository extends JpaRepository<ServiceOrder, Long> {
    List<ServiceOrder> findByTenantId(Long tenantId);
    List<ServiceOrder> findByContractIdAndTenantId(Long contractId, Long tenantId);
    Optional<ServiceOrder> findByIdAndTenantId(Long id, Long tenantId);
    List<ServiceOrder> findByTenantIdAndStatusInOrderByExecutionDateAscIdAsc(Long tenantId, Collection<String> statuses);
}

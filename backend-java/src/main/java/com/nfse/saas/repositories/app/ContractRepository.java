package com.nfse.saas.repositories.app;

import com.nfse.saas.models.app.Contract;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;

@Repository
public interface ContractRepository extends JpaRepository<Contract, Long> {
    List<Contract> findByTenantId(Long tenantId);
    Optional<Contract> findByIdAndTenantId(Long id, Long tenantId);
}

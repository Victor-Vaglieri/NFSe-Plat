package com.nfse.saas.repositories.auth;

import com.nfse.saas.models.auth.Tenant;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.Optional;

@Repository
public interface TenantRepository extends JpaRepository<Tenant, Long> {
    Optional<Tenant> findByCnpj(String cnpj);
}

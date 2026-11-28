package com.nfse.saas.controllers;

import com.nfse.saas.dtos.ContractResponse;
import com.nfse.saas.models.app.Contract;
import com.nfse.saas.repositories.app.ContractRepository;
import com.nfse.saas.security.UserDetailsImpl;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.bind.annotation.*;

import java.time.LocalDateTime;
import java.util.List;

@CrossOrigin(origins = "*", maxAge = 3600)
@RestController
@RequestMapping("/api/v1/contracts")
public class ContractController {

    @Autowired
    private ContractRepository contractRepository;

    @GetMapping("/")
    public ResponseEntity<List<ContractResponse>> getContracts() {
        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        List<ContractResponse> responses = contractRepository.findByTenantId(userDetails.getTenantId()).stream()
                .map(ContractResponse::fromEntity)
                .toList();
        return ResponseEntity.ok(responses);
    }

    @PostMapping("/")
    public ResponseEntity<ContractResponse> createContract(@RequestBody Contract contract) {
        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        contract.setId(null);
        contract.setTenantId(userDetails.getTenantId());
        contract.setStatus("ACTIVE");
        if (contract.getStartDate() == null) {
            contract.setStartDate(LocalDateTime.now());
        }
        Contract saved = contractRepository.save(contract);
        return ResponseEntity.ok(ContractResponse.fromEntity(saved));
    }
}

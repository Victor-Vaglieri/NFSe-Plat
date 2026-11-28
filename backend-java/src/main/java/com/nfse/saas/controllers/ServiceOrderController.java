package com.nfse.saas.controllers;

import com.nfse.saas.dtos.ServiceOrderResponse;
import com.nfse.saas.exceptions.ApiHttpException;
import com.nfse.saas.models.app.Contract;
import com.nfse.saas.models.app.ServiceOrder;
import com.nfse.saas.repositories.app.ContractRepository;
import com.nfse.saas.repositories.app.ServiceOrderRepository;
import com.nfse.saas.security.UserDetailsImpl;
import com.nfse.saas.services.DocumentStorageService;
import com.nfse.saas.services.UploadValidatorService;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.FileSystemResource;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.nio.file.Path;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Map;
import java.util.Optional;

@CrossOrigin(origins = "*", maxAge = 3600)
@RestController
@RequestMapping("/api/v1/service-orders")
public class ServiceOrderController {

    @Autowired
    private ServiceOrderRepository serviceOrderRepository;

    @Autowired
    private ContractRepository contractRepository;

    @Autowired
    private DocumentStorageService documentStorageService;

    @Autowired
    private UploadValidatorService uploadValidatorService;

    @GetMapping("/")
    public ResponseEntity<List<ServiceOrderResponse>> getServiceOrders() {
        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        List<ServiceOrderResponse> responses = serviceOrderRepository.findByTenantId(userDetails.getTenantId()).stream()
                .map(ServiceOrderResponse::fromEntity)
                .toList();
        return ResponseEntity.ok(responses);
    }

    @GetMapping("/{serviceOrderId}/file")
    public ResponseEntity<?> downloadServiceOrderFile(@PathVariable Long serviceOrderId) {
        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        Optional<ServiceOrder> opt = serviceOrderRepository.findByIdAndTenantId(serviceOrderId, userDetails.getTenantId());
        if (opt.isEmpty() || opt.get().getFilePath() == null || opt.get().getFilePath().isBlank()) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(Map.of("detail", "Anexo da OS não encontrado."));
        }
        try {
            Path diskPath = documentStorageService.getExistingPath(opt.get().getFilePath());
            String fileName = diskPath.getFileName().toString().toLowerCase();
            String ext = "";
            int dot = fileName.lastIndexOf('.');
            if (dot >= 0) {
                ext = fileName.substring(dot);
            }
            MediaType mediaType;
            String safeExt;
            switch (ext) {
                case ".pdf" -> {
                    mediaType = MediaType.APPLICATION_PDF;
                    safeExt = ".pdf";
                }
                case ".png" -> {
                    mediaType = MediaType.IMAGE_PNG;
                    safeExt = ".png";
                }
                case ".jpg", ".jpeg" -> {
                    mediaType = MediaType.IMAGE_JPEG;
                    safeExt = ext;
                }
                default -> {
                    mediaType = MediaType.APPLICATION_OCTET_STREAM;
                    safeExt = ".bin";
                }
            }
            return ResponseEntity.ok()
                    .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"service_order_" + opt.get().getId() + safeExt + "\"")
                    .header("X-Content-Type-Options", "nosniff")
                    .contentType(mediaType)
                    .body(new FileSystemResource(diskPath));
        } catch (Exception e) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(Map.of("detail", "Anexo da OS não encontrado."));
        }
    }

    @PostMapping("/")
    public ResponseEntity<ServiceOrderResponse> createServiceOrder(
            @RequestParam("contract_id") Long contractId,
            @RequestParam("description") String description,
            @RequestParam("value") Double value,
            @RequestParam(value = "file", required = false) MultipartFile file) {

        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        Long tenantId = userDetails.getTenantId();

        Optional<Contract> contractOpt = contractRepository.findByIdAndTenantId(contractId, tenantId);
        if (contractOpt.isEmpty()) {
            throw new ApiHttpException(HttpStatus.NOT_FOUND, "Contrato não encontrado.");
        }

        String storageKey = null;
        if (file != null) {
            byte[] rawBytes = uploadValidatorService.readBoundedBytes(file);
            String ext = uploadValidatorService.validateServiceOrderAttachment(
                    file.getOriginalFilename(), file.getContentType(), rawBytes
            );
            try {
                storageKey = documentStorageService.saveBytes(tenantId, "service_orders", ext, rawBytes);
            } catch (IOException e) {
                throw new ApiHttpException(HttpStatus.INTERNAL_SERVER_ERROR, "Erro ao salvar arquivo da OS.");
            }
        }

        ServiceOrder os = new ServiceOrder();
        os.setTenantId(tenantId);
        os.setContract(contractOpt.get());
        os.setDescription(description);
        os.setValue(value);
        os.setStatus("PENDING");
        os.setExecutionDate(LocalDateTime.now(ZoneOffset.UTC).truncatedTo(ChronoUnit.SECONDS));
        os.setFilePath(storageKey);

        try {
            ServiceOrder saved = serviceOrderRepository.save(os);
            return ResponseEntity.ok(ServiceOrderResponse.fromEntity(saved));
        } catch (Exception e) {
            if (storageKey != null) {
                documentStorageService.delete(storageKey);
            }
            throw new ApiHttpException(HttpStatus.INTERNAL_SERVER_ERROR, "Erro ao salvar Ordem de Serviço.");
        }
    }
}

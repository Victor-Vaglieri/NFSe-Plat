package com.nfse.saas.controllers;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.nfse.saas.config.AppPersistenceValidator;
import com.nfse.saas.dtos.InvoiceFiscalDataResponse;
import com.nfse.saas.dtos.InvoiceResponse;
import com.nfse.saas.exceptions.ApiHttpException;
import com.nfse.saas.exceptions.SpedValidationException;
import com.nfse.saas.models.app.Invoice;
import com.nfse.saas.models.app.ServiceOrder;
import com.nfse.saas.repositories.app.InvoiceRepository;
import com.nfse.saas.repositories.app.ServiceOrderRepository;
import com.nfse.saas.security.UserDetailsImpl;
import com.nfse.saas.services.DocumentStorageService;
import com.nfse.saas.services.PdfExtractionService;
import com.nfse.saas.services.SpedGeneratorService;
import com.nfse.saas.services.UploadValidatorService;
import com.nfse.saas.validation.BrazilianTaxValidators;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.FileSystemResource;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

import java.io.File;
import java.io.IOException;
import java.math.BigDecimal;
import java.nio.file.Path;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.regex.Pattern;

@CrossOrigin(origins = "*", maxAge = 3600)
@RestController
@RequestMapping("/api/v1/invoices")
public class InvoiceController {

    @Autowired
    private InvoiceRepository invoiceRepository;

    @Autowired
    private ServiceOrderRepository serviceOrderRepository;

    @Autowired
    private PdfExtractionService pdfService;

    @Autowired
    private DocumentStorageService documentStorageService;

    @Autowired
    private UploadValidatorService uploadValidatorService;

    @Autowired
    private AppPersistenceValidator persistenceValidator;

    @GetMapping("/")
    public ResponseEntity<List<InvoiceResponse>> getInvoices(
            @RequestParam(value = "limit", defaultValue = "50") int limit,
            @RequestParam(value = "offset", defaultValue = "0") int offset) {
        if (limit < 1 || limit > 200) {
            throw new ApiHttpException(HttpStatus.UNPROCESSABLE_ENTITY, Map.of(
                    "message", "Parâmetro de paginação inválido.",
                    "errors", List.of(Map.of("field", "limit", "reason", "limit deve estar entre 1 e 200."))
            ));
        }
        if (offset < 0) {
            throw new ApiHttpException(HttpStatus.UNPROCESSABLE_ENTITY, Map.of(
                    "message", "Parâmetro de paginação inválido.",
                    "errors", List.of(Map.of("field", "offset", "reason", "offset deve ser maior ou igual a 0."))
            ));
        }

        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        Long tenantId = userDetails.getTenantId();

        long total = invoiceRepository.countByTenantId(tenantId);
        var pageable = new com.nfse.saas.repositories.app.OffsetBasedPageRequest(
                offset,
                limit,
                org.springframework.data.domain.Sort.by(
                        org.springframework.data.domain.Sort.Order.desc("createdAt"),
                        org.springframework.data.domain.Sort.Order.desc("id")
                )
        );
        List<InvoiceResponse> invoices = invoiceRepository.findByTenantId(tenantId, pageable).stream()
                .map(InvoiceResponse::fromEntity)
                .toList();
        return ResponseEntity.ok()
                .header("X-Total-Count", String.valueOf(total))
                .body(invoices);
    }

    @GetMapping("/{invoiceId}/file")
    public ResponseEntity<?> downloadInvoicePdf(@PathVariable Long invoiceId) {
        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        Optional<Invoice> opt = invoiceRepository.findByIdAndTenantId(invoiceId, userDetails.getTenantId());
        if (opt.isEmpty() || opt.get().getFilePath() == null || opt.get().getFilePath().isBlank()) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(Map.of("detail", "Arquivo da nota não encontrado."));
        }
        try {
            Path diskPath = documentStorageService.getExistingPath(opt.get().getFilePath());
            return ResponseEntity.ok()
                    .header(HttpHeaders.CONTENT_DISPOSITION, "inline; filename=\"invoice_" + opt.get().getId() + ".pdf\"")
                    .header("X-Content-Type-Options", "nosniff")
                    .contentType(MediaType.APPLICATION_PDF)
                    .body(new FileSystemResource(diskPath));
        } catch (Exception e) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(Map.of("detail", "Arquivo da nota não encontrado."));
        }
    }

    @GetMapping("/{invoiceId}/xml")
    public ResponseEntity<?> downloadInvoiceXml(@PathVariable Long invoiceId) {
        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        Optional<Invoice> opt = invoiceRepository.findByIdAndTenantId(invoiceId, userDetails.getTenantId());
        if (opt.isEmpty() || opt.get().getXmlFilePath() == null || opt.get().getXmlFilePath().isBlank()) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(Map.of("detail", "XML da nota não encontrado."));
        }
        try {
            Path diskPath = documentStorageService.getExistingPath(opt.get().getXmlFilePath());
            return ResponseEntity.ok()
                    .header(HttpHeaders.CONTENT_DISPOSITION, "attachment; filename=\"invoice_" + opt.get().getId() + ".xml\"")
                    .header("X-Content-Type-Options", "nosniff")
                    .contentType(MediaType.APPLICATION_XML)
                    .body(new FileSystemResource(diskPath));
        } catch (Exception e) {
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(Map.of("detail", "XML da nota não encontrado."));
        }
    }

    @PostMapping("/upload")
    public ResponseEntity<Map<String, Object>> uploadInvoice(
            @RequestParam("file") MultipartFile file,
            @RequestParam(value = "service_order_id", required = false) Long serviceOrderId) {

        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        Long tenantId = userDetails.getTenantId();

        ServiceOrder linkedServiceOrder = null;
        if (serviceOrderId != null) {
            linkedServiceOrder = serviceOrderRepository.findByIdAndTenantId(serviceOrderId, tenantId)
                    .orElseThrow(() -> new ApiHttpException(HttpStatus.NOT_FOUND, "Ordem de Serviço não encontrada."));
        }

        // 1. Bounded byte read (413/400) before disk write
        byte[] rawBytes = uploadValidatorService.readBoundedBytes(file);

        // 2. PDF extension, magic header, structure & page cap (415/422)
        String ext = uploadValidatorService.validateInvoicePdf(file.getOriginalFilename(), file.getContentType(), rawBytes);

        // 3. Persist under tenant-scoped UUID key (never trusts client filename)
        String storageKey;
        try {
            storageKey = documentStorageService.saveBytes(tenantId, "invoices", ext, rawBytes);
        } catch (IOException e) {
            throw new ApiHttpException(HttpStatus.INTERNAL_SERVER_ERROR, "Erro ao armazenar arquivo da nota fiscal.");
        }

        // 4. Bounded PDFBox text extraction only (no OCR), with cleanup on failure
        String rawText;
        Map<String, Object> extractedData;
        try {
            File targetFile = documentStorageService.resolvePath(storageKey).toFile();
            rawText = pdfService.extractTextFromPdfBounded(targetFile, persistenceValidator.getOcrTimeoutSeconds());
            extractedData = pdfService.parseNfseData(rawText);
        } catch (PdfExtractionService.PdfExtractionTimeoutException e) {
            documentStorageService.delete(storageKey);
            throw new ApiHttpException(HttpStatus.GATEWAY_TIMEOUT, "Tempo limite excedido ao processar o PDF.");
        } catch (Exception e) {
            documentStorageService.delete(storageKey);
            throw new ApiHttpException(HttpStatus.UNPROCESSABLE_ENTITY, "Erro durante o processamento do PDF.");
        }

        Invoice invoice = new Invoice();
        invoice.setTenantId(tenantId);
        invoice.setDocumentType("NFS-e");
        invoice.setInvoiceNumber((String) extractedData.get("invoice_number"));
        invoice.setIssuerCnpj((String) extractedData.get("issuer_cnpj"));
        invoice.setTotalValue((Double) extractedData.get("total_value"));
        invoice.setDescription((String) extractedData.get("description"));
        invoice.setStatus("PROCESSADO");
        invoice.setIsSimulated(false);
        invoice.setEnvironment("UPLOAD");
        invoice.setFilePath(storageKey);
        invoice.setRawExtractedText(rawText);
        invoice.setServiceOrder(linkedServiceOrder);

        String issueDateStr = (String) extractedData.get("issue_date");
        if (issueDateStr != null) {
            try {
                DateTimeFormatter formatter = DateTimeFormatter.ofPattern("dd/MM/yyyy");
                invoice.setIssueDate(LocalDate.parse(issueDateStr, formatter).atStartOfDay());
            } catch (Exception ignored) {
            }
        }

        try {
            invoiceRepository.save(invoice);
        } catch (Exception e) {
            documentStorageService.delete(storageKey);
            throw new ApiHttpException(HttpStatus.INTERNAL_SERVER_ERROR, "Erro ao registrar nota fiscal.");
        }

        Map<String, Object> extractedResponse = new LinkedHashMap<>();
        extractedResponse.put("invoice_number", invoice.getInvoiceNumber() != null ? invoice.getInvoiceNumber() : "");
        extractedResponse.put("issuer_cnpj", invoice.getIssuerCnpj() != null ? invoice.getIssuerCnpj() : "");
        extractedResponse.put("total_value", invoice.getTotalValue() != null ? invoice.getTotalValue() : 0.0);
        extractedResponse.put("status", invoice.getStatus());

        Map<String, Object> response = new LinkedHashMap<>();
        response.put("message", "Nota fiscal processada com sucesso!");
        response.put("invoice_id", invoice.getId());
        response.put("download_url", "/api/v1/invoices/" + invoice.getId() + "/file");
        response.put("extracted_data", extractedResponse);
        return ResponseEntity.ok(response);
    }

    private static final Pattern THREE_DIGITS = Pattern.compile("^\\d{3}$");

    @PatchMapping("/{invoiceId}/fiscal-data")
    public ResponseEntity<InvoiceFiscalDataResponse> updateInvoiceFiscalData(
            @PathVariable Long invoiceId,
            @RequestBody ObjectNode payload) {

        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        Invoice invoice = invoiceRepository.findByIdAndTenantId(invoiceId, userDetails.getTenantId())
                .orElseThrow(() -> new ApiHttpException(HttpStatus.NOT_FOUND, "Nota fiscal não encontrada."));

        String statusVal = invoice.getStatus() != null ? invoice.getStatus().trim().toUpperCase() : "";
        if (Boolean.TRUE.equals(invoice.getIsSimulated()) || "SIMULADA".equals(statusVal)) {
            throw new SpedValidationException(
                    "Notas fiscais simuladas não aceitam dados fiscais para EFD-Contribuições.",
                    List.of(Map.of("field", "status", "reason", "Nota fiscal simulada excluída do escopo fiscal."))
            );
        }

        if (payload == null) {
            throw new SpedValidationException("Dados fiscais ou de participante inválidos.",
                    List.of(Map.of("field", "body", "reason", "Corpo JSON inválido.")));
        }

        List<Map<String, String>> errors = new ArrayList<>();
        Map<String, Object> updates = new LinkedHashMap<>();

        // 1. Explicit issue_date parsing (reject bool/number/object/array/invalid string)
        if (payload.has("issue_date")) {
            JsonNode dateNode = payload.get("issue_date");
            if (dateNode.isNull()) {
                updates.put("issue_date", null);
            } else if (!dateNode.isTextual()) {
                errors.add(err("issue_date", "issue_date deve ser uma data ISO válida (YYYY-MM-DD ou YYYY-MM-DDTHH:MM:SS)."));
            } else {
                String raw = dateNode.asText().trim();
                if (raw.isEmpty()) {
                    updates.put("issue_date", null);
                } else {
                    LocalDateTime parsed = parseIsoDateTime(raw);
                    if (parsed == null) {
                        errors.add(err("issue_date", "issue_date deve ser uma data ISO válida (YYYY-MM-DD ou YYYY-MM-DDTHH:MM:SS)."));
                    } else {
                        updates.put("issue_date", parsed);
                    }
                }
            }
        }

        // 2. CST fields
        for (String cstField : List.of("cst_pis", "cst_cofins")) {
            if (payload.has(cstField)) {
                JsonNode n = payload.get(cstField);
                if (n.isNull()) {
                    updates.put(cstField, null);
                } else if (!n.isTextual()) {
                    errors.add(err(cstField, cstField.toUpperCase() + " deve ser texto."));
                } else {
                    String val = BrazilianTaxValidators.sanitizeText(n.asText(), 2);
                    if (!val.isEmpty() && !SpedGeneratorService.VALID_REVENUE_CSTS.contains(val)) {
                        errors.add(err(cstField, cstField.toUpperCase() + " '" + val + "' inválido ou não suportado no Lucro Presumido."));
                    }
                    updates.put(cstField, val.isEmpty() ? null : val);
                }
            }
        }

        // 3. Numeric fields
        for (String numField : List.of("aliq_pis", "aliq_cofins", "vl_bc_pis", "vl_bc_cofins", "vl_iss")) {
            if (payload.has(numField)) {
                JsonNode n = payload.get(numField);
                if (n.isNull()) {
                    updates.put(numField, null);
                } else if (n.isBoolean() || (!n.isNumber() && !n.isTextual())) {
                    errors.add(err(numField, numField + " deve ser um número finito e não negativo (>= 0)."));
                } else {
                    Object rawVal = n.isNumber() ? n.decimalValue() : n.asText();
                    BigDecimal parsed = BrazilianTaxValidators.parseNonNegativeDecimal(rawVal);
                    if (parsed == null) {
                        errors.add(err(numField, numField + " deve ser um número finito e não negativo (>= 0)."));
                    } else {
                        updates.put(numField, parsed.doubleValue());
                    }
                }
            }
        }

        // 4. nat_rec
        if (payload.has("nat_rec")) {
            JsonNode n = payload.get("nat_rec");
            if (n.isNull()) {
                updates.put("nat_rec", null);
            } else if (!n.isTextual()) {
                errors.add(err("nat_rec", "nat_rec deve conter exatamente 3 dígitos."));
            } else {
                String rawNat = BrazilianTaxValidators.sanitizeText(n.asText());
                if (rawNat.isEmpty()) {
                    updates.put("nat_rec", null);
                } else {
                    if (!THREE_DIGITS.matcher(rawNat).matches()) {
                        errors.add(err("nat_rec", "nat_rec deve conter exatamente 3 dígitos."));
                    }
                    updates.put("nat_rec", rawNat);
                }
            }
        }

        // 5. Text fields
        Map<String, Integer> textFields = new LinkedHashMap<>();
        textFields.put("cod_item", 60);
        textFields.put("cod_lst", 5);
        textFields.put("recipient_name", 100);
        textFields.put("recipient_address", 60);
        textFields.put("recipient_cod_pais", null);
        textFields.put("recipient_cod_mun", null);
        textFields.put("recipient_cnpj", null);

        for (Map.Entry<String, Integer> entry : textFields.entrySet()) {
            String field = entry.getKey();
            if (payload.has(field)) {
                JsonNode n = payload.get(field);
                if (n.isNull()) {
                    updates.put(field, null);
                } else if (!n.isTextual()) {
                    errors.add(err(field, field + " deve ser texto."));
                } else {
                    String cleaned = BrazilianTaxValidators.sanitizeText(n.asText(), entry.getValue());
                    updates.put(field, cleaned.isEmpty() ? null : cleaned);
                }
            }
        }

        // 6. Explicit recipient_cnpj: null dependent clearing semantics (Python invoices.py:303-314)
        List<String> participantDependents = List.of(
                "recipient_name", "recipient_cod_pais", "recipient_cod_mun", "recipient_address"
        );
        if (updates.containsKey("recipient_cnpj") && updates.get("recipient_cnpj") == null) {
            boolean hasExplicitNonNullDependent = participantDependents.stream()
                    .anyMatch(f -> updates.get(f) != null);
            if (!hasExplicitNonNullDependent) {
                for (String dep : participantDependents) {
                    updates.put(dep, null);
                }
            } else {
                for (String dep : participantDependents) {
                    if (!updates.containsKey(dep)) {
                        updates.put(dep, null);
                    }
                }
            }
        }

        // 7. Validate effective B2B participant state
        String effCnpj = updates.containsKey("recipient_cnpj") ? (String) updates.get("recipient_cnpj") : invoice.getRecipientCnpj();
        String effName = updates.containsKey("recipient_name") ? (String) updates.get("recipient_name") : invoice.getRecipientName();
        String effPais = updates.containsKey("recipient_cod_pais") ? (String) updates.get("recipient_cod_pais") : invoice.getRecipientCodPais();
        String effMun = updates.containsKey("recipient_cod_mun") ? (String) updates.get("recipient_cod_mun") : invoice.getRecipientCodMun();
        String effAddr = updates.containsKey("recipient_address") ? (String) updates.get("recipient_address") : invoice.getRecipientAddress();

        SpedGeneratorService.B2bValidationResult b2b = SpedGeneratorService.validateB2bParticipantFields(
                effCnpj, effName, effPais, effMun, effAddr, ""
        );
        errors.addAll(b2b.errors());

        if (!errors.isEmpty()) {
            throw new SpedValidationException("Dados fiscais ou de participante inválidos.", errors);
        }

        if (b2b.participant() != null) {
            updates.put("recipient_cnpj", b2b.participant().cnpj());
            updates.put("recipient_name", b2b.participant().name());
            updates.put("recipient_cod_pais", b2b.participant().codPais());
            updates.put("recipient_cod_mun", b2b.participant().codMun());
            updates.put("recipient_address", b2b.participant().address());
        }

        if (updates.containsKey("issue_date")) invoice.setIssueDate((LocalDateTime) updates.get("issue_date"));
        if (updates.containsKey("cst_pis")) invoice.setCstPis((String) updates.get("cst_pis"));
        if (updates.containsKey("cst_cofins")) invoice.setCstCofins((String) updates.get("cst_cofins"));
        if (updates.containsKey("aliq_pis")) invoice.setAliqPis((Double) updates.get("aliq_pis"));
        if (updates.containsKey("aliq_cofins")) invoice.setAliqCofins((Double) updates.get("aliq_cofins"));
        if (updates.containsKey("vl_bc_pis")) invoice.setVlBcPis((Double) updates.get("vl_bc_pis"));
        if (updates.containsKey("vl_bc_cofins")) invoice.setVlBcCofins((Double) updates.get("vl_bc_cofins"));
        if (updates.containsKey("vl_iss")) invoice.setVlIss((Double) updates.get("vl_iss"));
        if (updates.containsKey("cod_item")) invoice.setCodItem((String) updates.get("cod_item"));
        if (updates.containsKey("cod_lst")) invoice.setCodLst((String) updates.get("cod_lst"));
        if (updates.containsKey("nat_rec")) invoice.setNatRec((String) updates.get("nat_rec"));
        if (updates.containsKey("recipient_cnpj")) invoice.setRecipientCnpj((String) updates.get("recipient_cnpj"));
        if (updates.containsKey("recipient_name")) invoice.setRecipientName((String) updates.get("recipient_name"));
        if (updates.containsKey("recipient_cod_pais")) invoice.setRecipientCodPais((String) updates.get("recipient_cod_pais"));
        if (updates.containsKey("recipient_cod_mun")) invoice.setRecipientCodMun((String) updates.get("recipient_cod_mun"));
        if (updates.containsKey("recipient_address")) invoice.setRecipientAddress((String) updates.get("recipient_address"));

        Invoice saved = invoiceRepository.save(invoice);
        return ResponseEntity.ok(InvoiceFiscalDataResponse.fromEntity(saved));
    }

    private static LocalDateTime parseIsoDateTime(String raw) {
        try {
            if (raw.length() == 10) {
                return LocalDate.parse(raw).atStartOfDay();
            }
            if (raw.endsWith("Z") || raw.endsWith("z") || raw.matches(".*[+-]\\d{2}:?\\d{2}$")) {
                return OffsetDateTime.parse(raw).withOffsetSameInstant(ZoneOffset.UTC).toLocalDateTime();
            }
            return LocalDateTime.parse(raw);
        } catch (DateTimeParseException ex) {
            return null;
        }
    }

    private static Map<String, String> err(String field, String reason) {
        Map<String, String> m = new LinkedHashMap<>();
        m.put("field", field);
        m.put("reason", reason);
        return m;
    }
}

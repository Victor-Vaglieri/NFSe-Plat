package com.nfse.saas.controllers;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.nfse.saas.dtos.TenantFiscalSettingsResponse;
import com.nfse.saas.exceptions.ApiHttpException;
import com.nfse.saas.exceptions.SpedValidationException;
import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.repositories.auth.TenantRepository;
import com.nfse.saas.security.UserDetailsImpl;
import com.nfse.saas.services.SpedGeneratorService;
import com.nfse.saas.validation.BrazilianTaxValidators;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.bind.annotation.*;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@CrossOrigin(origins = "*", maxAge = 3600)
@RestController
@RequestMapping("/api/v1/tenant")
public class TenantFiscalController {

    @Autowired
    private TenantRepository tenantRepository;

    private UserDetailsImpl requireTenantAdmin() {
        UserDetailsImpl userDetails = (UserDetailsImpl) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        if (!userDetails.isTenantAdmin()) {
            throw new ApiHttpException(HttpStatus.FORBIDDEN, "Apenas administradores da organização podem gerenciar configurações fiscais.");
        }
        return userDetails;
    }

    @GetMapping("/fiscal-settings")
    public ResponseEntity<TenantFiscalSettingsResponse> getFiscalSettings() {
        UserDetailsImpl userDetails = requireTenantAdmin();
        Tenant tenant = tenantRepository.findById(userDetails.getTenantId())
                .orElseThrow(() -> new ApiHttpException(HttpStatus.NOT_FOUND, "Organização não encontrada."));
        return ResponseEntity.ok(TenantFiscalSettingsResponse.fromEntity(tenant));
    }

    @PutMapping("/fiscal-settings")
    public ResponseEntity<TenantFiscalSettingsResponse> updateFiscalSettings(@RequestBody ObjectNode payload) {
        UserDetailsImpl userDetails = requireTenantAdmin();
        Tenant tenant = tenantRepository.findById(userDetails.getTenantId())
                .orElseThrow(() -> new ApiHttpException(HttpStatus.NOT_FOUND, "Organização não encontrada."));

        if (payload == null) {
            throw new SpedValidationException("Dados fiscais inválidos.", List.of(err("body", "Corpo da requisição é obrigatório.")));
        }

        List<Map<String, String>> errors = new ArrayList<>();

        String uf = textVal(payload, "uf").trim().toUpperCase();
        if (!BrazilianTaxValidators.VALID_BRAZILIAN_UFS.contains(uf)) {
            errors.add(err("uf", "UF inválida."));
        }

        String codMun = BrazilianTaxValidators.digitsOnly(textVal(payload, "cod_mun"));
        if (codMun.length() != 7) {
            errors.add(err("cod_mun", "cod_mun deve conter exatamente 7 dígitos numéricos (IBGE)."));
        }

        String inscricaoMunicipal = optTextMax(payload, "inscricao_municipal", 20, errors);
        String inscricaoEstadual = optTextMax(payload, "inscricao_estadual", 20, errors);
        String suframa = optTextMax(payload, "suframa", 9, errors);

        String taxRegime = textVal(payload, "tax_regime").trim().toUpperCase();
        String indAtiv = SpedGeneratorService.SUPPORTED_IND_ATIV;
        boolean indAtivValidType = true;
        if (payload.has("ind_ativ")) {
            JsonNode indAtivNode = payload.get("ind_ativ");
            if (indAtivNode == null || indAtivNode.isNull() || !indAtivNode.isTextual()) {
                errors.add(err("ind_ativ",
                        "Indicador de atividade ind_ativ é obrigatório e deve ser '"
                                + SpedGeneratorService.SUPPORTED_IND_ATIV + "' (Prestador de serviços)."));
                indAtivValidType = false;
            } else {
                indAtiv = indAtivNode.asText().trim();
                if (indAtiv.isEmpty()) {
                    errors.add(err("ind_ativ",
                            "Indicador de atividade ind_ativ não pode estar em branco; apenas IND_ATIV="
                                    + SpedGeneratorService.SUPPORTED_IND_ATIV + " (Prestador de serviços) é suportado."));
                    indAtivValidType = false;
                }
            }
        }
        boolean cprbEnabled = boolVal(payload, "cprb_enabled", false, errors);
        boolean isFinancialInstitution = boolVal(payload, "is_financial_institution", false, errors);

        errors.addAll(SpedGeneratorService.validateTenantH2Scope(
                taxRegime,
                indAtivValidType ? indAtiv : SpedGeneratorService.SUPPORTED_IND_ATIV,
                cprbEnabled,
                isFinancialInstitution
        ));

        String accName = textVal(payload, "accountant_name").trim();
        if (accName.isEmpty() || accName.length() > 100) {
            errors.add(err("accountant_name", "accountant_name é obrigatório (máx. 100 caracteres)."));
        }

        String accCpf = "";
        try {
            accCpf = BrazilianTaxValidators.normalizeAndValidateCpf(textVal(payload, "accountant_cpf"));
        } catch (IllegalArgumentException ex) {
            errors.add(err("accountant_cpf", ex.getMessage()));
        }

        String accCrc = textVal(payload, "accountant_crc").trim();
        if (accCrc.isEmpty() || accCrc.length() > 15) {
            errors.add(err("accountant_crc", "accountant_crc é obrigatório (máx. 15 caracteres)."));
        }

        String accCnpj = null;
        String rawAccCnpj = textVal(payload, "accountant_cnpj").trim();
        if (!rawAccCnpj.isEmpty()) {
            try {
                accCnpj = BrazilianTaxValidators.normalizeAndValidateCnpj(rawAccCnpj);
            } catch (IllegalArgumentException ex) {
                errors.add(err("accountant_cnpj", ex.getMessage()));
            }
        }

        String accPhone = null;
        String rawAccPhone = textVal(payload, "accountant_phone").trim();
        if (!rawAccPhone.isEmpty()) {
            String digits = BrazilianTaxValidators.digitsOnly(rawAccPhone);
            if (digits.isEmpty() || digits.length() > 11) {
                errors.add(err("accountant_phone", "accountant_phone deve conter até 11 dígitos."));
            } else {
                accPhone = digits;
            }
        }

        String accEmail = null;
        String rawAccEmail = textVal(payload, "accountant_email").trim();
        if (!rawAccEmail.isEmpty()) {
            if (rawAccEmail.length() > 50) {
                errors.add(err("accountant_email", "accountant_email deve ter no máximo 50 caracteres."));
            } else if (!BrazilianTaxValidators.isValidEmail(rawAccEmail)) {
                errors.add(err("accountant_email", "accountant_email inválido."));
            } else {
                accEmail = rawAccEmail;
            }
        }

        String accCodMun = null;
        String rawAccCodMun = textVal(payload, "accountant_cod_mun").trim();
        if (!rawAccCodMun.isEmpty()) {
            String digits = BrazilianTaxValidators.digitsOnly(rawAccCodMun);
            if (digits.length() != 7) {
                errors.add(err("accountant_cod_mun", "accountant_cod_mun deve conter exatamente 7 dígitos (IBGE)."));
            } else {
                accCodMun = digits;
            }
        }

        String pisDarf = validateOptionalDarf(payload, "pis_darf_cod_rec", errors);
        String cofinsDarf = validateOptionalDarf(payload, "cofins_darf_cod_rec", errors);

        if (!errors.isEmpty()) {
            throw new SpedValidationException("Configurações fiscais inválidas ou não suportadas para EFD-Contribuições.", errors);
        }

        tenant.setUf(uf);
        tenant.setCodMun(codMun);
        tenant.setInscricaoMunicipal(inscricaoMunicipal);
        tenant.setInscricaoEstadual(inscricaoEstadual);
        tenant.setSuframa(suframa);
        tenant.setTaxRegime(taxRegime);
        tenant.setIndAtiv(indAtiv);
        tenant.setCprbEnabled(cprbEnabled);
        tenant.setAccountantName(accName);
        tenant.setAccountantCpf(accCpf);
        tenant.setAccountantCrc(accCrc);
        tenant.setAccountantCnpj(accCnpj);
        tenant.setAccountantPhone(accPhone);
        tenant.setAccountantEmail(accEmail);
        tenant.setAccountantCodMun(accCodMun);
        tenant.setPisDarfCodRec(pisDarf);
        tenant.setCofinsDarfCodRec(cofinsDarf);

        Tenant saved = tenantRepository.save(tenant);
        return ResponseEntity.ok(TenantFiscalSettingsResponse.fromEntity(saved));
    }

    private static String textVal(ObjectNode node, String field) {
        JsonNode child = node.get(field);
        if (child == null || child.isNull()) {
            return "";
        }
        return child.isTextual() ? child.asText() : child.toString();
    }

    private static String optTextMax(ObjectNode node, String field, int maxLen, List<Map<String, String>> errors) {
        JsonNode child = node.get(field);
        if (child == null || child.isNull()) {
            return null;
        }
        String val = child.asText().trim();
        if (val.isEmpty()) {
            return null;
        }
        if (val.length() > maxLen) {
            errors.add(err(field, field + " deve ter no máximo " + maxLen + " caracteres."));
            return null;
        }
        return val;
    }

    private static boolean boolVal(ObjectNode node, String field, boolean defaultVal, List<Map<String, String>> errors) {
        JsonNode child = node.get(field);
        if (child == null || child.isNull()) {
            return defaultVal;
        }
        if (!child.isBoolean()) {
            errors.add(err(field, field + " deve ser booleano."));
            return defaultVal;
        }
        return child.asBoolean();
    }

    private static String validateOptionalDarf(ObjectNode node, String field, List<Map<String, String>> errors) {
        String raw = textVal(node, field).trim();
        if (raw.isEmpty()) {
            return null;
        }
        String digits = BrazilianTaxValidators.digitsOnly(raw);
        if (digits.length() != 6) {
            errors.add(err(field, "Código de receita DARF/DCTF (M205/M605) deve conter exatamente 6 dígitos."));
            return null;
        }
        return digits;
    }

    private static Map<String, String> err(String field, String reason) {
        Map<String, String> m = new LinkedHashMap<>();
        m.put("field", field);
        m.put("reason", reason);
        return m;
    }
}

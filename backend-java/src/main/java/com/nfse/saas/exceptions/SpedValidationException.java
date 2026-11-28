package com.nfse.saas.exceptions;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public class SpedValidationException extends RuntimeException {

    private final String detailMessage;
    private final List<Map<String, String>> errors;

    public SpedValidationException(List<Map<String, String>> errors) {
        this("Dados fiscais incompletos ou inválidos para EFD-Contribuições.", errors);
    }

    public SpedValidationException(String detailMessage, List<Map<String, String>> errors) {
        super(detailMessage + " (" + errors.size() + " erro(s))");
        this.detailMessage = detailMessage;
        this.errors = List.copyOf(errors);
    }

    public String getDetailMessage() {
        return detailMessage;
    }

    public List<Map<String, String>> getErrors() {
        return errors;
    }

    public Map<String, Object> toDetail() {
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("message", detailMessage);
        map.put("errors", errors);
        return map;
    }
}

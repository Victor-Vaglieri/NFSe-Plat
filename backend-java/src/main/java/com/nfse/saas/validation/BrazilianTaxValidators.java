package com.nfse.saas.validation;

import java.math.BigDecimal;
import java.util.Set;
import java.util.regex.Pattern;

public final class BrazilianTaxValidators {

    public static final Set<String> VALID_BRAZILIAN_UFS = Set.of(
            "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS",
            "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC",
            "SP", "SE", "TO"
    );

    private static final Pattern WHITESPACE = Pattern.compile("\\s+");
    private static final Pattern BASIC_EMAIL = Pattern.compile("^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$");

    private BrazilianTaxValidators() {
    }

    public static String sanitizeText(String value, Integer maxLen) {
        if (value == null) {
            return "";
        }
        String cleaned = value
                .replace('\r', ' ')
                .replace('\n', ' ')
                .replace('\t', ' ')
                .replace('|', '-');
        cleaned = WHITESPACE.matcher(cleaned).replaceAll(" ").trim();
        if (maxLen != null && cleaned.length() > maxLen) {
            return cleaned.substring(0, maxLen);
        }
        return cleaned;
    }

    public static String sanitizeText(String value) {
        return sanitizeText(value, null);
    }

    public static String digitsOnly(String value) {
        if (value == null) {
            return "";
        }
        return value.replaceAll("\\D", "");
    }

    public static String normalizeAndValidateCnpj(String value) {
        String digits = digitsOnly(value);
        if (digits.length() != 14) {
            throw new IllegalArgumentException("CNPJ deve conter exatamente 14 dígitos.");
        }
        if (allSameDigits(digits)) {
            throw new IllegalArgumentException("CNPJ inválido.");
        }
        int[] w1 = {5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2};
        int[] w2 = {6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2};
        char d1 = calcCnpjDigit(digits.substring(0, 12), w1);
        char d2 = calcCnpjDigit(digits.substring(0, 12) + d1, w2);
        if (digits.charAt(12) != d1 || digits.charAt(13) != d2) {
            throw new IllegalArgumentException("CNPJ com dígitos verificadores inválidos.");
        }
        return digits;
    }

    public static String normalizeAndValidateCpf(String value) {
        String digits = digitsOnly(value);
        if (digits.length() != 11) {
            throw new IllegalArgumentException("CPF deve conter exatamente 11 dígitos.");
        }
        if (allSameDigits(digits)) {
            throw new IllegalArgumentException("CPF inválido.");
        }
        char d1 = calcCpfDigit(digits.substring(0, 9));
        char d2 = calcCpfDigit(digits.substring(0, 9) + d1);
        if (digits.charAt(9) != d1 || digits.charAt(10) != d2) {
            throw new IllegalArgumentException("CPF com dígitos verificadores inválidos.");
        }
        return digits;
    }

    public static boolean isValidEmail(String email) {
        if (email == null || email.isBlank()) {
            return false;
        }
        return BASIC_EMAIL.matcher(email.trim()).matches();
    }

    public static BigDecimal parseNonNegativeDecimal(Object value) {
        if (value == null || value instanceof Boolean) {
            return null;
        }
        if (value instanceof Double d) {
            if (!Double.isFinite(d) || d < 0.0) {
                return null;
            }
            return BigDecimal.valueOf(d);
        }
        if (value instanceof Float f) {
            if (!Float.isFinite(f) || f < 0.0f) {
                return null;
            }
            return new BigDecimal(Float.toString(f));
        }
        if (value instanceof BigDecimal bd) {
            return bd.compareTo(BigDecimal.ZERO) < 0 ? null : bd;
        }
        if (value instanceof Number n) {
            BigDecimal bd = new BigDecimal(n.toString());
            return bd.compareTo(BigDecimal.ZERO) < 0 ? null : bd;
        }
        try {
            String str = value.toString().trim();
            if (str.isEmpty()) {
                return null;
            }
            String lower = str.toLowerCase();
            if ("nan".equals(lower) || "inf".equals(lower) || "-inf".equals(lower)
                    || "+inf".equals(lower) || "infinity".equals(lower) || "-infinity".equals(lower)) {
                return null;
            }
            BigDecimal bd = new BigDecimal(str);
            return bd.compareTo(BigDecimal.ZERO) < 0 ? null : bd;
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private static boolean allSameDigits(String digits) {
        char first = digits.charAt(0);
        for (int i = 1; i < digits.length(); i++) {
            if (digits.charAt(i) != first) {
                return false;
            }
        }
        return true;
    }

    private static char calcCnpjDigit(String base, int[] weights) {
        int total = 0;
        for (int i = 0; i < weights.length; i++) {
            total += (base.charAt(i) - '0') * weights[i];
        }
        int rem = total % 11;
        return rem < 2 ? '0' : (char) ('0' + (11 - rem));
    }

    private static char calcCpfDigit(String base) {
        int weight = base.length() + 1;
        int total = 0;
        for (int i = 0; i < base.length(); i++) {
            total += (base.charAt(i) - '0') * (weight - i);
        }
        int rem = (total * 10) % 11;
        return rem == 10 ? '0' : (char) ('0' + rem);
    }
}

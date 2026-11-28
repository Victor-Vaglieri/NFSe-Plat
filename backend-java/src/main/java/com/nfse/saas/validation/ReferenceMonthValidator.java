package com.nfse.saas.validation;

import com.nfse.saas.exceptions.ApiHttpException;
import org.springframework.http.HttpStatus;

import java.time.LocalDateTime;
import java.time.YearMonth;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public final class ReferenceMonthValidator {

    public static final int MIN_SUPPORTED_YEAR = 2000;
    public static final int MAX_SUPPORTED_YEAR = 2100;
    public static final int SPED_MAX_YEAR = 2026;

    private static final Pattern MONTH_PATTERN = Pattern.compile("^(\\d{4})-(0[1-9]|1[0-2])$");

    private ReferenceMonthValidator() {
    }

    public static YearMonth parse(String rawValue) {
        if (rawValue == null) {
            throw invalidMonth("reference_month deve estar no formato YYYY-MM.");
        }
        String trimmed = rawValue.trim();
        Matcher matcher = MONTH_PATTERN.matcher(trimmed);
        if (!matcher.matches()) {
            throw invalidMonth("reference_month inválido. Use o formato YYYY-MM (mês entre 01 e 12).");
        }
        int year = Integer.parseInt(matcher.group(1));
        int month = Integer.parseInt(matcher.group(2));
        if (year < MIN_SUPPORTED_YEAR || year > MAX_SUPPORTED_YEAR) {
            throw invalidMonth(
                    "Ano fora do intervalo suportado (" + MIN_SUPPORTED_YEAR + " a " + MAX_SUPPORTED_YEAR + ")."
            );
        }
        return YearMonth.of(year, month);
    }

    public static YearMonth parseForSped(String rawValue) {
        YearMonth ym = parse(rawValue);
        if (ym.getYear() > SPED_MAX_YEAR) {
            throw invalidMonth(
                    "Exportação EFD-Contribuições suportada apenas até " + SPED_MAX_YEAR
                            + "-12 (períodos a partir de 2027-01 bloqueados conforme NT RFB 13/2026)."
            );
        }
        return ym;
    }

    public static String format(YearMonth ym) {
        return String.format("%04d-%02d", ym.getYear(), ym.getMonthValue());
    }

    public static LocalDateTime monthStart(YearMonth ym) {
        return ym.atDay(1).atStartOfDay();
    }

    public static LocalDateTime nextMonthStart(YearMonth ym) {
        return ym.plusMonths(1).atDay(1).atStartOfDay();
    }

    private static ApiHttpException invalidMonth(String reason) {
        Map<String, Object> detail = new LinkedHashMap<>();
        detail.put("message", "Mês de referência inválido.");
        detail.put("errors", List.of(Map.of("field", "reference_month", "reason", reason)));
        return new ApiHttpException(HttpStatus.UNPROCESSABLE_ENTITY, detail);
    }
}

package com.nfse.saas.exceptions;

import org.springframework.http.HttpStatus;

public class ApiHttpException extends RuntimeException {

    private final HttpStatus status;
    private final Object detail;

    public ApiHttpException(HttpStatus status, Object detail) {
        super(detail != null ? detail.toString() : status.getReasonPhrase());
        this.status = status;
        this.detail = detail;
    }

    public HttpStatus getStatus() {
        return status;
    }

    public Object getDetail() {
        return detail;
    }
}

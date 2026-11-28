package com.nfse.saas.services;

import com.nfse.saas.config.AppPersistenceValidator;
import com.nfse.saas.exceptions.ApiHttpException;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.Set;

@Service
public class UploadValidatorService {

    private static final int READ_CHUNK_BYTES = 64 * 1024;
    private static final byte[] PDF_MAGIC = "%PDF-".getBytes(StandardCharsets.US_ASCII);
    private static final byte[] PNG_MAGIC = new byte[]{(byte) 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A};
    private static final byte[] JPEG_MAGIC = new byte[]{(byte) 0xFF, (byte) 0xD8, (byte) 0xFF};

    private static final Map<String, Set<String>> ALLOWED_OS_MIMES = Map.of(
            ".pdf", Set.of("application/pdf"),
            ".png", Set.of("image/png"),
            ".jpg", Set.of("image/jpeg", "image/jpg"),
            ".jpeg", Set.of("image/jpeg", "image/jpg")
    );

    private static final Map<String, byte[]> ALLOWED_OS_MAGICS = Map.of(
            ".pdf", PDF_MAGIC,
            ".png", PNG_MAGIC,
            ".jpg", JPEG_MAGIC,
            ".jpeg", JPEG_MAGIC
    );

    private final AppPersistenceValidator persistenceValidator;

    public UploadValidatorService(AppPersistenceValidator persistenceValidator) {
        this.persistenceValidator = persistenceValidator;
    }

    public byte[] readBoundedBytes(MultipartFile file) {
        long limit = persistenceValidator.getMaxUploadBytes();
        if (file == null) {
            throw new ApiHttpException(HttpStatus.BAD_REQUEST, "Arquivo enviado está vazio.");
        }
        if (file.getSize() > limit) {
            throw new ApiHttpException(
                    HttpStatus.PAYLOAD_TOO_LARGE,
                    "Arquivo excede o limite máximo permitido de " + limit + " bytes."
            );
        }

        try (InputStream is = file.getInputStream();
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[READ_CHUNK_BYTES];
            long total = 0;
            int read;
            while ((read = is.read(buffer)) != -1) {
                total += read;
                if (total > limit) {
                    throw new ApiHttpException(
                            HttpStatus.PAYLOAD_TOO_LARGE,
                            "Arquivo excede o limite máximo permitido de " + limit + " bytes."
                    );
                }
                baos.write(buffer, 0, read);
            }
            byte[] data = baos.toByteArray();
            if (data.length == 0) {
                throw new ApiHttpException(HttpStatus.BAD_REQUEST, "Arquivo enviado está vazio.");
            }
            return data;
        } catch (ApiHttpException e) {
            throw e;
        } catch (IOException e) {
            throw new ApiHttpException(HttpStatus.BAD_REQUEST, "Não foi possível ler o arquivo enviado.");
        }
    }

    public String validateInvoicePdf(String originalFilename, String contentType, byte[] data) {
        String ext = extractExtension(originalFilename);
        if (!".pdf".equals(ext)) {
            throw new ApiHttpException(HttpStatus.UNSUPPORTED_MEDIA_TYPE, "Somente arquivos PDF (.pdf) são aceitos.");
        }
        if (!startsWith(data, PDF_MAGIC)) {
            throw new ApiHttpException(HttpStatus.UNSUPPORTED_MEDIA_TYPE, "Conteúdo do arquivo não corresponde a um PDF válido.");
        }
        validateMimeConsistency(contentType, Set.of("application/pdf"));
        validatePdfStructure(data);
        return ".pdf";
    }

    public String validateServiceOrderAttachment(String originalFilename, String contentType, byte[] data) {
        String ext = extractExtension(originalFilename);
        byte[] expectedMagic = ALLOWED_OS_MAGICS.get(ext);
        if (expectedMagic == null) {
            throw new ApiHttpException(
                    HttpStatus.UNSUPPORTED_MEDIA_TYPE,
                    "Tipo de arquivo não permitido. Envie PDF, PNG ou JPG."
            );
        }
        if (!startsWith(data, expectedMagic)) {
            throw new ApiHttpException(
                    HttpStatus.UNSUPPORTED_MEDIA_TYPE,
                    "Conteúdo do arquivo não corresponde à extensão declarada."
            );
        }
        validateMimeConsistency(contentType, ALLOWED_OS_MIMES.get(ext));
        if (".pdf".equals(ext)) {
            validatePdfStructure(data);
        }
        return ext;
    }

    private void validatePdfStructure(byte[] data) {
        int maxPages = persistenceValidator.getMaxPdfPages();
        try (PDDocument doc = Loader.loadPDF(data)) {
            int pages = doc.getNumberOfPages();
            if (pages <= 0) {
                throw new ApiHttpException(HttpStatus.UNPROCESSABLE_ENTITY, "PDF inválido ou sem páginas.");
            }
            if (pages > maxPages) {
                throw new ApiHttpException(
                        HttpStatus.UNPROCESSABLE_ENTITY,
                        "PDF excede o limite máximo de " + maxPages + " páginas."
                );
            }
        } catch (ApiHttpException e) {
            throw e;
        } catch (Exception e) {
            throw new ApiHttpException(HttpStatus.UNPROCESSABLE_ENTITY, "Arquivo PDF corrompido ou ilegível.");
        }
    }

    private static void validateMimeConsistency(String rawContentType, Set<String> allowedMimes) {
        if (rawContentType == null || rawContentType.isBlank()) {
            return;
        }
        String normalized = rawContentType.split(";")[0].trim().toLowerCase();
        if (normalized.isEmpty() || "application/octet-stream".equals(normalized)) {
            return;
        }
        if (!allowedMimes.contains(normalized)) {
            throw new ApiHttpException(
                    HttpStatus.UNSUPPORTED_MEDIA_TYPE,
                    "MIME type declarado não corresponde à extensão do arquivo."
            );
        }
    }

    private static String extractExtension(String filename) {
        if (filename == null || filename.isBlank()) {
            return "";
        }
        String clean = filename.replace('\\', '/');
        int slash = clean.lastIndexOf('/');
        String base = slash >= 0 ? clean.substring(slash + 1) : clean;
        int dot = base.lastIndexOf('.');
        if (dot < 0 || dot == base.length() - 1) {
            return "";
        }
        return base.substring(dot).trim().toLowerCase();
    }

    private static boolean startsWith(byte[] data, byte[] prefix) {
        if (data == null || data.length < prefix.length) {
            return false;
        }
        for (int i = 0; i < prefix.length; i++) {
            if (data[i] != prefix[i]) {
                return false;
            }
        }
        return true;
    }
}

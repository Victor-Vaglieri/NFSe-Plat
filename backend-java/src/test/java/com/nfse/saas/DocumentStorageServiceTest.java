package com.nfse.saas;

import com.nfse.saas.services.DocumentStorageService;
import com.nfse.saas.services.DocumentStorageService.PathTraversalException;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class DocumentStorageServiceTest {

    @Test
    void resolvePathRejectsTraversalAbsolutePathsAndNullBytes(@TempDir Path tempDir) {
        DocumentStorageService storage = new DocumentStorageService(tempDir);

        for (String malicious : new String[]{
                "../../etc/passwd",
                "..\\app\\main.py",
                "/etc/passwd",
                "C:\\Windows\\win.ini",
                "tenant_1/../../escape.pdf",
                "tenant_1/invoices/evil\0.pdf",
                "",
                "   ",
                "uploads/"
        }) {
            assertThatThrownBy(() -> storage.resolvePath(malicious))
                    .as("Expected PathTraversalException for key: %s", malicious)
                    .isInstanceOf(PathTraversalException.class);
        }
    }

    @Test
    void resolvePathStripsLegacyUploadsPrefixSafely(@TempDir Path tempDir) throws Exception {
        DocumentStorageService storage = new DocumentStorageService(tempDir);
        Path legacyFile = tempDir.resolve("legacy_doc.pdf");
        Files.write(legacyFile, "%PDF-1.4 legacy".getBytes(StandardCharsets.UTF_8));

        Path resolved = storage.resolvePath("uploads/legacy_doc.pdf");
        assertThat(resolved).isEqualTo(legacyFile.toAbsolutePath().normalize());
        assertThat(storage.getExistingPath("uploads/legacy_doc.pdf")).isEqualTo(resolved);
    }

    @Test
    void saveBytesUsesTenantScopedUuidKeyAndSupportsReadAndDelete(@TempDir Path tempDir) throws Exception {
        DocumentStorageService storage = new DocumentStorageService(tempDir);
        byte[] payload = "%PDF-1.4 payload".getBytes(StandardCharsets.UTF_8);

        String key = storage.saveBytes(7L, "invoices", ".pdf", payload);
        assertThat(key).matches("^tenant_7/invoices/[a-f0-9]{32}\\.pdf$");

        Path saved = storage.getExistingPath(key);
        assertThat(Files.readAllBytes(saved)).isEqualTo(payload);

        storage.delete(key);
        assertThat(Files.exists(saved)).isFalse();
    }

    @Test
    void resolvePathRejectsSymlinkParentEscapeForExistingNonExistentAndDanglingTargets(@TempDir Path tempDir) throws Exception {
        Path storageRoot = tempDir.resolve("storage_root");
        Path outsideDir = tempDir.resolve("outside_secret");
        Path danglingOutsideDir = tempDir.resolve("outside_dangling");
        Files.createDirectories(storageRoot.resolve("tenant_1"));
        Files.createDirectories(outsideDir);
        Files.createDirectories(danglingOutsideDir);

        Path outsideExistingFile = outsideDir.resolve("secret.pdf");
        Files.write(outsideExistingFile, "%PDF-1.4 OUTSIDE_SECRET".getBytes(StandardCharsets.UTF_8));

        Path liveLinkParent = storageRoot.resolve("tenant_1").resolve("linked_escape");
        createDirectoryLink(liveLinkParent, outsideDir);

        Path danglingLinkParent = storageRoot.resolve("tenant_1").resolve("dangling_escape");
        createDirectoryLink(danglingLinkParent, danglingOutsideDir);
        // Remove target after creating link so the parent link is dangling (non-existent target!)
        Files.delete(danglingOutsideDir);

        DocumentStorageService storage = new DocumentStorageService(storageRoot);

        // 1. Existing file accessed via symlink/junction parent escaping root -> rejected
        assertThatThrownBy(() -> storage.resolvePath("tenant_1/linked_escape/secret.pdf"))
                .isInstanceOf(PathTraversalException.class);
        assertThatThrownBy(() -> storage.getExistingPath("tenant_1/linked_escape/secret.pdf"))
                .isInstanceOf(PathTraversalException.class);

        // 2. Non-existent target (direct & nested) behind live symlink/junction parent -> rejected
        assertThatThrownBy(() -> storage.resolvePath("tenant_1/linked_escape/not_created_yet.pdf"))
                .isInstanceOf(PathTraversalException.class);
        assertThatThrownBy(() -> storage.resolvePath("tenant_1/linked_escape/new_sub/not_created_yet.pdf"))
                .isInstanceOf(PathTraversalException.class);

        // 3. Non-existent target behind DANGLING symlink/junction parent -> MUST be rejected!
        assertThatThrownBy(() -> storage.resolvePath("tenant_1/dangling_escape/new_file.pdf"))
                .isInstanceOf(PathTraversalException.class);
        assertThatThrownBy(() -> storage.resolvePath("tenant_1/dangling_escape/sub/new_file.pdf"))
                .isInstanceOf(PathTraversalException.class);
    }

    private static void createDirectoryLink(Path link, Path target) throws Exception {
        try {
            Files.createSymbolicLink(link, target);
        } catch (Exception ex) {
            // Standard non-admin Windows accounts cannot call CreateSymbolicLink; NTFS directory
            // junctions exercise the exact same reparse-point escape vector without elevation.
            Process proc = new ProcessBuilder(
                    "cmd", "/c", "mklink", "/J",
                    link.toAbsolutePath().toString(),
                    target.toAbsolutePath().toString()
            ).redirectErrorStream(true).start();
            String out = new String(proc.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
            int code = proc.waitFor();
            if (code != 0) {
                throw new IllegalStateException("Failed to create symlink or junction: " + out, ex);
            }
        }
    }
}

package com.nfse.saas.services;

import com.nfse.saas.config.AppPersistenceValidator;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import java.io.FileNotFoundException;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.regex.Pattern;

@Service
public class DocumentStorageService {

    private static final Pattern SAFE_CATEGORY = Pattern.compile("^[a-z0-9_]+$");
    private static final Pattern SAFE_EXT = Pattern.compile("^\\.[a-z0-9]{1,8}$");
    private static final Pattern WINDOWS_DRIVE_PREFIX = Pattern.compile("^[A-Za-z]:.*");

    private final Path rootDir;

    public static class PathTraversalException extends RuntimeException {
        public PathTraversalException(String message) {
            super(message);
        }
    }

    @Autowired
    public DocumentStorageService(AppPersistenceValidator persistenceValidator) {
        this(persistenceValidator.getUploadDir());
    }

    public DocumentStorageService(Path rootDir) {
        this.rootDir = rootDir.toAbsolutePath().normalize();
    }

    public Path getRootDir() {
        return rootDir;
    }

    public Path resolvePath(String storageKey) {
        if (storageKey == null || storageKey.isBlank()) {
            throw new PathTraversalException("Storage key must be a non-empty string.");
        }
        if (storageKey.indexOf('\0') >= 0) {
            throw new PathTraversalException("Null byte is not allowed in storage key.");
        }

        String normalized = storageKey.replace('\\', '/');
        if (normalized.startsWith("/") || WINDOWS_DRIVE_PREFIX.matcher(normalized).matches()) {
            throw new PathTraversalException("Absolute paths are not allowed in storage keys.");
        }

        String[] rawParts = normalized.split("/");
        List<String> parts = new ArrayList<>();
        for (String part : rawParts) {
            if (part.isEmpty() || ".".equals(part)) {
                continue;
            }
            if ("..".equals(part)) {
                throw new PathTraversalException("Parent directory traversal is not allowed.");
            }
            parts.add(part);
        }

        // Strip legacy 'uploads/' prefix for older relative DB keys
        if (!parts.isEmpty() && "uploads".equals(parts.get(0))) {
            parts = parts.subList(1, parts.size());
        }
        if (parts.isEmpty()) {
            throw new PathTraversalException("Storage key resolved to empty path.");
        }

        Path candidate = rootDir;
        for (String part : parts) {
            candidate = candidate.resolve(part);
        }
        candidate = candidate.toAbsolutePath().normalize();
        if (!candidate.startsWith(rootDir)) {
            throw new PathTraversalException("Resolved path escapes storage root.");
        }

        // Symlink escape containment check against canonical root when root/path exists
        verifyRealPathContainment(candidate);
        return candidate;
    }

    public String saveBytes(Long tenantId, String category, String extension, byte[] data) throws IOException {
        if (tenantId == null || tenantId <= 0) {
            throw new IllegalArgumentException("Invalid tenantId.");
        }
        String cat = category == null ? "" : category.trim().toLowerCase();
        if (!SAFE_CATEGORY.matcher(cat).matches()) {
            throw new IllegalArgumentException("Invalid storage category: " + category);
        }
        String ext = extension == null ? "" : extension.trim().toLowerCase();
        if (!ext.startsWith(".")) {
            ext = "." + ext;
        }
        if (!SAFE_EXT.matcher(ext).matches()) {
            throw new IllegalArgumentException("Invalid file extension: " + extension);
        }

        String uuidHex = UUID.randomUUID().toString().replace("-", "");
        String storageKey = "tenant_" + tenantId + "/" + cat + "/" + uuidHex + ext;
        Path dest = resolvePath(storageKey);
        Files.createDirectories(dest.getParent());
        verifyRealPathContainment(dest);
        Files.write(dest, data);
        return storageKey;
    }

    public Path getExistingPath(String storageKey) throws FileNotFoundException {
        Path path = resolvePath(storageKey);
        if (!Files.isRegularFile(path)) {
            throw new FileNotFoundException("Stored file not found.");
        }
        verifyRealPathContainment(path);
        return path;
    }

    public void delete(String storageKey) {
        if (storageKey == null || storageKey.isBlank()) {
            return;
        }
        try {
            Path path = resolvePath(storageKey);
            if (Files.isRegularFile(path)) {
                Files.deleteIfExists(path);
            }
        } catch (PathTraversalException | IOException ignored) {
        }
    }

    private void verifyRealPathContainment(Path candidate) {
        try {
            if (!Files.exists(rootDir, LinkOption.NOFOLLOW_LINKS)) {
                return;
            }
            Path realRoot = rootDir.toRealPath();
            Path relative = rootDir.relativize(candidate);
            Path current = rootDir;

            for (Path part : relative) {
                current = current.resolve(part);
                if (!Files.exists(current, LinkOption.NOFOLLOW_LINKS)) {
                    // Segment does not exist on disk (not even as a dangling symlink or reparse point);
                    // all existing ancestor segments have already been verified inside realRoot.
                    break;
                }
                BasicFileAttributes attrs = Files.readAttributes(
                        current, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS
                );
                // Resolve canonical path; dangling symlinks/junctions fail closed via IOException.
                Path realCurrent = current.toRealPath();
                if (!realCurrent.startsWith(realRoot)) {
                    String detail = (attrs.isSymbolicLink() || attrs.isOther())
                            ? "Canonical path escapes storage root via symlink or reparse point."
                            : "Canonical path escapes storage root.";
                    throw new PathTraversalException(detail);
                }
            }
        } catch (PathTraversalException e) {
            throw e;
        } catch (IOException e) {
            throw new PathTraversalException("Could not verify canonical path containment.");
        }
    }
}

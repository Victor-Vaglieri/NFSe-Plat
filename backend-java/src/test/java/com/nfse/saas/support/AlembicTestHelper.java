package com.nfse.saas.support;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;

public final class AlembicTestHelper {

    public static final String TEST_JWT_SECRET = "test-only-strong-jwt-secret-key-at-least-32-bytes-0123456789";
    public static final String TEST_PREVIOUS_JWT_SECRET = "previous-rotation-strong-jwt-secret-key-at-least-32-bytes-987654";

    private AlembicTestHelper() {
    }

    public static Path resolveBackendPythonDir() {
        Path cwd = Path.of("").toAbsolutePath().normalize();
        Path sibling = cwd.resolve("..").resolve("backend-python").normalize();
        if (Files.isDirectory(sibling)) {
            return sibling;
        }
        Path direct = cwd.resolve("backend-python").normalize();
        if (Files.isDirectory(direct)) {
            return direct;
        }
        throw new IllegalStateException("Could not locate backend-python directory from " + cwd);
    }

    public static Path resolveGoldenSpedFixture() {
        return resolveBackendPythonDir()
                .resolve("tests")
                .resolve("fixtures")
                .resolve("sped_efd_contribuicoes_2024_02_golden.txt");
    }

    public static String toSqliteAlchemyUrl(Path dbFile) {
        String normalized = dbFile.toAbsolutePath().normalize().toString().replace("\\", "/");
        if (normalized.startsWith("/")) {
            return "sqlite:///" + normalized;
        }
        return "sqlite:///" + normalized;
    }

    public static String toSqliteJdbcUrl(Path dbFile) {
        String normalized = dbFile.toAbsolutePath().normalize().toString().replace("\\", "/");
        return "jdbc:sqlite:" + normalized;
    }

    public static void upgradeAuth(Path authDbPath, String revision) {
        runAlembic("auth", authDbPath, "upgrade", revision);
    }

    public static void upgradeApp(Path appDbPath, String revision) {
        runAlembic("app", appDbPath, "upgrade", revision);
    }

    public static void upgradeBothToHead(Path authDbPath, Path appDbPath) {
        upgradeAuth(authDbPath, "head");
        upgradeApp(appDbPath, "head");
    }

    private static void runAlembic(String target, Path dbPath, String command, String revision) {
        Path backendPython = resolveBackendPythonDir();
        Path alembicExe = resolveAlembicExecutable(backendPython);
        String url = toSqliteAlchemyUrl(dbPath);

        ProcessBuilder pb = new ProcessBuilder(
                alembicExe.toString(),
                "-c", "alembic.ini",
                "-x", "target=" + target,
                "-x", "url=" + url,
                command,
                revision
        );
        pb.directory(backendPython.toFile());
        pb.redirectErrorStream(true);
        Map<String, String> env = pb.environment();
        env.put("ENVIRONMENT", "test");
        env.put("SECRET_KEY", TEST_JWT_SECRET);
        if ("auth".equals(target)) {
            env.put("AUTH_DATABASE_URL", url);
        } else {
            env.put("APP_DATABASE_URL", url);
        }

        try {
            Process proc = pb.start();
            String output = new String(proc.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
            int code = proc.waitFor();
            if (code != 0) {
                throw new IllegalStateException(
                        "Alembic failed (target=" + target + ", rev=" + revision + ", exit=" + code + "):\n" + output
                );
            }
        } catch (IOException | InterruptedException e) {
            if (e instanceof InterruptedException) {
                Thread.currentThread().interrupt();
            }
            throw new IllegalStateException("Failed to execute Alembic CLI for target=" + target, e);
        }
    }

    private static Path resolveAlembicExecutable(Path backendPython) {
        Path winExe = backendPython.resolve(".venv").resolve("Scripts").resolve("alembic.exe");
        if (Files.isExecutable(winExe)) {
            return winExe;
        }
        Path unixExe = backendPython.resolve(".venv").resolve("bin").resolve("alembic");
        if (Files.isExecutable(unixExe)) {
            return unixExe;
        }
        throw new IllegalStateException("Could not find Alembic executable in " + backendPython.resolve(".venv"));
    }
}

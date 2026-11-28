import type { AuthMode, Capabilities } from "./types.ts";

const DEFAULT_API_BASE_URL = "http://localhost:8000/api/v1";

export function getApiBaseUrl(): string {
  const raw = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (!raw) {
    return DEFAULT_API_BASE_URL;
  }
  return raw.replace(/\/+$/, "");
}

export function getAuthMode(): AuthMode {
  const raw = process.env.NEXT_PUBLIC_AUTH_MODE?.trim().toLowerCase();
  if (raw === "bearer") {
    return "bearer";
  }
  return "cookie";
}

export function getCapabilities(mode: AuthMode = getAuthMode()): Capabilities {
  return {
    canRegister: mode === "cookie",
    canToggleContractStatus: mode === "cookie",
    canAdvanceOsStatus: false,
  };
}

export function isRelativeUrl(url: string): boolean {
  return url.startsWith("/") && !url.startsWith("//");
}

export function buildNextRewrites(
  proxyTarget: string | undefined = process.env.BACKEND_PROXY_TARGET,
): Array<{ source: string; destination: string }> {
  const trimmed = proxyTarget?.trim();
  if (!trimmed) {
    return [];
  }
  const normalized = trimmed.replace(/\/+$/, "");
  return [
    {
      source: "/api/backend/:path*",
      destination: `${normalized}/:path*`,
    },
  ];
}
